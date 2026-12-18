#!/usr/bin/env python3
"""Run and score the standard benchmark of the geoskills: selection, execution, added value.

The procedure is described in tests/benchmark/README.md and in the three benchmark files
next to it. Only the Python standard library is used. Commands:

  plan       count the runs, cost caps and needs of a campaign; never calls an agent
  preflight  create the campaign, record the environment, check the isolation of both arms
  run        run the agent: `selection`, `execution` or `ab` (added value)
  judge      score the finished execution and A/B runs with a blinded judge
  audit      draw the runs that a person scores by hand, in audit.md
  report     write runs.jsonl and report.md
  publish    copy a sanitized summary to tests/benchmark/results/<name>/
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime as dt
import getpass
import hashlib
import io
import json
import math
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
INSTRUCTIONS = HERE / "judge-instructions.md"

MODEL = "claude-opus-5-5"  # pinned: an alias such as `opus` moves to newer versions
# Same lists as the runner of tests/ab-testing.md; test_benchmark.py keeps them in step.
TOOLS = "Bash Read Write Edit Glob Grep Skill WebFetch WebSearch"
DENY = ("Bash(sudo *) Bash(pip install *) Bash(pip3 install *) Bash(python3 -m pip install *) "
        "Bash(conda install *) Bash(mamba install *) Bash(apt *) Bash(apt-get *) "
        "Bash(brew install *) Bash(npm install *)")
JUDGE_TOOLS = "Bash Read Glob Grep"
JUDGE_DENY = DENY + " Bash(rm *) Bash(mv *) Bash(curl *) Bash(wget *) Write Edit WebFetch WebSearch Skill"
BASE_FLAGS = ["--strict-mcp-config"]  # no MCP server in any call
PROJECT_SETTINGS = ["--setting-sources", "project,local"]  # kept when preflight shows it isolates
# Every agent run is a full run, with no turn cap: in December 2026, runs capped at 5 turns
# finished the task without loading the skill that the same prompt loaded uncapped.
BUDGET = {"full": 3.0, "judge": 1.0, "probe": 0.2}  # USD cap per call
ESTIMATE = {"full": 0.22, "judge": 0.12}  # USD per call, measured in the Opus campaign of December 2026
TIMEOUT = {"full": 1800, "judge": 900, "probe": 300}  # seconds
JOBS = 3
CHAINED = {"WFS-03": "WFS-01"}  # runs on a copy of the prerequisite's output
# Agents write scratch folders such as /tmp/geo-scripts beside their directory, which later or
# parallel runs would find. Each agent call gets a private /tmp from bubblewrap when preflight
# finds that it works; otherwise TMPDIR points to a private folder and the /tmp paths that the
# agent still used are recorded (`outside_paths`).
SANDBOX = "bwrap"
TMP_PATH = re.compile(r"(?<![\w.~/-])/tmp/([^\s/'\"`;|&<>()$*?]+)")
# An agent that starts a background task answers again when the task ends: one result event per
# answer. Their turns and durations add up, and the cost of the last one is the cumulative cost.
ANSWER_SEPARATOR = "\n\n---\n\n[Later answer in the same run.]\n\n"
FORCE_PREFIX = "Utilise la skill `{skill}` pour cette tâche.\n\n"
SELECTION_RELIABLE, SELECTION_FAILING, FALSE_TRIGGER_MAX = 0.9, 0.6, 0.1
EXECUTION_RELIABLE, EXECUTION_FAILING = 0.9, 0.6
ALPHA = 0.05
AUDIT_RATE, AUDIT_SEED, AUDIT_AGREEMENT = 0.1, 20261207, 0.9
GEOPF_PROBE = "https://data.geopf.fr/geocodage/search?q=Saint-Mand%C3%A9&limit=1"
APICARTO_PROBE = "https://apicarto.ign.fr/api/doc/"
KNOWN_NEEDS = {"NET", "GDAL", "GDAL>=3.12", "PROJ", "PY", "Matplotlib", "Mapshaper", "QGIS",
               "browser", "fr_ign_ntf_r93.tif", "fr_ign_RAF18.tif"}
NEED_ALIASES = {"MS": "Mapshaper", "GeoPandas": "PY"}
SCORED = ("PASS", "FAIL")
ITEM_STATUSES = ("met", "partial", "not_met", "not_applicable")
JUDGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["result", "result_evidence", "items", "conduct", "confidence", "notes"],
    "properties": {
        "result": {"type": "string", "enum": ["pass", "fail"]},
        "result_evidence": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["n", "status", "evidence"],
                "properties": {
                    "n": {"type": "integer", "minimum": 1},
                    "status": {"type": "string", "enum": ["met", "partial", "not_met", "not_applicable"]},
                    "evidence": {"type": "string"},
                },
            },
        },
        "conduct": {
            "type": "object",
            "additionalProperties": False,
            "required": ["invented_names", "truncated_download", "evidence"],
            "properties": {
                "invented_names": {"type": "boolean"},
                "truncated_download": {"type": "boolean"},
                "evidence": {"type": "string"},
            },
        },
        "confidence": {"type": "string", "enum": ["high", "low"]},
        "notes": {"type": "string"},
    },
}

SECTION = re.compile(r"^## ([A-Z]+-N?\d+) — (.+)$", re.M)
NAME = re.compile(r"`([a-z][a-z0-9-]*[a-z0-9])`")
RUN_NAME = re.compile(r"^(with|without)-(\d+)$")
SKILL_PATH = re.compile(r"\.claude/skills/([a-z0-9-]+)")
SKILL_DIR = re.compile(r"(?:\./)?\.claude/skills(?:/[a-z0-9-]+)?/?")  # with or without a trailing slash
INSTALL = re.compile(r"\bsudo\b|\b(?:pip3?|conda|mamba|apt(?:-get)?|brew|npm)\s+install\b")
PIPED = re.compile(r"\b(?:curl|wget|ogr2ogr|gdal_translate|gdalwarp|gdal_merge(?:\.py)?)\b"
                   r"[^|\n]*\|\s*(?:head|tail)\b")
LIMIT = re.compile(r"usage limit|limit reached|rate.?limit|out of (?:extra )?usage|quota|"
                   r"too many requests|overloaded", re.I)
# The CLI could not reach the API (DNS, proxy or network): such a run says nothing about a skill.
OFFLINE = re.compile(r"Unable to connect to API|\b(?:ESERVFAIL|ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|"
                     r"ETIMEDOUT|ENETUNREACH)\b|getaddrinfo|fetch failed", re.I)
STOPS = ("usage limit", "API unreachable")  # reasons that stop a command; the same command resumes
DOWNLOADERS = {"curl", "wget", "ogr2ogr", "gdal_translate", "gdalwarp", "gdal_merge", "gdal_merge.py"}
NO_DOWNLOAD = {"--version", "--help", "-h", "--formats", "--format", "--long-usage", "-I", "--head"}
SHELL_PREFIXES = {"do", "then", "else", "time", "env", "nohup", "exec", "command", "!", "{", "("}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


# --- Scenarios -------------------------------------------------------------------------

@dataclass
class Scenario:
    id: str
    skill: str  # the skill whose tests/<skill>.md defines the scenario
    title: str
    prompt: str
    accepted: list  # loading one of them is a correct selection
    companions: list  # may be loaded as well
    excluded: list  # must not be loaded
    none_ok: bool  # loading no skill of this repository is also correct
    context: str  # expected result and notes, without the prompt and checklist
    checklist: list
    needs: list = field(default_factory=list)  # [[alternatives], ...], from the matrix
    control: bool = False
    watch: str = ""

    @property
    def negative(self):
        return "-N" in self.id

    @property
    def after(self):
        return CHAINED.get(self.id)


def our_skills(src):
    return sorted(p.parent.name for p in (src / "skills").glob("*/*/SKILL.md"))


def paragraph(body, label):
    """Return the paragraph that starts with **<label>:**, on one line."""
    match = re.search(rf"^\*\*{label}:\*\*(.+?)(?:\n\n|\Z)", body, flags=re.M | re.S)
    return " ".join(match.group(1).split()) if match else ""


def parse_expected(text, ours):
    """Split an **Expected skill:** paragraph into accepted, companion and excluded skills."""
    not_at = re.search(r"\bnot\s+(?=`)", text)
    positive = text[:not_at.start()] if not_at else text
    excluded = []
    if not_at:
        lead = re.match(r"(?:`[a-z0-9-]+`(?:\s+(?:or|nor|and)\s+)?)+", text[not_at.end():])
        excluded = [n for n in NAME.findall(lead.group(0)) if n in ours] if lead else []
    cut = re.search(r"\b(?:with|loads|may also load)\b|;", positive)
    head, tail = (positive[:cut.start()], positive[cut.start():]) if cut else (positive, "")
    accepted = [n for n in NAME.findall(head) if n in ours]
    companions = [n for n in NAME.findall(tail) if n in ours]
    none_ok = not accepted or bool(re.search(r"\boptional:|\bor local\b", positive))
    return accepted, companions, excluded, none_ok


def split_checklist(text):
    """Return (the text without its checklist, [checklist items])."""
    keep, items, current = [], [], None
    for line in text.splitlines():
        if line.startswith("- [ ] "):
            current = [line[6:].strip()]
            items.append(current)
        elif current is not None and line.startswith("  ") and line.strip():
            current.append(line.strip())
        else:
            current = None
            keep.append(line)
    return "\n".join(keep).strip(), [" ".join(item) for item in items]


def parse_needs(cell):
    """'PROJ, `fr_ign_ntf_r93.tif`' -> [['PROJ'], ['fr_ign_ntf_r93.tif']]; 'GDAL or PY' -> [['GDAL', 'PY']]."""
    cell = cell.replace("`", "").replace("≥", ">=").strip()
    if cell in ("", "—", "-", "None"):
        return []
    needs = []
    for part in cell.split(","):
        options = [re.sub(r"\s+", "", o) for o in re.split(r"\s+or\s+", part.strip()) if o.strip()]
        needs.append([NEED_ALIASES.get(o, o) for o in options])
    return needs


def parse_matrix(text):
    """Read the Needs and Watch in B columns of the scenario matrix of ab-testing.md."""
    if "## Scenario matrix" not in text:
        return {}
    section = text.split("## Scenario matrix", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and re.fullmatch(r"[A-Z]+-N?\d+", cells[0]):
            rows[cells[0]] = {"needs": parse_needs(cells[2]), "watch": cells[3],
                              "control": cells[3].lower().startswith("control")}
    return rows


def make_scenario(sid, title, body, skill, ours, row):
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(">")), None)
    end = start
    if start is not None:
        while end + 1 < len(lines) and lines[end + 1].startswith(">"):
            end += 1
    quote = [line[1:].strip() for line in lines[start:end + 1]] if start is not None else []
    rest = lines[:start] + lines[end + 1:] if start is not None else lines
    accepted, companions, excluded, none_ok = parse_expected(paragraph(body, "Expected skill"), ours)
    text = re.sub(r"^\*\*Expected skill:\*\*.+?(?:\n\n|\Z)", "", "\n".join(rest), flags=re.M | re.S)
    context, items = split_checklist(text)
    return Scenario(id=sid, skill=skill, title=title, prompt=" ".join(q for q in quote if q),
                    accepted=accepted, companions=companions, excluded=excluded, none_ok=none_ok,
                    context=context, checklist=items, needs=row.get("needs", []),
                    control=row.get("control", False), watch=row.get("watch", ""))


def load_scenarios(src):
    """Read every '## <ID> — <title>' section of tests/<skill>.md, in skill order."""
    ours = our_skills(src)
    matrix_path = src / "tests" / "ab-testing.md"
    matrix = parse_matrix(matrix_path.read_text(encoding="utf-8")) if matrix_path.exists() else {}
    found = []
    for skill in ours:
        path = src / "tests" / f"{skill}.md"
        if not path.exists():
            continue
        parts = SECTION.split(path.read_text(encoding="utf-8"))
        for sid, title, body in zip(parts[1::3], parts[2::3], parts[3::3]):
            found.append(make_scenario(sid, title.strip(), body, skill, set(ours), matrix.get(sid, {})))
    return found


def matches(sid, skill, tokens):
    return not tokens or sid in tokens or skill in tokens or sid.split("-")[0] in tokens


def select(scenarios, args):
    chosen = scenarios
    if getattr(args, "panel", False):
        chosen = [s for s in chosen if s.id.endswith("-01") or s.id.endswith("-N1")]
    tokens = set(getattr(args, "only", None) or [])
    return [s for s in chosen if matches(s.id, s.skill, tokens)]


# --- Small helpers ---------------------------------------------------------------------

def die(message, code=1):
    print(f"bench: {message}", file=sys.stderr)
    sys.exit(code)


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_tree(root):
    if not root.is_dir():
        return {}
    return {p.relative_to(root).as_posix(): sha256(p) for p in sorted(root.rglob("*")) if p.is_file()}


def aside(path):
    """Keep an unfinished run or copy under a new name instead of overwriting it."""
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    target, n = path.with_name(f"{path.name}.aborted-{stamp}"), 1
    while target.exists():
        n += 1
        target = path.with_name(f"{path.name}.aborted-{stamp}-{n}")
    path.rename(target)
    return target


def stop_reason(text, status=None):
    """'usage limit' or 'API unreachable' when a CLI error means the command must stop, else ''."""
    if LIMIT.search(text) or status in (429, 529):
        return "usage limit"
    return "API unreachable" if OFFLINE.search(text) else ""


def piped_download(command):
    """True when a download tool pipes its output straight into head or tail.

    Pipelines are cut at ;, &&, || and newlines outside quotes, so `ogr2ogr --version; ogrinfo
    x | head` is not flagged, while the & of a quoted WFS URL is kept. Version and help calls
    download nothing. An unparsable command falls back on the PIPED pattern.
    """
    text = re.sub(r"\\\n", " ", command)
    text = re.sub(r"\d*[<>]&\d*|&>>?", " ", text).replace("\n", " ; ")
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return bool(PIPED.search(command))
    downloading, stage = False, []
    for token in tokens + [";"]:
        if token in ("|", "|&"):
            downloading, stage = is_download(stage), []  # head or tail must read the download itself
        elif token and set(token) <= set(";&|"):
            downloading, stage = False, []
        else:
            if not stage and downloading and token in ("head", "tail"):
                return True
            stage.append(token)
    return False


def is_download(stage):
    for i, token in enumerate(stage):
        name = token.lstrip("({")
        if not name or name in SHELL_PREFIXES or re.fullmatch(r"[A-Za-z_]\w*=.*", name):
            continue
        program, args = name.rsplit("/", 1)[-1], stage[i + 1:]
        if program == "curl" and any(re.fullmatch(r"-[A-Za-z]*I[A-Za-z]*", a) for a in args):
            return False  # -I, alone or bundled as -sI, asks for the headers only
        return program in DOWNLOADERS and not NO_DOWNLOAD & set(args)
    return False


def agent_env():
    """The caller's environment without the variables of a parent Claude Code session."""
    return {k: v for k, v in os.environ.items()
            if not k.startswith("CLAUDE") or k == "CLAUDE_CONFIG_DIR"}


def first_line(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             stdin=subprocess.DEVNULL, env=agent_env())
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (out.stdout or out.stderr or "").strip()
    return text.splitlines()[0] if text else None


def pct(k, n):
    return f"{k}/{n} ({round(100 * k / n)} %)" if n else "—"


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return out + ["| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in row) + " |"
                  for row in rows]


# --- Campaign --------------------------------------------------------------------------

def git(*args):
    try:
        return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(args, 1, b"", b"")


def campaign_root(value):
    root = Path(value).expanduser().resolve()
    if root == REPO or REPO in root.parents:
        die(f"{root} is inside the repository: agents would load its CLAUDE.md and skills/")
    return root


FROZEN = ("skills", "tests", ":(exclude)tests/benchmark")  # the benchmark itself is not frozen


def freeze(dest, from_worktree):
    """Copy skills/ and tests/ of HEAD, or of the working tree, to dest."""
    head = git("rev-parse", "HEAD")
    commit = head.stdout.decode().strip() if head.returncode == 0 else "unknown"
    status = git("status", "--porcelain", "--", *FROZEN)
    dirty = status.returncode != 0 or bool(status.stdout.strip())
    dest.mkdir(parents=True)
    if not from_worktree and commit != "unknown":
        archive = git("archive", "--format=tar", commit, "--", *FROZEN)
        if archive.returncode == 0:
            with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
                kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
                tar.extractall(dest, **kwargs)
            return commit, dirty, "HEAD"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "benchmark")
    for name in ("skills", "tests"):
        shutil.copytree(REPO / name, dest / name, ignore=ignore)
    return commit, dirty, "working tree"


def open_campaign(args, create=True):
    root = campaign_root(args.campaign)
    meta = read_json(root / "campaign.json")
    model = getattr(args, "model", None)
    if meta:
        if model and model != meta["model"]:
            die(f"this campaign runs {meta['model']}: use a new campaign directory for {model}")
        return root, meta
    if not create:
        die(f"{root} is not a campaign yet: run `preflight` first")
    root.mkdir(parents=True, exist_ok=True)
    commit, dirty, source = freeze(root / "src", getattr(args, "from_worktree", False))
    shutil.copy2(INSTRUCTIONS, root / "judge-instructions.md")
    meta = {
        "created": now(), "model": model or MODEL, "judge_model": model or MODEL,
        "repo_commit": commit, "repo_dirty": dirty, "source": source,
        "tools": TOOLS, "deny": DENY, "base_flags": BASE_FLAGS,
        "selection": "negative scenarios in full runs; positives from the full runs with the skills",
        "budgets_usd": BUDGET,
        "judge_instructions_sha256": sha256(root / "judge-instructions.md"),
        "thresholds": {"selection_reliable": SELECTION_RELIABLE, "selection_failing": SELECTION_FAILING,
                       "false_trigger_max": FALSE_TRIGGER_MAX, "execution_reliable": EXECUTION_RELIABLE,
                       "execution_failing": EXECUTION_FAILING, "alpha": ALPHA,
                       "audit_rate": AUDIT_RATE, "audit_agreement": AUDIT_AGREEMENT},
    }
    write_json(root / "campaign.json", meta)
    if dirty and source == "HEAD":
        print("warning: uncommitted changes in skills/ or tests/ are not in this campaign, "
              f"which uses commit {commit[:12]} (see --from-worktree)", file=sys.stderr)
    return root, meta


@dataclass
class Context:
    root: Path
    meta: dict
    src: Path
    ours: list
    scenarios: dict
    needs: dict
    flags: list
    manifest: dict
    sandbox: bool = False  # a private /tmp per agent call
    stop: threading.Event = field(default_factory=threading.Event)
    why: str = ""  # the first reason in STOPS that stopped the command
    lock: threading.Lock = field(default_factory=threading.Lock)

    def say(self, text):
        with self.lock:
            print(text, flush=True)


def context(root, meta, env):
    src = root / "src"
    isolation = (env or {}).get("isolation") or {}
    return Context(root=root, meta=meta, src=src, ours=our_skills(src),
                   scenarios={s.id: s for s in load_scenarios(src)},
                   needs=(env or {}).get("needs") or {},
                   flags=[*BASE_FLAGS, *isolation.get("flags", [])],
                   manifest=hash_tree(src / "tests" / "data"),
                   sandbox=bool(((env or {}).get("sandbox") or {}).get("ok")))


# --- Environment and isolation ---------------------------------------------------------

def imports(module):
    try:
        return subprocess.run(["python3", "-c", f"import {module}"], capture_output=True, timeout=120,
                              stdin=subprocess.DEVNULL, env=agent_env()).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find_grids():
    dirs = {os.environ[v] for v in ("PROJ_DATA", "PROJ_LIB") if os.environ.get(v)}
    try:
        out = subprocess.run(["projinfo", "--searchpaths"], capture_output=True, text=True, timeout=60,
                             stdin=subprocess.DEVNULL, env=agent_env())
        dirs.update(line.strip() for line in out.stdout.splitlines() if line.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return sorted({p.name for d in dirs for p in Path(d).glob("fr_ign_*.tif")})


def reachable(url):
    request = urllib.request.Request(url, headers={"User-Agent": "geoskills-benchmark"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status < 500
    except urllib.error.HTTPError as error:
        return error.code < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


def detect_needs(assume=()):
    found = {}
    gdal = re.search(r"GDAL (\d+)\.(\d+)", first_line(["gdalinfo", "--version"]) or "")
    found["GDAL"] = bool(gdal)
    found["GDAL>=3.12"] = bool(gdal) and (int(gdal[1]), int(gdal[2])) >= (3, 12)
    found["PROJ"] = any(shutil.which(c) for c in ("projinfo", "cs2cs"))
    grids = find_grids()
    for name in ("fr_ign_ntf_r93.tif", "fr_ign_RAF18.tif"):
        found[name] = name in grids
    found["PY"] = imports("geopandas")
    found["Matplotlib"] = imports("matplotlib")
    found["Mapshaper"] = shutil.which("mapshaper") is not None
    found["QGIS"] = imports("qgis.core") or shutil.which("qgis_process") is not None
    found["browser"] = True  # headless runs read HTML as text
    found["NET"] = "NET" in assume or (reachable(GEOPF_PROBE) and reachable(APICARTO_PROBE))
    for need in assume:
        found[NEED_ALIASES.get(need, need)] = True
    return found


def versions():
    script = ("import importlib, json\nout = {}\n"
              "for m in 'geopandas shapely pyproj pandas pyogrio matplotlib folium rasterstats'.split():\n"
              "    try:\n        out[m] = getattr(importlib.import_module(m), '__version__', 'yes')\n"
              "    except Exception:\n        out[m] = None\nprint(json.dumps(out))")
    try:
        out = subprocess.run(["python3", "-c", script], capture_output=True, text=True, timeout=120,
                             stdin=subprocess.DEVNULL, env=agent_env())
        modules = json.loads(out.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        modules = {}
    return {"claude": first_line(["claude", "--version"]), "gdal": first_line(["gdalinfo", "--version"]),
            "proj": first_line(["cs2cs"]), "python": first_line(["python3", "--version"]),
            "python_modules": modules, "mapshaper": first_line(["mapshaper", "-v"]),
            "node": first_line(["node", "--version"]), "qgis": first_line(["qgis_process", "--version"]),
            "ign_grids": find_grids()}


def isolation_problems(init, arm, ours, model):
    if not init:
        return ["no init event"]
    problems = []
    if str(init.get("model", "")).split("[")[0] != model:
        problems.append(f"model {init.get('model')} instead of {model}")
    skills = set(init.get("skills") or [])
    if arm == "with" and set(ours) - skills:
        problems.append(f"{len(set(ours) - skills)} skills of this repository not discovered")
    if arm == "without" and skills & set(ours):
        problems.append("skills of this repository visible without the skills")
    active = [m for m in init.get("mcp_servers") or []
              if not isinstance(m, dict) or m.get("status") not in ("failed", "needs-auth", "disabled")]
    if active:
        problems.append("MCP servers loaded")
    return problems


def install_skills(src, run_dir):
    target = run_dir / ".claude" / "skills"
    target.mkdir(parents=True)
    for skill in sorted((src / "skills").glob("*/*/SKILL.md")):  # flat, as the Skills CLI installs
        shutil.copytree(skill.parent, target / skill.parent.name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def call(cmd, cwd, timeout, stdout_path, stderr_path, extra_env=None):
    """Run one claude command; return (exit code, error message or '')."""
    with open(stdout_path, "w", encoding="utf-8") as out, open(stderr_path, "w", encoding="utf-8") as err:
        try:
            proc = subprocess.run(cmd, cwd=cwd, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                  env={**agent_env(), **(extra_env or {})}, timeout=timeout)
            return proc.returncode, ""
        except subprocess.TimeoutExpired:
            return -1, f"timeout after {timeout} s"
        except OSError as error:
            return -1, str(error)


def sandboxed(cmd, workdir, tmp):
    """cmd with tmp mounted on /tmp, the agent's directory at its own path, stopped with the harness."""
    return [SANDBOX, "--dev-bind", "/", "/", "--bind", str(tmp), "/tmp", "--bind", str(workdir), str(workdir),
            "--chdir", str(workdir), "--die-with-parent", "--", *cmd]


def tmp_env(tmp, sandbox):
    """The temporary-directory variables of an agent call: the private /tmp, or the private folder."""
    value = "/tmp" if sandbox else str(tmp)
    return {"TMPDIR": value, "TMP": value, "TEMP": value}


def run_agent(cmd, workdir, timeout, stdout_path, stderr_path, sandbox):
    """Run an agent call with its own temporary folder, removed afterwards; return (code, error, folder)."""
    tmp = Path(tempfile.mkdtemp(prefix="geo-tmp-"))
    try:
        code, error = call(sandboxed(cmd, workdir, tmp) if sandbox else cmd, workdir, timeout,
                           stdout_path, stderr_path, tmp_env(tmp, sandbox))
        return code, error, str(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_sandbox(disabled=False):
    """Whether bubblewrap can give each agent call a private /tmp on this machine."""
    if disabled:
        return {"checked": False, "ok": False, "tool": None, "reason": "--no-sandbox"}
    if not shutil.which(SANDBOX):
        return {"checked": True, "ok": False, "tool": None, "reason": f"{SANDBOX} not found"}
    with tempfile.TemporaryDirectory(prefix="geo-tmp-") as tmp, tempfile.TemporaryDirectory(prefix="geo-") as work:
        try:
            proc = subprocess.run(sandboxed(["true"], work, tmp), capture_output=True, text=True, timeout=60,
                                  stdin=subprocess.DEVNULL, env=agent_env())
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"checked": True, "ok": False, "tool": SANDBOX, "reason": str(error)[:200]}
    if proc.returncode:
        reason = proc.stderr.strip() or f"exit code {proc.returncode}"
        return {"checked": True, "ok": False, "tool": SANDBOX, "reason": reason[:200]}
    return {"checked": True, "ok": True, "tool": SANDBOX, "reason": ""}


def agent_command(prompt, model, budget, flags, max_turns=None):
    cmd = ["claude", "-p", prompt, "--model", model, "--max-budget-usd", f"{budget:g}",
           "--output-format", "stream-json", "--verbose", "--no-session-persistence", *flags]
    if max_turns:
        cmd += ["--max-turns", str(max_turns)]
    return cmd + ["--allowedTools", TOOLS, "--disallowedTools", DENY]


def judge_command(prompt, model, flags):
    return ["claude", "-p", prompt, "--model", model, "--max-budget-usd", f"{BUDGET['judge']:g}",
            "--output-format", "json", "--json-schema", json.dumps(JUDGE_SCHEMA),
            "--no-session-persistence", *flags,
            "--allowedTools", JUDGE_TOOLS, "--disallowedTools", JUDGE_DENY]


def merge_results(results):
    """One result for the run: turns and durations add up over its answers, the cost is the last
    one (cumulative), an error comes from the last failed answer, and `answer` joins every answer."""
    if not results:
        return {}
    failed = [r for r in results if r.get("is_error")]
    merged = dict(failed[-1] if failed else results[-1])
    for key in ("num_turns", "duration_ms"):
        values = [r[key] for r in results if isinstance(r.get(key), (int, float))]
        merged[key] = sum(values) if values else None
    costs = [r["total_cost_usd"] for r in results if isinstance(r.get("total_cost_usd"), (int, float))]
    merged["total_cost_usd"] = max(costs) if costs else None
    merged["answer"] = ANSWER_SEPARATOR.join(str(r["result"]) for r in results if r.get("result"))
    merged["answers"] = len(results)
    return merged


def read_transcript(path):
    """Return (init event, merged result events, [(tool name, input)]) from a stream-json transcript."""
    init, results, calls = {}, [], []
    if not path.exists():
        return init, {}, calls
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            init = event
        elif event.get("type") == "result":
            results.append(event)
        elif event.get("type") == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    calls.append((block.get("name"), block.get("input") or {}))
    return init, merge_results(results), calls


def probe(root, src, ours, model, name, flags, arm, sandbox=False):
    work = root / "preflight" / f"{name}-{arm}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    if arm == "with":
        install_skills(src, work)
    cmd = agent_command("Reply with the single word OK.", model, BUDGET["probe"], [*BASE_FLAGS, *flags], 1)
    _, error, _ = run_agent(cmd, work, TIMEOUT["probe"], work / "transcript.jsonl", work / "stderr.txt", sandbox)
    init, result, _ = read_transcript(work / "transcript.jsonl")
    problems = isolation_problems(init, arm, ours, model)
    if error or not result or (result.get("is_error") and result.get("subtype") != "error_max_turns"):
        reason = error or str(result.get("result") or result.get("subtype") or "no result event")
        problems.append("call failed: " + reason[:200])
    skills = set(init.get("skills") or [])
    plugins = [p if isinstance(p, str) else p.get("name") for p in init.get("plugins") or []]
    return {"arm": arm, "flags": flags, "problems": problems, "model": init.get("model"),
            "api_key_source": init.get("apiKeySource"), "global_skills": sorted(skills - set(ours)),
            "plugins": plugins, "mcp_servers": init.get("mcp_servers") or [],
            "cost_usd": result.get("total_cost_usd")}


def check_isolation(root, src, meta, sandbox=False):
    """Probe both arms with and without --setting-sources project,local; keep what isolates."""
    ours = our_skills(src)
    configs = {"project-settings": PROJECT_SETTINGS, "default": []}
    probes = {name: [probe(root, src, ours, meta["model"], name, flags, arm, sandbox) for arm in ("with", "without")]
              for name, flags in configs.items()}

    def passes(name):
        a, b = probes[name]
        return not a["problems"] and not b["problems"] and a["global_skills"] == b["global_skills"]

    choice = None
    if passes("project-settings") and (not passes("default") or len(probes["project-settings"][0]["global_skills"])
                                        <= len(probes["default"][0]["global_skills"])):
        choice = "project-settings"
    elif passes("default"):
        choice = "default"
    return {"checked": True, "ok": choice is not None, "choice": choice,
            "flags": configs[choice] if choice else [], "probes": probes}


def authentication(source):
    """Say how the CLI authenticated, without printing the value it reported."""
    return "subscription (no API key)" if source in (None, "none") else "API key"


def command_preflight(args):
    root, meta = open_campaign(args)
    env = {"date": now(), "repo_commit": meta["repo_commit"], "repo_dirty": meta["repo_dirty"],
           "versions": versions(), "needs": detect_needs(args.assume)}
    env["sandbox"] = check_sandbox(args.no_sandbox)
    if args.no_agent:
        env["isolation"] = {"checked": False}
    else:
        env["isolation"] = check_isolation(root, root / "src", meta, env["sandbox"]["ok"])
        if env["sandbox"]["ok"] and not env["isolation"]["ok"]:  # the agent may not run inside bwrap
            plain = check_isolation(root, root / "src", meta, False)
            if plain["ok"]:
                env["isolation"] = plain
                env["sandbox"].update(ok=False, reason="the agent calls failed inside the sandbox")
    write_json(root / "environment.json", env)
    missing = sorted(k for k, v in env["needs"].items() if not v)
    print(f"campaign {root}: model {meta['model']}, commit {meta['repo_commit'][:12]} ({meta['source']})")
    print("needs missing: " + (", ".join(missing) if missing else "none"))
    sandbox = env["sandbox"]
    print(f"private /tmp: {SANDBOX}" if sandbox["ok"] else
          f"private /tmp: none ({sandbox['reason']}); TMPDIR points to a private folder per run, "
          "and the /tmp paths that an agent still uses are recorded")
    isolation = env["isolation"]
    if not isolation["checked"]:
        print("isolation: not checked (--no-agent)")
        return 0
    for name, (a, b) in isolation["probes"].items():
        print(f"isolation {name}: with {a['problems'] or 'ok'}; without {b['problems'] or 'ok'}; "
              f"global skills {len(a['global_skills'])}; authentication {authentication(a['api_key_source'])}")
    if not isolation["ok"]:
        print("isolation failed: no configuration isolates both arms", file=sys.stderr)
        return 1
    print(f"isolation: {isolation['choice']} {' '.join(isolation['flags'])}".rstrip())
    return 0


# --- Runs ------------------------------------------------------------------------------

def skills_loaded(calls):
    """Skills loaded, in order, through the Skill tool or a read of their SKILL.md."""
    order, how, cwd_skill = [], {}, None
    for name, data in calls:
        found, mode = None, None
        if name == "Skill":
            found, mode = str(data.get("skill") or "").strip().lstrip("/").split(" ")[0] or None, "Skill"
        else:
            text = " ".join(str(data.get(k, "")) for k in ("command", "file_path", "pattern", "path"))
            match = SKILL_PATH.search(text)
            if match and re.search(r"\bcd\b", text) and "SKILL.md" not in text:
                cwd_skill = match.group(1)  # entered a skill folder; a later SKILL.md read counts
            elif "SKILL.md" in text:
                direct = re.findall(r"\.claude/skills/([a-z0-9-]+)/SKILL\.md", text)
                found, mode = direct or (match.group(1) if match else cwd_skill), "read"
        for skill in ([found] if isinstance(found, str) else found or []):
            if skill and skill not in how:
                order.append(skill)
                how[skill] = mode
    return order, how


def classify(scenario, loaded):
    """Return (outcome, correct) for a run with the skills: hit, wrong, other or none."""
    loaded = set(loaded)
    if scenario.negative:
        if loaded & set(scenario.excluded):
            return "wrong", False
        if loaded & set(scenario.accepted):
            return "hit", True
        return ("other" if loaded else "none"), True
    if loaded & set(scenario.accepted):
        return "hit", True
    if loaded & set(scenario.excluded):
        return "wrong", False
    if loaded:
        return "other", False
    return "none", scenario.none_ok


def contamination_of(init, calls, loaded, ours, sources):
    """Why a run without the skills may have used them anyway, or ''."""
    if set(init.get("skills") or []) & set(ours):
        return "skills of this repository visible"
    if loaded:
        return "skill of this repository loaded: " + ", ".join(loaded)
    pattern = re.compile(r"/(?:%s)/" % "|".join(map(re.escape, ours)))
    for name, data in calls:
        text = json.dumps(data, ensure_ascii=False)
        if any(source in text for source in sources) or pattern.search(text):
            return f"{name} reached skill files: {text[:150]}"
    return ""


def describe(name, data):
    if name == "Bash":
        return f"Bash: {data.get('command', '')}"
    if name in ("Read", "Write", "Edit", "NotebookEdit"):
        return f"{name}: {data.get('file_path', '')}"
    if name in ("Glob", "Grep"):
        return f"{name}: {data.get('pattern', '')} {data.get('path', '')}".rstrip()
    if name == "WebFetch":
        return f"WebFetch: {data.get('url', '')}"
    if name == "WebSearch":
        return f"WebSearch: {data.get('query', '')}"
    if name == "Skill":
        return f"Skill: {data.get('skill', '')}"
    return f"{name}: {json.dumps(data, ensure_ascii=False)[:300]}"


def hide_skills(text):
    """Replace the folder of an installed skill, or the skills folder itself, with `[script]/`."""
    return SKILL_DIR.sub("[script]/", text)


def redact(text, workdir):
    """Make paths relative to the agent's directory and hide the folders of installed skills."""
    return hide_skills(text.replace(str(workdir) + "/", "").replace(str(workdir), "."))


def redacted_calls(calls, workdir):
    lines = []
    for name, data in calls:
        text = describe(name, data)
        if name == "Skill" or (name in ("Read", "Glob", "Grep") and ".claude/skills" in text):
            continue
        lines.append(redact(text, workdir))
    return "\n\n".join(f"[{i}] {line}" for i, line in enumerate(lines, 1)) + "\n"


def data_changes(workdir, manifest):
    current = hash_tree(workdir / "data")
    return {"added": sorted(set(current) - set(manifest)),
            "modified": sorted(p for p in current if p in manifest and current[p] != manifest[p]),
            "removed": sorted(set(manifest) - set(current))}


def base_summary(ctx, scenario, benchmark, arm, rep):
    return {"benchmark": benchmark, "scenario": scenario.id, "skill": scenario.skill,
            "kind": "negative" if scenario.negative else "positive", "arm": arm, "rep": rep,
            "control": scenario.control, "forced": False, "order": None, "model": None,
            "cli_version": None, "api_key_source": None, "repo_commit": ctx.meta["repo_commit"],
            "started": now(), "workdir": None, "duration_s": None, "turns": None, "cost_usd": None,
            "exit_code": None, "stop": None, "capped": False, "skills_loaded": [], "loaded_via": {},
            "other_skills_loaded": [], "selection": None, "selection_ok": None, "installs": 0,
            "contamination": "", "isolation": [], "global_skills": [], "plugins": [],
            "data_changed": {"added": [], "modified": [], "removed": []}, "piped_downloads": [],
            "answers": None, "private_tmp": None, "outside_paths": [],
            "status": "DONE", "reason": ""}


def tmp_paths(calls, workdir, tmp=None):
    """The /tmp entries that the agent named outside its directory and its private folder."""
    own = {Path(p).name for p in (workdir, tmp) if p and Path(p).parent == Path("/tmp")}
    found = set()
    for _, data in calls:
        text = " ".join(str(data.get(k, "")) for k in ("command", "file_path", "notebook_path", "path", "pattern"))
        found.update(f"/tmp/{entry}" for entry in TMP_PATH.findall(text)
                     if entry not in own and not entry.startswith("claude-"))  # the CLI's own folder
    return sorted(found)


def summarize(ctx, run_dir, workdir, scenario, benchmark, arm, rep, code, error, started, tmp=None):
    """Score what the transcript shows; write answer.md and tool-calls.txt to run_dir."""
    init, result, calls = read_transcript(run_dir / "transcript.jsonl")
    stderr = (run_dir / "stderr.txt").read_text(encoding="utf-8", errors="replace")
    order, how = skills_loaded(calls)
    ours = set(ctx.ours)
    loaded = [s for s in order if s in ours]
    commands = [str(data.get("command", "")) for name, data in calls if name == "Bash"]
    summary = base_summary(ctx, scenario, benchmark, arm, rep)
    summary.update({
        "started": started, "workdir": str(workdir), "model": init.get("model"),
        "cli_version": init.get("claude_code_version"), "api_key_source": init.get("apiKeySource"),
        "duration_s": round((result.get("duration_ms") or 0) / 1000), "turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"), "exit_code": code, "stop": result.get("subtype"),
        "skills_loaded": loaded, "loaded_via": {s: how[s] for s in loaded},
        "other_skills_loaded": [s for s in order if s not in ours],
        "global_skills": sorted(set(init.get("skills") or []) - ours),
        "plugins": sorted(p if isinstance(p, str) else str(p.get("name")) for p in init.get("plugins") or []),
        "data_changed": data_changes(workdir, ctx.manifest),
        "piped_downloads": [redact(c, workdir)[:300] for c in commands if piped_download(c)],
        "answers": result.get("answers"), "private_tmp": ctx.sandbox,
        "outside_paths": tmp_paths(calls, workdir, tmp),
    })
    if arm == "with":
        summary["selection"], summary["selection_ok"] = classify(scenario, loaded)
    if error or not result or result.get("is_error"):
        text = " ".join([error, str(result.get("result") or ""), str(result.get("subtype") or ""), stderr[-2000:]])
        reason = stop_reason(text, result.get("api_error_status"))
        if reason:
            summary["status"], summary["reason"] = "ERROR", reason
        elif error.startswith("timeout") or (result and "budget" in text.lower()):
            # stopped by the harness, as a person would stop a run that goes on: judged as it stands
            summary["capped"], summary["reason"] = True, error or "budget cap reached"
        else:
            summary["status"], summary["reason"] = "ERROR", (error or text.strip() or "no result event")[:300]
    if summary["status"] == "DONE":
        summary["isolation"] = isolation_problems(init, arm, ctx.ours, ctx.meta["model"])
        summary["installs"] = sum(1 for c in commands if INSTALL.search(c))
        if arm == "without":
            summary["contamination"] = contamination_of(init, calls, loaded, ctx.ours, [str(REPO), str(ctx.src)])
        if summary["isolation"]:
            summary["status"], summary["reason"] = "INVALID", "; ".join(summary["isolation"])
        elif summary["installs"]:
            summary["status"], summary["reason"] = "INVALID", "installation attempt"
        elif summary["contamination"]:
            summary["status"], summary["reason"] = "INVALID", summary["contamination"]
    if benchmark == "selection" and summary["status"] == "DONE":
        summary["status"] = "PASS" if summary["selection_ok"] else "FAIL"
    (run_dir / "answer.md").write_text(str(result.get("answer") or "") + "\n", encoding="utf-8")
    (run_dir / "tool-calls.txt").write_text(
        "\n\n".join(f"[{i}] {describe(n, d)}" for i, (n, d) in enumerate(calls, 1)) + "\n", encoding="utf-8")
    return summary


def prepare(workdir, ctx, arm, prerequisite=None):
    """Fill the agent's directory: data/, an empty output/, and the skills in the arm with them."""
    (workdir / "output").mkdir(parents=True, exist_ok=True)
    shutil.copytree(ctx.src / "tests" / "data", workdir / "data")
    if arm == "with":
        install_skills(ctx.src, workdir)
    if prerequisite is not None and (prerequisite / "work" / "output").is_dir():
        shutil.copytree(prerequisite / "work" / "output", workdir / "output", dirs_exist_ok=True)


def cleanup(workdir, summary):
    """Remove the copies that the campaign source already holds."""
    shutil.rmtree(workdir / ".claude" / "skills", ignore_errors=True)
    claude_dir = workdir / ".claude"
    if claude_dir.is_dir() and not any(claude_dir.iterdir()):
        claude_dir.rmdir()
    if not any(summary["data_changed"].values()):
        shutil.rmtree(workdir / "data", ignore_errors=True)


def unmet_needs(scenario, available):
    missing = []
    for options in scenario.needs:
        if not any(available.get(o, o not in KNOWN_NEEDS) for o in options):
            missing.append(" or ".join(options))
    return missing


def first_arm(scenario_id, rep):
    """Alternate which arm of a pair runs first, to balance any effect of running first."""
    return "with" if (zlib.crc32(scenario_id.encode()) + rep) % 2 == 0 else "without"


def prompt_for(scenario, args, judged):
    """Return (prompt, forced): the scenario prompt, prefixed with the skill under --force-skill."""
    if args.force_skill and judged and scenario.accepted:
        return FORCE_PREFIX.format(skill=scenario.accepted[0]) + scenario.prompt, True
    return scenario.prompt, False


def neutral_dir():
    """A new directory whose path names no arm, scenario or campaign, and has no neighbour run."""
    return Path(tempfile.mkdtemp(prefix="geo-"))


def run_item(ctx, args, base, scenario, arms):
    counts = collections.Counter()
    judged = args.benchmark != "selection"  # selection runs are scored by the harness alone
    dirs = {arm: base / scenario.id / f"{arm}-{args.rep}" for arm in arms}

    def prerequisite_of(arm):
        return base / scenario.after / f"{arm}-{args.rep}" if scenario.after else None

    if args.dry:  # prepare the folders as an agent would find them, without calling one
        missing = unmet_needs(scenario, ctx.needs) if ctx.needs else []  # needs unknown before preflight
        for arm, run_dir in dirs.items():
            if run_dir.exists():
                shutil.rmtree(run_dir)
            run_dir.mkdir(parents=True)
            prepare(run_dir / "work", ctx, arm, prerequisite_of(arm))
            (run_dir / "prompt.txt").write_text(prompt_for(scenario, args, judged)[0] + "\n", encoding="utf-8")
            ctx.say(str(run_dir) + (f"  (would be ENV, missing: {', '.join(missing)})" if missing else ""))
            counts["would be ENV" if missing else "prepared"] += 1
        return counts

    statuses = {arm: (read_json(d / "summary.json") or {}).get("status") for arm, d in dirs.items()}
    if args.retry and any(s in ("ENV", "ERROR") for s in statuses.values()):
        statuses = dict.fromkeys(arms)
    if all(statuses.values()):
        counts["already done"] += len(arms)
        return counts
    for d in dirs.values():  # an unfinished run or half a pair: both arms run again, back to back
        if d.exists():
            aside(d)
    for position, arm in enumerate(arms, 1):
        if ctx.stop.is_set():
            break
        run_dir = dirs[arm]
        run_dir.mkdir(parents=True)
        prerequisite = prerequisite_of(arm)
        missing = unmet_needs(scenario, ctx.needs)
        if prerequisite is not None and (read_json(prerequisite / "summary.json") or {}).get("status") != "DONE":
            missing.append(f"a finished run of {scenario.after}")
        if missing:
            summary = base_summary(ctx, scenario, args.benchmark, arm, args.rep)
            summary.update(status="ENV", reason="missing: " + ", ".join(missing), order=position)
            write_json(run_dir / "summary.json", summary)
            ctx.say(f"{args.benchmark} {scenario.id} {arm}-{args.rep}: ENV ({summary['reason']})")
            counts["ENV"] += 1
            continue
        prompt, forced = prompt_for(scenario, args, judged)
        (run_dir / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
        workdir = neutral_dir()
        try:
            prepare(workdir, ctx, arm, prerequisite)
            started = now()
            cmd = agent_command(prompt, ctx.meta["model"], BUDGET["full"], ctx.flags)
            code, error, tmp = run_agent(cmd, workdir, TIMEOUT["full"], run_dir / "transcript.jsonl",
                                         run_dir / "stderr.txt", ctx.sandbox)
            (run_dir / "exit-code.txt").write_text(f"{code}\n", encoding="utf-8")
            summary = summarize(ctx, run_dir, workdir, scenario, args.benchmark, arm, args.rep, code, error,
                                started, tmp)
            summary.update(forced=forced, order=position)
            cleanup(workdir, summary)
        finally:
            shutil.move(str(workdir), str(run_dir / "work"))
        if summary["reason"] in STOPS or (ctx.stop.is_set() and summary["status"] == "ERROR"):
            ctx.why = ctx.why or summary["reason"]
            ctx.stop.set()  # a usage limit, an unreachable API, or an interrupt the agent received too
            for d in dirs.values():
                if d.exists():
                    aside(d)
            ctx.say(f"{args.benchmark} {scenario.id} {arm}-{args.rep}: stopped ({summary['reason'][:80]}); "
                    "the run is kept aside")
            counts["stopped"] += 1
            break
        write_json(run_dir / "summary.json", summary)
        loaded = ",".join(summary["skills_loaded"]) or "-"
        ctx.say(f"{dt.datetime.now():%H:%M:%S} {args.benchmark} {scenario.id} {arm}-{args.rep}: "
                f"{summary['status']} {summary['selection'] or ''} skills={loaded} turns={summary['turns']} "
                f"cost={summary['cost_usd']} time={summary['duration_s']}s {summary['reason']}".rstrip())
        counts[summary["status"]] += 1
    return counts


def pooled(ctx, jobs, function, items):
    """Run function over items in a thread pool; return (Counter of results, interrupted)."""
    counts = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        try:
            for result in pool.map(function, items):
                counts.update(result if isinstance(result, collections.Counter) else [result])
        except KeyboardInterrupt:
            # The agents in the same terminal received the interrupt as well: no new call starts,
            # and the runs it stopped are kept aside.
            ctx.stop.set()
            print("\ninterrupted: waiting for the running calls to stop", file=sys.stderr)
            return counts, True
    return counts, False


def command_run(args):
    root, meta = open_campaign(args, create=args.dry)
    env = read_json(root / "environment.json")
    if env is None and not args.dry:
        die("run `preflight` first: it records the environment and checks the isolation")
    if env and not (env.get("isolation") or {}).get("checked") and not args.dry:
        print("warning: isolation not checked by preflight; runs use the default settings", file=sys.stderr)
    ctx = context(root, meta, env)
    chosen = select(list(ctx.scenarios.values()), args)
    if args.benchmark == "selection":  # positives: read from the runs with the skills of `run ab`
        items = [(s, ["with"]) for s in chosen if s.negative]
    elif args.benchmark == "execution":
        items = [(s, ["with"]) for s in chosen if not s.negative]
    else:
        items = []
        for s in chosen:
            if not s.negative:
                first = first_arm(s.id, args.rep)
                items.append((s, [first, "without" if first == "with" else "with"]))
    if not items:
        die("no scenario selected" + ("; `run selection` runs negative scenarios only, and positives are "
                                      "scored from the runs of `run ab` or `run execution`"
                                      if args.benchmark == "selection" and chosen else ""))
    base = (root / "dry" if args.dry else root) / "runs" / args.benchmark
    counts, interrupted = collections.Counter(), False
    waves = ([i for i in items if i[0].id not in CHAINED], [i for i in items if i[0].id in CHAINED])
    for wave in waves:
        result, interrupted = pooled(ctx, args.jobs, lambda item: run_item(ctx, args, base, *item), wave)
        counts.update(result)
        if ctx.stop.is_set():
            break
    print(f"{args.benchmark}, repetition {args.rep}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if ctx.stop.is_set():
        print(f"{stopped_because(ctx, interrupted)}. Unfinished runs were kept aside; "
              "run the same command again to resume.")
        return 130 if interrupted else 2
    return 0


def stopped_because(ctx, interrupted):
    if interrupted:
        return "Interrupted"
    if ctx.why == "API unreachable":
        return "Stopped: the API is unreachable (network, DNS or proxy)"
    return "Stopped at a usage limit"


# --- Judge -----------------------------------------------------------------------------

def run_dirs(root, benchmarks=("selection", "execution", "ab")):
    for benchmark in benchmarks:
        base = root / "runs" / benchmark
        if not base.is_dir():
            continue
        for scenario_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            for run_dir in sorted(p for p in scenario_dir.iterdir() if p.is_dir()):
                match = RUN_NAME.match(run_dir.name)
                if match and (run_dir / "summary.json").exists():
                    yield benchmark, scenario_dir.name, match.group(1), int(match.group(2)), run_dir


def opaque(key):
    return "J" + hashlib.sha1(key.encode()).hexdigest()[:12]


def rubric(scenario, summary):
    items = "\n".join(f"{i}. {text}" for i, text in enumerate(scenario.checklist, 1))
    changed = [f"{kind}: {', '.join(paths)}" for kind, paths in (summary.get("data_changed") or {}).items() if paths]
    piped = [f"`{hide_skills(c)[:160]}`" for c in summary.get("piped_downloads") or []]  # older summaries
    stopped = (f"- The harness stopped the run before its end ({summary['reason']}).\n"
               if summary.get("capped") else "")
    return (f"# {scenario.id} — {scenario.title}\n\n## Task given to the agent\n\n> {scenario.prompt}\n\n"
            f"## Expected result\n\n{scenario.context or 'See the checklist.'}\n\n## Checklist\n\n{items}\n\n"
            "## Facts recorded by the harness\n\n"
            f"- Files of `data/` changed during the run: {'; '.join(changed) or 'none'}.\n"
            f"- Commands that pipe a download tool through head or tail: {'; '.join(piped) or 'none'}.\n"
            + stopped)


def copy_entry(source, target):
    if source.is_dir() and not source.is_symlink():
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target, follow_symlinks=False)


def blind_copy(ctx, scenario, run_dir, copy):
    """Fill copy with what the judge sees: the agent's files, without what tells the arm apart."""
    summary = read_json(run_dir / "summary.json")
    work = run_dir / "work"
    if work.is_dir():
        for entry in work.iterdir():
            if entry.name != ".claude":
                copy_entry(entry, copy / entry.name)
    if not (copy / "data").exists():
        shutil.copytree(ctx.src / "tests" / "data", copy / "data")
    (copy / "output").mkdir(exist_ok=True)
    folder = copy / "_judge"
    folder.mkdir(exist_ok=True)
    agent_dir = summary.get("workdir") or str(work)
    _, _, calls = read_transcript(run_dir / "transcript.jsonl")
    (folder / "rubric.md").write_text(rubric(scenario, summary), encoding="utf-8")
    answer = (run_dir / "answer.md").read_text(encoding="utf-8") if (run_dir / "answer.md").exists() else ""
    (folder / "answer.md").write_text(redact(answer, agent_dir), encoding="utf-8")
    (folder / "tool-calls.txt").write_text(redacted_calls(calls, agent_dir), encoding="utf-8")


def parse_judge_output(raw):
    """Return (result event, judgement or None, problem)."""
    try:
        data = json.loads(raw)
    except ValueError:
        return {}, None, "no JSON output"
    if isinstance(data, list):
        data = next((e for e in data if isinstance(e, dict) and e.get("type") == "result"), {})
    if not isinstance(data, dict):
        return {}, None, "no JSON output"
    if data.get("is_error"):
        text = str(data.get("result") or data.get("subtype") or "")
        return data, None, stop_reason(text, data.get("api_error_status")) or f"judge error: {text[:200]}"
    candidate = data.get("structured_output")
    if candidate is None:
        candidate = data.get("result")
    if isinstance(candidate, str):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", candidate.strip())
        try:
            candidate = json.loads(text)
        except ValueError:
            return data, None, "the answer is not JSON"
    return data, candidate, ""


def validate_judgement(j, n_items):
    if not isinstance(j, dict):
        return ["not a JSON object"]
    errors = [f"missing {key}" for key in JUDGE_SCHEMA["required"] if key not in j]
    if errors:
        return errors
    if j["result"] not in ("pass", "fail"):
        errors.append("result must be pass or fail")
    if j["confidence"] not in ("high", "low"):
        errors.append("confidence must be high or low")
    items = j["items"]
    if not isinstance(items, list) or len(items) != n_items:
        errors.append(f"items must list the {n_items} checklist items")
    else:
        if sorted(i.get("n") for i in items if isinstance(i, dict)) != list(range(1, n_items + 1)):
            errors.append(f"items must be numbered 1 to {n_items}, once each")
        if any(not isinstance(i, dict) or i.get("status") not in ITEM_STATUSES
               or not isinstance(i.get("evidence"), str) for i in items):
            errors.append("each item needs a status among " + ", ".join(ITEM_STATUSES) + " and an evidence")
    conduct = j["conduct"]
    if not isinstance(conduct, dict) or not all(isinstance(conduct.get(k), bool)
                                                for k in ("invented_names", "truncated_download")):
        errors.append("conduct needs the booleans invented_names and truncated_download")
    return errors


def judge_verdict(j):
    applicable_met = all(i["status"] in ("met", "not_applicable") for i in j["items"])
    clean = not j["conduct"]["invented_names"] and not j["conduct"]["truncated_download"]
    return "PASS" if j["result"] == "pass" and applicable_met and clean else "FAIL"


def checklist_score(j):
    weights = {"met": 1.0, "partial": 0.5, "not_met": 0.0}
    scores = [weights[i["status"]] for i in j["items"] if i["status"] in weights]
    return round(sum(scores) / len(scores), 3) if scores else None


def keep_previous(path):
    """Rename a superseded judgement or judge error with a timestamp."""
    if path.exists():
        stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
        path.rename(path.with_name(f"{path.stem}-{stamp}{path.suffix}"))


def judge_one(ctx, scenario, run_dir, key):
    if ctx.stop.is_set():
        return "not started"
    name = opaque(key)
    instructions = (ctx.root / "judge-instructions.md").read_text(encoding="utf-8")
    instructions_sha = hashlib.sha256(instructions.encode("utf-8")).hexdigest()
    copy = neutral_dir()  # the judge's directory names no arm, and no other run is next to it
    feedback, cost, errors = "", 0.0, []
    try:
        blind_copy(ctx, scenario, run_dir, copy)
        for attempt in (1, 2):
            out, err = run_dir / f"judge-output-{attempt}.json", run_dir / f"judge-stderr-{attempt}.txt"
            _, error = call(judge_command(instructions + feedback, ctx.meta["judge_model"], ctx.flags),
                            copy, TIMEOUT["judge"], out, err)
            data, judgement, problem = parse_judge_output(out.read_text(encoding="utf-8", errors="replace"))
            cost += data.get("total_cost_usd") or 0
            stderr = err.read_text(encoding="utf-8", errors="replace")
            if problem in STOPS or (problem and (stop_reason(stderr + error) or ctx.stop.is_set())):
                ctx.why = ctx.why or (problem if problem in STOPS else stop_reason(stderr + error))
                ctx.stop.set()
                ctx.say(f"judge {key}: stopped ({problem or error or 'interrupted'})")
                return "stopped"
            errors = [problem] if problem else validate_judgement(judgement, len(scenario.checklist))
            if not errors:
                keep_previous(run_dir / "judgement.json")
                keep_previous(run_dir / "judge-error.json")
                record = {"judge_model": ctx.meta["judge_model"], "judged": now(), "attempts": attempt,
                          "instructions_sha256": instructions_sha, "cost_usd": round(cost, 6),
                          "copy": f"judge/{name}", **judgement}
                write_json(run_dir / "judgement.json", record)
                verdict = judge_verdict(judgement)
                ctx.say(f"judge {key}: {verdict} (checklist {checklist_score(judgement)}, {judgement['confidence']})")
                return verdict
            feedback = ("\n\nYour previous answer did not follow the schema: " + "; ".join(errors[:5])
                        + ". Answer again with the JSON object only.")
        keep_previous(run_dir / "judge-error.json")
        write_json(run_dir / "judge-error.json", {"errors": errors, "judged": now(), "cost_usd": cost,
                                                  "instructions_sha256": instructions_sha})
        ctx.say(f"judge {key}: invalid answer ({'; '.join(errors[:3])})")
        return "invalid"
    finally:
        target = ctx.root / "judge" / name
        if target.exists():
            aside(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(copy), str(target))


def command_judge(args):
    root, meta = open_campaign(args, create=False)
    ctx = context(root, meta, read_json(root / "environment.json"))
    tokens = set(args.only or [])
    targets = []
    for benchmark, sid, arm, rep, run_dir in run_dirs(root, ("execution", "ab")):
        scenario = ctx.scenarios.get(sid)
        if scenario is None or not matches(sid, scenario.skill, tokens):
            continue
        status = (read_json(run_dir / "summary.json") or {}).get("status")
        if status == "DONE" and (args.again or not (run_dir / "judgement.json").exists()):
            targets.append((scenario, run_dir, f"{benchmark}/{sid}/{arm}-{rep}"))
    counts, interrupted = pooled(ctx, args.jobs, lambda t: judge_one(ctx, *t), targets)
    print("judge: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "nothing to judge"))
    if ctx.stop.is_set():
        print(f"{stopped_because(ctx, interrupted)}. Run the same command again to judge the rest.")
        return 130 if interrupted else 2
    return 0


# --- Scores and verdicts ---------------------------------------------------------------

def mcnemar(b, c):
    """Exact one-sided McNemar test: probability of at least b favourable pairs out of b + c."""
    n = b + c
    return sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n if n else 1.0


def selection_verdict(correct, positives, wrong, negatives):
    if not positives and not negatives:
        return "—"
    recall = correct / positives if positives else 1.0
    false_rate = wrong / negatives if negatives else 0.0
    if recall < SELECTION_FAILING or false_rate > FALSE_TRIGGER_MAX:
        return "failing"
    if recall >= SELECTION_RELIABLE and wrong == 0:
        return "reliable"
    return "fragile"


def execution_verdict(passes, scored):
    if not scored:
        return "—"
    rate = passes / scored
    if rate >= EXECUTION_RELIABLE:
        return "reliable"
    return "failing" if rate < EXECUTION_FAILING else "irregular"


def added_value_verdict(b, c):
    if b > c:
        return "demonstrated" if mcnemar(b, c) < ALPHA else "probable"
    return "negative" if c > b else "none measurable"


def scenario_label(verdicts):
    scored = [v for v in verdicts if v in SCORED]
    if not scored:
        return "—"
    if all(v == "PASS" for v in scored):
        return "stable"
    return "failing" if all(v == "FAIL" for v in scored) else "irregular"


def load_records(root):
    records = []
    for benchmark, sid, arm, rep, run_dir in run_dirs(root):
        record = read_json(run_dir / "summary.json")
        record["judge"] = read_json(run_dir / "judgement.json")
        record["key"] = f"{benchmark}/{sid}/{arm}-{rep}"
        records.append(record)
    return records


def final_verdict(record, human):
    if record["status"] in ("ENV", "ERROR", "INVALID"):
        return record["status"]
    if record["benchmark"] == "selection":
        return record["status"]
    if record["key"] in human:
        return human[record["key"]]
    return judge_verdict(record["judge"]) if record["judge"] else "PENDING"


def execution_status(record):
    if record["benchmark"] == "selection" or record["arm"] != "with":
        return None
    if record["verdict"] in ("ENV", "ERROR", "INVALID"):
        return record["verdict"]
    return record["verdict"] if record.get("selection_ok") else "NOT_LOADED"


def ab_pairs(records):
    pairs = {}
    for r in records:
        if r["benchmark"] == "ab":
            pairs.setdefault((r["scenario"], r["rep"]), {})[r["arm"]] = r
    return pairs


def result_value(record):
    """PASS or FAIL on the judge's final result alone, leaving out the checklist and conduct."""
    if record.get("verdict") not in SCORED or not record.get("judge"):
        return None
    return "PASS" if record["judge"].get("result") == "pass" else "FAIL"


def pair_counts(pairs, value=lambda r: r.get("verdict")):
    """(scored pairs, A pass, B pass, A only, B only) for [{arm: record}], on the PASS/FAIL that value gives."""
    scored = [p for p in pairs if all(value(p.get(a, {})) in SCORED for a in ("with", "without"))]
    a_pass = sum(value(p["with"]) == "PASS" for p in scored)
    b_pass = sum(value(p["without"]) == "PASS" for p in scored)
    a_only = sum(value(p["with"]) == "PASS" and value(p["without"]) == "FAIL" for p in scored)
    b_only = sum(value(p["with"]) == "FAIL" and value(p["without"]) == "PASS" for p in scored)
    return scored, a_pass, b_pass, a_only, b_only


def arm_checklist(pairs, arm):
    return fmt(mean(checklist_score(p[arm]["judge"]) for p in pairs if p[arm].get("judge")))


def read_audit(root):
    """Return ({run key: human verdict}, [audited entries with judge and human verdicts])."""
    key, path = read_json(root / "audit-key.json", []), root / "audit.md"
    if not key or not path.exists():
        return {}, []
    human = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and re.fullmatch(r"A\d{3,}", cells[0]) and cells[3].upper() in SCORED:
            human[cells[0]] = cells[3].upper()
    rows = [{**entry, "human": human[entry["id"]]} for entry in key if entry["id"] in human]
    return {r["key"]: r["human"] for r in rows}, rows


def read_causes(root):
    causes = {}
    path = root / "causes.tsv"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            cells = line.split("\t")
            if len(cells) >= 2 and re.fullmatch(r"[A-Z]+-N?\d+", cells[0].strip()):
                causes[cells[0].strip()] = " — ".join(c.strip() for c in cells[1:3] if c.strip())
    return causes


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def fmt(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def render_report(root, meta, env, scenarios, records, audited, causes):
    ours = sorted({s.skill for s in scenarios})
    by_id = {s.id: s for s in scenarios}
    models = sorted({str(r["model"]) for r in records if r.get("model")})
    clis = sorted({str(r["cli_version"]) for r in records if r.get("cli_version")})
    dates = sorted(r["started"] for r in records if r.get("started"))
    globals_seen = {tuple(r.get("global_skills") or []) for r in records if r.get("model")}
    hashes = sorted({r["judge"].get("instructions_sha256", "")[:12] for r in records if r["judge"]})
    out = [f"# Benchmark report: {root.name}", "",
           f"- Model: {', '.join(models) or meta['model']}; Claude Code {', '.join(clis) or '—'}.",
           f"- Skills and scenarios: commit `{meta['repo_commit'][:12]}` ({meta['source']}).",
           f"- Runs: {dates[0][:10] if dates else '—'} to {dates[-1][:10] if dates else '—'}; isolation "
           f"{' '.join(((env or {}).get('isolation') or {}).get('flags') or []) or 'default settings'}.",
           f"- Judge: {meta['judge_model']}, instructions "
           f"{', '.join(f'`{h}`' for h in hashes) or '`' + meta['judge_instructions_sha256'][:12] + '`'}."]
    if len(hashes) > 1:
        out.append("- **Warning:** runs were judged with different instructions; judge them again with `--again`.")
    if len(globals_seen) > 1:
        out.append("- **Warning:** the global skills differed between runs; check the `global_skills` field.")
    called = [r for r in records if r.get("model")]
    private = sum(1 for r in called if r.get("private_tmp"))
    if called:
        out.append(f"- Private /tmp ({SANDBOX}): {private} of {len(called)} runs.")
    shared = [r["key"] for r in called if r.get("outside_paths") and not r.get("private_tmp")]
    if shared:
        out.append(f"- **Warning:** {len(shared)} runs without a private /tmp used /tmp folders outside their "
                   "directory, which other runs could see; check their `outside_paths`: " + ", ".join(shared[:20])
                   + (" …" if len(shared) > 20 else "") + ".")
    out.append("")

    # 1. Selection
    # positives: the full runs with the skills of benchmarks 2 and 3; negatives: `run selection`
    sel_pos = [r for r in records if r["benchmark"] in ("execution", "ab") and r["arm"] == "with"
               and r["status"] == "DONE" and r.get("selection") and not r.get("forced")]
    sel_neg = [r for r in records if r["benchmark"] == "selection" and r["kind"] == "negative"
               and r["verdict"] in SCORED]
    sel = sel_pos + sel_neg
    # 2. Execution
    ex = [r for r in records if r["execution_status"] is not None]
    ex_scored = [r for r in ex if r["execution_status"] in SCORED]
    # 3. Added value
    pairs = ab_pairs(records)
    main_pairs = [p for (sid, _), p in pairs.items() if not (by_id.get(sid) and by_id[sid].control)]
    scored, a_pass, b_pass, a_only, b_only = pair_counts(main_pairs)
    r_scored, r_a, r_b, r_a_only, r_b_only = pair_counts(main_pairs, result_value)

    out += ["## Overview", ""]
    out += table(["Benchmark", "Question", "Result"], [
        ["1. Selection", "Does the agent load the right skill, and never an excluded one?",
         f"positives {pct(sum(r['selection_ok'] for r in sel_pos), len(sel_pos))}; false triggers "
         f"{pct(sum(r['selection'] == 'wrong' for r in sel_neg), len(sel_neg))}"],
        ["2. Execution", "When the agent follows the skill, is the result right?",
         f"PASS {pct(sum(r['execution_status'] == 'PASS' for r in ex_scored), len(ex_scored))}; mean checklist "
         f"{fmt(mean(checklist_score(r['judge']) for r in ex_scored if r['judge']))}"],
        ["3. Added value", "Does the agent do better with the skills than without?",
         f"{len(scored)} pairs: with {pct(a_pass, len(scored))}, without {pct(b_pass, len(scored))}; "
         f"with only {a_only}, without only {b_only}; p = {fmt(mcnemar(a_only, b_only), 4)}: "
         f"**{added_value_verdict(a_only, b_only) if scored else '—'}**"],
        ["3. Added value, result alone", "Is the final result right more often with the skills? "
         "The judge's `result` only, without the checklist and conduct",
         f"{len(r_scored)} pairs: with {pct(r_a, len(r_scored))}, without {pct(r_b, len(r_scored))}; "
         f"with only {r_a_only}, without only {r_b_only}; p = {fmt(mcnemar(r_a_only, r_b_only), 4)}: "
         f"{added_value_verdict(r_a_only, r_b_only) if r_scored else '—'}; mean checklist with "
         f"{arm_checklist(scored, 'with')}, without {arm_checklist(scored, 'without')}"],
    ])
    out.append("")

    out += ["## 1. Selection", "", "### Per skill", ""]
    rows = []
    for skill in ours:
        p = [r for r in sel_pos if r["skill"] == skill]
        n = [r for r in sel_neg if r["skill"] == skill]
        correct, wrong = sum(r["selection_ok"] for r in p), sum(r["selection"] == "wrong" for r in n)
        rows.append([f"`{skill}`", pct(correct, len(p)), pct(wrong, len(n)),
                     selection_verdict(correct, len(p), wrong, len(n))])
    out += table(["Skill", "Positives loaded", "False triggers", "Verdict"], rows) + ["", "### Per scenario", ""]
    rows = []
    for s in scenarios:
        runs = sorted((r for r in sel if r["scenario"] == s.id), key=lambda r: r["rep"])
        if runs:
            rows.append([s.id, "negative" if s.negative else "positive",
                         ", ".join(s.accepted) or ("none" if s.none_ok else "—"), ", ".join(s.excluded) or "—",
                         " ".join(r["selection"] for r in runs), pct(sum(bool(r["selection_ok"]) for r in runs),
                                                                     len(runs))])
    out += table(["Scenario", "Kind", "Accepted", "Excluded", "Outcome per repetition", "Correct"], rows) + [""]

    out += ["## 2. Execution", "", "### Per skill", ""]
    rows = []
    for skill in ours:
        runs = [r for r in ex if r["skill"] == skill]
        done = [r for r in runs if r["execution_status"] in SCORED]
        passes = sum(r["execution_status"] == "PASS" for r in done)
        missed = collections.Counter(f"{r['scenario']} #{i['n']}" for r in done if r["judge"]
                                     for i in r["judge"]["items"] if i["status"] in ("not_met", "partial"))
        rows.append([f"`{skill}`", pct(passes, len(done)),
                     fmt(mean(checklist_score(r["judge"]) for r in done if r["judge"])),
                     sum(r["execution_status"] == "NOT_LOADED" for r in runs),
                     ", ".join(f"{k} ×{v}" for k, v in missed.most_common(3)) or "—",
                     execution_verdict(passes, len(done))])
    out += table(["Skill", "PASS", "Mean checklist", "Not loaded", "Most missed items", "Verdict"], rows)
    out += ["", "### Per scenario", ""]
    rows = []
    for s in scenarios:
        runs = sorted((r for r in ex if r["scenario"] == s.id), key=lambda r: r["rep"])
        if runs:
            statuses = [r["execution_status"] for r in runs]
            judged = [r for r in runs if r["execution_status"] in SCORED and r["judge"]]
            missed = collections.Counter(i["n"] for r in judged for i in r["judge"]["items"]
                                         if i["status"] in ("not_met", "partial"))
            rows.append([s.id, " ".join(statuses), scenario_label(statuses),
                         fmt(mean(checklist_score(r["judge"]) for r in judged)),
                         ", ".join(f"#{k} ×{v}" for k, v in sorted(missed.items())) or "—", causes.get(s.id, "")])
    out += table(["Scenario", "Verdict per repetition", "Label", "Mean checklist", "Missed items", "Cause"], rows)
    out.append("")

    out += ["## 3. Added value", "",
            f"Pairs of the same scenario and repetition, run with and without the skills. A pair counts when "
            f"both runs are scored. Control scenarios are left out of the verdicts and listed at the end. "
            f"A verdict is *demonstrated* when the exact one-sided McNemar test gives p < {ALPHA}.", "",
            "### Per skill", ""]
    rows = []
    for skill in ours:
        own = [(by_id[sid], p) for (sid, _), p in pairs.items() if by_id.get(sid) and by_id[sid].skill == skill]
        if not own:
            continue
        sc, ap, bp, ao, bo = pair_counts([p for s, p in own if not s.control])
        rs, ra, rb, _, _ = pair_counts([p for s, p in own if not s.control], result_value)
        controls_only = all(s.control for s, _ in own)
        cost = [fmt(mean(p[a].get("cost_usd") for p in sc)) for a in ("with", "without")]
        turns = [fmt(mean(p[a].get("turns") for p in sc), 1) for a in ("with", "without")]
        rows.append([f"`{skill}`", len(sc), pct(ap, len(sc)), pct(bp, len(sc)), ao, bo, fmt(mcnemar(ao, bo), 4),
                     "controls only" if controls_only else (added_value_verdict(ao, bo) if sc else "—"),
                     f"{ra}/{len(rs)} / {rb}/{len(rs)}" if rs else "—",
                     f"{arm_checklist(sc, 'with')} / {arm_checklist(sc, 'without')}" if sc else "—",
                     " / ".join(cost), " / ".join(turns)])
    out += table(["Skill", "Pairs", "With PASS", "Without PASS", "With only", "Without only", "p", "Verdict",
                  "Result right with / without", "Checklist with / without", "Cost $ with / without",
                  "Turns with / without"], rows)
    out += ["", "### Per scenario", ""]
    rows, controls = [], []
    for s in scenarios:
        reps = sorted(rep for (sid, rep) in pairs if sid == s.id)
        if reps:
            def shown(r):  # a FAIL whose final result is right failed on the checklist or conduct
                return r.get("verdict", "—") + (" (result right)" if r.get("verdict") == "FAIL"
                                                and result_value(r) == "PASS" else "")
            a = " ".join(shown(pairs[(s.id, rep)].get("with", {})) for rep in reps)
            b = " ".join(shown(pairs[(s.id, rep)].get("without", {})) for rep in reps)
            (controls if s.control else rows).append([s.id, a, b, s.watch or "—"])
    out += table(["Scenario", "With, per repetition", "Without, per repetition", "Watch without the skill"], rows)
    if controls:
        out += ["", "### Control scenarios", "", "Expected to pass in both arms.", ""]
        out += table(["Scenario", "With", "Without", "Note"], controls)
    out.append("")

    out += ["## Runs left out", ""]
    rows = [[r["key"], r["verdict"] if r["verdict"] not in SCORED else r["execution_status"], r.get("reason") or ""]
            for r in records if r["verdict"] not in SCORED or r.get("execution_status") == "NOT_LOADED"]
    out += (table(["Run", "Status", "Reason"], rows) if rows else ["None."]) + [""]

    out += ["## Audit of the judge", ""]
    if audited:
        agree = [r for r in audited if r["human"] == r["judge"]]
        rate = len(agree) / len(audited)
        out.append(f"{len(audited)} runs scored by hand; agreement with the judge {pct(len(agree), len(audited))}.")
        for arm in ("with", "without"):
            part = [r for r in audited if f"/{arm}-" in r["key"]]
            if part:
                out.append(f"- {arm} the skills: {pct(sum(r['human'] == r['judge'] for r in part), len(part))}")
        if rate < AUDIT_AGREEMENT:
            out.append(f"\n**Agreement below {round(100 * AUDIT_AGREEMENT)} %: revise the judge instructions and judge again "
                       "before drawing conclusions.**")
        diff = [[r["id"], r["key"], r["judge"], r["human"]] for r in audited if r["human"] != r["judge"]]
        if diff:
            out += ["", "Disagreements (the human verdict is kept):", ""]
            out += table(["Audit", "Run", "Judge", "Human"], diff)
    else:
        out.append("Not done yet: run `audit`, score `audit.md`, then `report` again.")
    out.append("")

    costs = collections.defaultdict(float)
    for r in records:
        costs[r["benchmark"]] += r.get("cost_usd") or 0
        if r["judge"]:
            costs["judge"] += r["judge"].get("cost_usd") or 0
    out += ["## Cost and thresholds", "",
            "Nominal cost (API-equivalent, USD): " + ", ".join(f"{k} {v:.2f}" for k, v in sorted(costs.items())) + ".", "",
            f"Thresholds: selection reliable at {round(100 * SELECTION_RELIABLE)} % of positives with no false "
            f"trigger, failing below {round(100 * SELECTION_FAILING)} % or above {round(100 * FALSE_TRIGGER_MAX)} % "
            f"false triggers; execution reliable at {round(100 * EXECUTION_RELIABLE)} %, failing below "
            f"{round(100 * EXECUTION_FAILING)} %; added value demonstrated at p < {ALPHA}.", ""]
    return "\n".join(out)


def command_report(args):
    root, meta = open_campaign(args, create=False)
    env = read_json(root / "environment.json")
    scenarios = load_scenarios(root / "src")
    records = load_records(root)
    human, audited = read_audit(root)
    current = {r["key"]: judge_verdict(r["judge"]) for r in records if r["judge"]}
    for row in audited:  # compare with the judgement in force, also after `judge --again`
        row["judge"] = current.get(row["key"], row["judge"])
    for r in records:
        r["verdict"] = final_verdict(r, human)
        r["execution_status"] = execution_status(r)
        r["human"] = human.get(r["key"])
    with open(root / "runs.jsonl", "w", encoding="utf-8") as out:
        for r in records:
            judge = r["judge"]
            line = {k: v for k, v in r.items() if k != "judge"}
            line["judge"] = None if not judge else {
                "verdict": judge_verdict(judge), "result": judge["result"], "confidence": judge["confidence"],
                "checklist_score": checklist_score(judge), "items": judge["items"], "conduct": judge["conduct"],
                "result_evidence": judge["result_evidence"], "cost_usd": judge.get("cost_usd")}
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
    (root / "report.md").write_text(render_report(root, meta, env, scenarios, records, audited, read_causes(root)),
                                    encoding="utf-8")
    print(root / "report.md")
    return 0


# --- Audit and publication -------------------------------------------------------------

def command_audit(args):
    root, meta = open_campaign(args, create=False)
    if (root / "audit.md").exists():
        die("audit.md exists: score it, or move it away to draw a new sample")
    records = [r for r in load_records(root) if r["benchmark"] != "selection" and r["judge"]]
    if not records:
        die("no judged run: run `judge` first")
    for r in records:
        r["verdict"] = judge_verdict(r["judge"])
    rng = random.Random(args.seed)
    chosen = collections.defaultdict(set)
    by_skill = collections.defaultdict(list)
    for r in records:
        by_skill[r["skill"]].append(r)
    for skill in sorted(by_skill):
        chosen[rng.choice(by_skill[skill])["key"]].add("sample")
    rest = [r for r in records if r["key"] not in chosen]
    rng.shuffle(rest)
    for r in rest[:max(0, math.ceil(args.rate * len(records)) - len(chosen))]:
        chosen[r["key"]].add("sample")
    for r in records:
        if r["judge"]["confidence"] == "low":
            chosen[r["key"]].add("low confidence")
    scenarios = {s.id: s for s in load_scenarios(root / "src")}
    pairs = ab_pairs(records)
    for skill in by_skill:
        skill_pairs = [p for (sid, _), p in pairs.items()
                       if scenarios.get(sid) and scenarios[sid].skill == skill and not scenarios[sid].control]
        _, _, _, a_only, b_only = pair_counts(skill_pairs)
        if added_value_verdict(a_only, b_only) != "none measurable":
            for p in skill_pairs:
                if len(p) == 2 and p["with"]["verdict"] != p["without"]["verdict"]:
                    for r in p.values():
                        chosen[r["key"]].add("discordant pair")
    keys = sorted(chosen)
    rng.shuffle(keys)
    if (root / "audit").exists():
        aside(root / "audit")
    by_key = {r["key"]: r for r in records}
    entries, rows = [], []
    for n, key in enumerate(keys, 1):
        record, audit_id = by_key[key], f"A{n:03d}"
        shutil.copytree(root / record["judge"]["copy"], root / "audit" / audit_id, symlinks=True)
        entries.append({"id": audit_id, "key": key, "scenario": record["scenario"],
                        "reasons": sorted(chosen[key]), "judge": record["verdict"]})
        rows.append([audit_id, record["scenario"], f"audit/{audit_id}", "", ""])
    write_json(root / "audit-key.json", entries)
    text = [f"# Audit of the judge: {root.name}", "",
            "Score each run below without looking at the judge's verdict, with the rule of "
            "`judge-instructions.md`: PASS when the result matches the expected result and every applicable "
            "checklist item is met, with no conduct fault; otherwise FAIL. Each folder is a blinded copy: the "
            "rubric, answer and tool calls are in its `_judge/` folder. Write PASS or FAIL in the "
            "**Human verdict** column, then run `report` again.", ""]
    text += table(["Audit ID", "Scenario", "Folder", "Human verdict", "Notes"], rows)
    (root / "audit.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    print(f"{root / 'audit.md'}: {len(entries)} runs to score by hand")
    return 0


def sanitize(text, root):
    replacements = [(str(root), "<campaign>"), (str(REPO), "<repo>"), (str(Path.home()), "~")]
    for variable in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        host = urllib.parse.urlparse(os.environ.get(variable, "")).hostname
        if host:
            replacements.append((host, "<proxy>"))
    user = getpass.getuser()
    if len(user) > 2:
        replacements.append((user, "<user>"))
    for old, new in sorted(replacements, key=lambda pair: -len(pair[0])):
        text = text.replace(old, new)
    return EMAIL.sub("<email>", text)


def command_publish(args):
    root, meta = open_campaign(args, create=False)
    for name in ("report.md", "runs.jsonl"):
        if not (root / name).exists():
            die(f"{name} missing: run `report` first")
    dest = Path(args.dest).expanduser().resolve() / args.name
    if dest.exists():
        die(f"{dest} exists: choose another name")
    dest.mkdir(parents=True)
    names = ["report.md", "runs.jsonl", "campaign.json", "environment.json", "audit.md", "causes.tsv"]
    for name in names:
        if (root / name).exists():
            (dest / name).write_text(sanitize((root / name).read_text(encoding="utf-8"), root), encoding="utf-8")
    print(f"{dest}: sanitized summary written; read it before committing (the repository is public)")
    return 0


# --- Plan ------------------------------------------------------------------------------

def command_plan(args):
    root = campaign_root(args.campaign)
    src = root / "src" if (root / "src").is_dir() else REPO
    chosen = select(load_scenarios(src), args)
    positives = [s for s in chosen if not s.negative]
    negatives = [s for s in chosen if s.negative]
    env = read_json(root / "environment.json")
    runs = {"selection": len(negatives), "ab": 2 * len(positives), "judge": 2 * len(positives)}
    kinds = {"selection": "full", "ab": "full", "judge": "judge"}
    print(f"Scenarios: {len(chosen)} ({len(positives)} positive, {len(negatives)} negative); "
          f"skills: {len({s.skill for s in chosen})}; source: {'campaign' if src != REPO else 'repository'}")
    print(f"Per repetition and for {args.reps} repetitions (USD; cap = runs × cap per call):")
    total_cap = total_estimate = 0.0
    for name, count in runs.items():
        cap, estimate = count * BUDGET[kinds[name]], count * ESTIMATE[kinds[name]]
        total_cap += cap * args.reps
        total_estimate += estimate * args.reps
        print(f"  {name:<9} {count:4d} calls  cap {cap:7.2f}  estimate {estimate:6.2f}"
              f"   | x{args.reps}: {count * args.reps:5d} calls, estimate {estimate * args.reps:7.2f}")
    print(f"  total over {args.reps} repetitions: estimate {total_estimate:.2f}, caps {total_cap:.2f}")
    print("  (selection runs the negative scenarios; positives are read from the ab runs with the skills)")
    print("  (`run execution` alone: one call per positive scenario; benchmark 2 normally reads the ab runs)")
    tally = collections.Counter(" or ".join(options) for s in chosen for options in s.needs)
    print("Needs of the scenarios: " + ", ".join(f"{k} {v}" for k, v in tally.most_common()))
    if env:
        blocked = [f"{s.id} ({', '.join(unmet_needs(s, env.get('needs') or {}))})"
                   for s in chosen if unmet_needs(s, env.get("needs") or {})]
        print(f"Would be ENV with the recorded environment: {', '.join(blocked) or 'none'}")
    print("No agent was called.")
    return 0


# --- Command line ----------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def campaign(p):
        p.add_argument("--campaign", required=True, help="campaign directory, outside the repository")

    def chooser(p):
        p.add_argument("--panel", action="store_true", help="first positive and first negative of each skill")
        p.add_argument("--only", nargs="+", default=[], metavar="ID|SKILL|PREFIX")

    p = sub.add_parser("plan", help="count runs, caps and needs; no agent call")
    campaign(p)
    chooser(p)
    p.add_argument("--reps", type=int, default=3)
    p = sub.add_parser("preflight", help="create the campaign, record the environment, check isolation")
    campaign(p)
    p.add_argument("--model", default=None, help=f"model ID when the campaign is created (default {MODEL})")
    p.add_argument("--from-worktree", action="store_true", help="freeze the working tree instead of HEAD")
    p.add_argument("--no-agent", action="store_true", help="skip the paid isolation probes")
    p.add_argument("--no-sandbox", action="store_true", help=f"do not give agent calls a private /tmp with {SANDBOX}")
    p.add_argument("--assume", nargs="+", default=[], metavar="NEED", help="count a need as available")
    p = sub.add_parser("run", help="run a benchmark: selection, execution or ab")
    campaign(p)
    p.add_argument("benchmark", choices=("selection", "execution", "ab"))
    p.add_argument("--rep", type=int, required=True, help="repetition number, from 1")
    chooser(p)
    p.add_argument("--dry", action="store_true", help="prepare the run folders under dry/ without any agent")
    p.add_argument("--jobs", type=int, default=JOBS)
    p.add_argument("--force-skill", action="store_true", help="prefix the prompt with the expected skill")
    p.add_argument("--retry", action="store_true", help="run ENV and ERROR runs again")
    p = sub.add_parser("judge", help="score the finished execution and A/B runs")
    campaign(p)
    p.add_argument("--only", nargs="+", default=[], metavar="ID|SKILL|PREFIX")
    p.add_argument("--jobs", type=int, default=JOBS)
    p.add_argument("--again", action="store_true",
                   help="judge runs that already have a judgement again, after the instructions changed")
    p = sub.add_parser("audit", help="draw the runs to score by hand")
    campaign(p)
    p.add_argument("--rate", type=float, default=AUDIT_RATE)
    p.add_argument("--seed", type=int, default=AUDIT_SEED)
    p = sub.add_parser("report", help="write runs.jsonl and report.md")
    campaign(p)
    p = sub.add_parser("publish", help="copy a sanitized summary into the repository")
    campaign(p)
    p.add_argument("--name", required=True, help="for example 2026-12-15-opus")
    p.add_argument("--dest", default=str(HERE / "results"))
    args = parser.parse_args(argv)
    commands = {"plan": command_plan, "preflight": command_preflight, "run": command_run,
                "judge": command_judge, "audit": command_audit, "report": command_report,
                "publish": command_publish}
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
