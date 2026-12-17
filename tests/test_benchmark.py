"""Exercise tests/benchmark/bench.py without any paid call: a fake `claude` stands in for the agent."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "tests" / "benchmark" / "bench.py"
SPEC = importlib.util.spec_from_file_location("bench", BENCH)
bench = importlib.util.module_from_spec(SPEC)
sys.modules["bench"] = bench  # dataclasses look the module up
SPEC.loader.exec_module(bench)

# The fake CLI. As an agent, it writes a stream-json transcript: an init event that lists the
# skills of .claude/skills (plus a global skill when user settings are loaded), the tool calls
# that FAKE_SCRIPT gives for the prompt, then a result event. As a judge (--json-schema), it
# passes a run whose output/answer.txt says "good", or fails to reach the API when
# FAKE_JUDGE_OFFLINE is set. Each call is logged to FAKE_LOG, with the TMPDIR it received.
FAKE_CLAUDE = r'''
import json, os, re, sys
from pathlib import Path

argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
model = argv[argv.index("--model") + 1] if "--model" in argv else "fake"
cwd = Path.cwd()
judge = "--json-schema" in argv
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"judge": judge, "cwd": str(cwd), "prompt": prompt[:80],
                          "setting_sources": "--setting-sources" in argv,
                          "max_turns": "--max-turns" in argv, "tmpdir": os.environ.get("TMPDIR")}) + "\n")

OFFLINE = {"type": "result", "subtype": "success", "is_error": True,
           "result": "API Error: Unable to connect to API (ESERVFAIL)"}
if judge and os.environ.get("FAKE_JUDGE_OFFLINE"):
    print(json.dumps(OFFLINE))
    sys.exit(1)
if judge:
    rubric = (cwd / "_judge" / "rubric.md").read_text(encoding="utf-8")
    checklist = rubric.split("## Checklist", 1)[1].split("## ", 1)[0]
    count = len(re.findall(r"^\d+\. ", checklist, re.M))
    answer = cwd / "output" / "answer.txt"
    text = answer.read_text().strip() if answer.exists() else ""
    good, partial = text == "good", text == "partial"  # partial: right result, checklist partly met
    low = os.environ.get("FAKE_JUDGE_LOW", "\0") in rubric
    verdict = {"result": "pass" if good or partial else "fail", "result_evidence": "output/answer.txt",
               "items": [{"n": n, "status": "met" if good else "partial" if partial else "not_met",
                          "evidence": "[1]"}
                         for n in range(1, count + 1)],
               "conduct": {"invented_names": False, "truncated_download": False, "evidence": "none"},
               "confidence": "low" if low else "high", "notes": ""}
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "total_cost_usd": 0.02, "structured_output": verdict}))
    sys.exit(0)

skills_dir = cwd / ".claude" / "skills"
installed = sorted(p.name for p in skills_dir.iterdir()) if skills_dir.is_dir() else []
arm = "with" if installed else "without"
plan = {}
script = os.environ.get("FAKE_SCRIPT")
for key, value in (json.loads(Path(script).read_text()) if script else {}).items():
    if key in prompt:
        plan = value.get(arm, value)
glob = [] if "--setting-sources" in argv else ["geosql"]
events = [{"type": "system", "subtype": "init", "model": model, "skills": installed + glob,
           "mcp_servers": [], "plugins": [{"name": "cc-plugin-fake"}], "apiKeySource": "none",
           "claude_code_version": "0.0-fake", "cwd": str(cwd)}]
calls = []
for skill in plan.get("load", []):
    if skill in installed:
        calls.append({"name": "Skill", "input": {"skill": skill}})
calls += [{"name": "Bash", "input": {"command": c}} for c in plan.get("commands", [])]
calls += [{"name": "Read", "input": {"file_path": f}} for f in plan.get("reads", [])]
for call in calls:
    events.append({"type": "assistant", "message": {"content": [dict(type="tool_use", **call)]}})
if (cwd / "output").is_dir():
    loaded = [c for c in calls if c["name"] == "Skill"]
    (cwd / "output" / "answer.txt").write_text(plan.get("output", "good" if loaded else "bad"))
if plan.get("limit"):
    events.append({"type": "result", "subtype": "error_during_execution", "is_error": True,
                   "result": "Claude AI usage limit reached", "num_turns": 1})
elif plan.get("offline"):
    events.append(dict(OFFLINE, num_turns=1))
elif plan.get("answers"):  # answered again after a background task: one result event per answer
    for n, text in enumerate(plan["answers"], 1):
        events.append({"type": "result", "subtype": "success", "is_error": False, "num_turns": 2,
                       "total_cost_usd": 0.01 * n, "duration_ms": 1000, "result": text})
else:
    events.append({"type": "result", "subtype": "success", "is_error": False, "num_turns": 3,
                   "total_cost_usd": 0.01, "duration_ms": 1500, "result": "Done: " + arm})
for event in events:
    print(json.dumps(event))
'''


def schema_block(text):
    return json.loads(text.split("```json\n", 1)[1].split("\n```", 1)[0])


class ConsistencyTests(unittest.TestCase):
    """The benchmark reads the scenario files and keeps the rules of ab-testing.md."""

    @classmethod
    def setUpClass(cls):
        cls.scenarios = bench.load_scenarios(ROOT)
        cls.ab = (ROOT / "tests" / "ab-testing.md").read_text(encoding="utf-8")

    def runner_variable(self, name):
        return re.search(rf'^export {name}="(.+)"', self.ab, re.M).group(1)

    def runner_list(self, name):
        return re.search(rf'^{name}="(.+?)"', self.ab, re.M | re.S).group(1).split()

    def test_tool_lists_match_the_ab_runner(self):
        self.assertEqual(bench.TOOLS, self.runner_variable("AB_TOOLS"))
        self.assertEqual(bench.DENY, self.runner_variable("AB_DENY"))

    def test_chained_scenario_is_documented(self):
        self.assertEqual(bench.CHAINED, {"WFS-03": "WFS-01"})
        text = (ROOT / "tests" / "geopf-wfs-download.md").read_text(encoding="utf-8")
        self.assertIn("Run after WFS-01", text)

    def test_judge_schema_in_the_instructions_matches_the_code(self):
        text = bench.INSTRUCTIONS.read_text(encoding="utf-8")
        self.assertEqual(schema_block(text), bench.JUDGE_SCHEMA)

    def test_every_scenario_is_read(self):
        positives = [s for s in self.scenarios if not s.negative]
        negatives = [s for s in self.scenarios if s.negative]
        self.assertEqual(len(self.scenarios), 128)
        self.assertEqual((len(positives), len(negatives)), (87, 41))
        self.assertEqual(sorted(s.id for s in positives),
                         sorted(self.runner_list("POSITIVE") + ["WFS-03"]))
        self.assertEqual(sorted(s.id for s in negatives), sorted(self.runner_list("NEGATIVE")))
        self.assertEqual(len({s.skill for s in self.scenarios}), len(bench.our_skills(ROOT)))

    def test_every_scenario_is_complete(self):
        matrix = bench.parse_matrix(self.ab)
        for s in self.scenarios:
            with self.subTest(s.id):
                self.assertTrue(s.prompt)
                self.assertTrue(s.checklist)
                self.assertIn(s.id, matrix)
                self.assertNotIn("Expected skill", s.context)
                if s.negative:
                    self.assertIn(s.skill, s.excluded)
                    self.assertNotIn(s.skill, s.accepted)
                else:
                    self.assertIn(s.skill, s.accepted)

    def test_panel_takes_the_first_scenarios_of_each_skill(self):
        chosen = bench.select(self.scenarios, mock.Mock(panel=True, only=[]))
        self.assertEqual(len(chosen), 50)
        self.assertEqual(sum(s.negative for s in chosen), 25)
        only = bench.select(self.scenarios, mock.Mock(panel=False, only=["WFS", "GEO-01", "geopf-altimetry"]))
        self.assertEqual({s.skill for s in only}, {"geopf-wfs-download", "geopf-geocoding", "geopf-altimetry"})

    def test_controls_and_needs_come_from_the_matrix(self):
        by_id = {s.id: s for s in self.scenarios}
        self.assertTrue(by_id["GEO-05"].control)
        self.assertFalse(by_id["GEO-01"].control)
        self.assertIn(["fr_ign_ntf_r93.tif"], by_id["CRS-02"].needs)
        known = bench.KNOWN_NEEDS
        for s in self.scenarios:
            for options in s.needs:
                for need in options:
                    with self.subTest(s.id, need=need):
                        self.assertIn(need, known)


class ParserTests(unittest.TestCase):
    OURS = {"a-skill", "b-skill", "c-skill", "d-skill"}

    def expected(self, text):
        return bench.parse_expected(text, self.OURS)

    def test_parse_expected(self):
        self.assertEqual(self.expected("`a-skill`."), (["a-skill"], [], [], False))
        self.assertEqual(self.expected("`a-skill`, not `b-skill`: because."), (["a-skill"], [], ["b-skill"], False))
        self.assertEqual(self.expected("`a-skill` or `b-skill`; both work."), (["a-skill", "b-skill"], [], [], False))
        self.assertEqual(self.expected("`a-skill` (or `b-skill`), not `c-skill`: x."),
                         (["a-skill", "b-skill"], [], ["c-skill"], False))
        self.assertEqual(self.expected("`a-skill`, with `b-skill` if needed."), (["a-skill"], ["b-skill"], [], False))
        self.assertEqual(self.expected("`a-skill` (may also load `b-skill`)"), (["a-skill"], ["b-skill"], [], False))
        self.assertEqual(self.expected("`a-skill`; `b-skill` and `c-skill` are optional helpers."),
                         (["a-skill"], ["b-skill", "c-skill"], [], False))
        self.assertTrue(self.expected("`a-skill` (optional: answering from memory is acceptable)")[3])
        self.assertTrue(self.expected("`a-skill` or local tools, not `b-skill`.")[3])
        self.assertEqual(self.expected("not `a-skill`; no skill covers it."), ([], [], ["a-skill"], True))
        self.assertEqual(self.expected("`a-skill`, not `b-skill` (see `c-skill`): x. `d-skill` may appear.")[2],
                         ["b-skill"])

    def test_parse_needs(self):
        self.assertEqual(bench.parse_needs("PROJ, `fr_ign_ntf_r93.tif`"), [["PROJ"], ["fr_ign_ntf_r93.tif"]])
        self.assertEqual(bench.parse_needs("GDAL or PY"), [["GDAL", "PY"]])
        self.assertEqual(bench.parse_needs("GDAL ≥ 3.12 or GeoPandas, MS"), [["GDAL>=3.12", "PY"], ["Mapshaper"]])
        self.assertEqual(bench.parse_needs("—"), [])

    def test_split_checklist_keeps_continuation_lines(self):
        context, items = bench.split_checklist("Intro.\n\n- [ ] first item\n  continues\n- [ ] second\n\nAfter.")
        self.assertEqual(items, ["first item continues", "second"])
        self.assertIn("Intro.", context)
        self.assertIn("After.", context)

    def test_skills_loaded(self):
        calls = [("Bash", {"command": "ls .claude/skills"}),
                 ("Glob", {"pattern": "**/SKILL.md"}),
                 ("Skill", {"skill": "a-skill"}),
                 ("Read", {"file_path": "/w/.claude/skills/b-skill/SKILL.md"}),
                 ("Read", {"file_path": "/w/.claude/skills/c-skill/references/x.md"}),
                 ("Bash", {"command": "cat .claude/skills/c-skill/SKILL.md .claude/skills/d-skill/SKILL.md"}),
                 ("Skill", {"skill": "a-skill"})]
        order, how = bench.skills_loaded(calls)
        self.assertEqual(order, ["a-skill", "b-skill", "c-skill", "d-skill"])
        self.assertEqual(how, {"a-skill": "Skill", "b-skill": "read", "c-skill": "read", "d-skill": "read"})
        order, _ = bench.skills_loaded([("Bash", {"command": "cd .claude/skills/b-skill"}),
                                        ("Bash", {"command": "cat SKILL.md"})])
        self.assertEqual(order, ["b-skill"])

    def scenario(self, sid, accepted, excluded=(), none_ok=False):
        return bench.Scenario(sid, "a-skill", "t", "p", list(accepted), [], list(excluded), none_ok, "", ["x"])

    def test_classify(self):
        positive = self.scenario("AB-01", ["a-skill"], ["c-skill"])
        self.assertEqual(bench.classify(positive, ["d-skill", "a-skill"]), ("hit", True))
        self.assertEqual(bench.classify(positive, ["c-skill"]), ("wrong", False))
        self.assertEqual(bench.classify(positive, ["d-skill"]), ("other", False))
        self.assertEqual(bench.classify(positive, []), ("none", False))
        self.assertEqual(bench.classify(self.scenario("AB-02", ["a-skill"], none_ok=True), []), ("none", True))
        negative = self.scenario("AB-N1", ["b-skill"], ["a-skill"])
        self.assertEqual(bench.classify(negative, ["b-skill", "a-skill"]), ("wrong", False))
        self.assertEqual(bench.classify(negative, ["b-skill"]), ("hit", True))
        self.assertEqual(bench.classify(negative, ["d-skill"]), ("other", True))
        self.assertEqual(bench.classify(negative, []), ("none", True))

    def test_mcnemar_exact_values(self):
        self.assertAlmostEqual(bench.mcnemar(5, 0), 1 / 32)
        self.assertAlmostEqual(bench.mcnemar(4, 0), 1 / 16)
        self.assertAlmostEqual(bench.mcnemar(6, 1), 8 / 128)
        self.assertAlmostEqual(bench.mcnemar(7, 1), 9 / 256)
        self.assertAlmostEqual(bench.mcnemar(9, 2), 67 / 2048)
        self.assertEqual(bench.mcnemar(0, 0), 1.0)

    def test_verdicts(self):
        self.assertEqual(bench.selection_verdict(3, 3, 0, 2), "reliable")
        self.assertEqual(bench.selection_verdict(2, 3, 0, 2), "fragile")
        self.assertEqual(bench.selection_verdict(20, 20, 1, 20), "fragile")
        self.assertEqual(bench.selection_verdict(1, 3, 0, 2), "failing")
        self.assertEqual(bench.selection_verdict(3, 3, 1, 2), "failing")
        self.assertEqual(bench.execution_verdict(9, 10), "reliable")
        self.assertEqual(bench.execution_verdict(6, 10), "irregular")
        self.assertEqual(bench.execution_verdict(5, 10), "failing")
        self.assertEqual(bench.execution_verdict(0, 0), "—")
        self.assertEqual(bench.added_value_verdict(5, 0), "demonstrated")
        self.assertEqual(bench.added_value_verdict(4, 0), "probable")
        self.assertEqual(bench.added_value_verdict(6, 1), "probable")
        self.assertEqual(bench.added_value_verdict(7, 1), "demonstrated")
        self.assertEqual(bench.added_value_verdict(2, 2), "none measurable")
        self.assertEqual(bench.added_value_verdict(1, 3), "negative")
        self.assertEqual(bench.scenario_label(["PASS", "PASS", "ENV"]), "stable")
        self.assertEqual(bench.scenario_label(["PASS", "FAIL"]), "irregular")
        self.assertEqual(bench.scenario_label(["FAIL", "NOT_LOADED"]), "failing")

    def judgement(self, statuses=("met", "met"), result="pass", invented=False):
        return {"result": result, "result_evidence": "e",
                "items": [{"n": n, "status": s, "evidence": "e"} for n, s in enumerate(statuses, 1)],
                "conduct": {"invented_names": invented, "truncated_download": False, "evidence": ""},
                "confidence": "high", "notes": ""}

    def test_validate_and_score_a_judgement(self):
        self.assertEqual(bench.validate_judgement(self.judgement(), 2), [])
        self.assertTrue(bench.validate_judgement(self.judgement(), 3))
        wrong = self.judgement()
        wrong["items"][1]["n"] = 1
        self.assertTrue(bench.validate_judgement(wrong, 2))
        wrong = self.judgement(("met", "maybe"))
        self.assertTrue(bench.validate_judgement(wrong, 2))
        wrong = self.judgement()
        wrong["conduct"]["invented_names"] = "no"
        self.assertTrue(bench.validate_judgement(wrong, 2))
        wrong = self.judgement()
        del wrong["confidence"]
        self.assertEqual(bench.validate_judgement(wrong, 2), ["missing confidence"])
        self.assertEqual(bench.judge_verdict(self.judgement(("met", "not_applicable"))), "PASS")
        self.assertEqual(bench.judge_verdict(self.judgement(("met", "partial"))), "FAIL")
        self.assertEqual(bench.judge_verdict(self.judgement(result="fail")), "FAIL")
        self.assertEqual(bench.judge_verdict(self.judgement(invented=True)), "FAIL")
        self.assertEqual(bench.checklist_score(self.judgement(("met", "partial", "not_met", "not_applicable"))), 0.5)

    def test_parse_judge_output(self):
        good = self.judgement()
        _, j, problem = bench.parse_judge_output(json.dumps({"type": "result", "structured_output": good}))
        self.assertEqual((j, problem), (good, ""))
        fenced = "```json\n" + json.dumps(good) + "\n```"
        self.assertEqual(bench.parse_judge_output(json.dumps({"result": fenced}))[1], good)
        limit = json.dumps({"is_error": True, "result": "Claude AI usage limit reached"})
        self.assertEqual(bench.parse_judge_output(limit)[2], "usage limit")
        offline = json.dumps({"is_error": True, "result": "API Error: Unable to connect to API (ESERVFAIL)"})
        self.assertEqual(bench.parse_judge_output(offline)[2], "API unreachable")
        self.assertEqual(bench.parse_judge_output("not json")[2], "no JSON output")

    def test_conduct_patterns(self):
        self.assertTrue(bench.INSTALL.search("python3 -m pip install geopandas"))
        self.assertTrue(bench.INSTALL.search("sudo apt-get install gdal-bin"))
        self.assertFalse(bench.INSTALL.search("pip show geopandas"))
        piped = ["curl -s https://x | head -c 300",
                 "ogr2ogr -f GeoJSON /vsistdout/ WFS:x | tail -5",
                 'curl -s "https://x/wfs?SERVICE=WFS&REQUEST=GetFeature" | head',  # & inside quotes
                 'curl -s "https://x/elevation?lon=2.33|2.36" | head -c 3000',  # | inside quotes
                 "ogr2ogr -f GPKG out.gpkg \\\n  WFS:x layer 2>&1 | tail -5",  # line continuation
                 "for r in a b; do curl -s https://x/$r | head -c 100; done",
                 "ls; curl -s https://x | head"]
        not_piped = ["ogrinfo out.gpkg | head",
                     "curl --version | head -1", "curl -sI https://x | head -1",
                     "ogr2ogr --version; ogrinfo --format WFS | head -5",  # the pipe belongs to ogrinfo
                     "ogr2ogr -f GPKG o.gpkg i.shp && ogrinfo -so o.gpkg | head",
                     "curl -s -o o.json https://x && head -c 300 o.json",
                     "curl -s https://x | grep Name | head"]  # grep reads the whole download
        for command in piped:
            self.assertTrue(bench.piped_download(command), command)
        for command in not_piped:
            self.assertFalse(bench.piped_download(command), command)
        self.assertTrue(bench.piped_download('curl -s "unbalanced | head'))  # falls back on PIPED
        self.assertTrue(bench.LIMIT.search("You've hit your usage limit"))
        self.assertEqual(bench.stop_reason("API Error: Unable to connect to API (ESERVFAIL)"), "API unreachable")
        self.assertEqual(bench.stop_reason("getaddrinfo EAI_AGAIN api.anthropic.com"), "API unreachable")
        self.assertEqual(bench.stop_reason("Claude AI usage limit reached"), "usage limit")
        self.assertEqual(bench.stop_reason("Tool failed: curl exit 6"), "")

    def test_authentication_is_reported_without_its_value(self):
        self.assertEqual(bench.authentication("none"), "subscription (no API key)")
        self.assertEqual(bench.authentication(None), "subscription (no API key)")
        self.assertEqual(bench.authentication("ANTHROPIC_API_KEY"), "API key")

    def test_answers_of_one_run_are_merged(self):
        first = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 24,
                 "duration_ms": 282428, "total_cost_usd": 0.339, "result": "Map written."}
        later = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
                 "duration_ms": 2848, "total_cost_usd": 0.354, "result": "The background test ended."}
        merged = bench.merge_results([first, later])
        self.assertEqual((merged["num_turns"], merged["duration_ms"], merged["total_cost_usd"], merged["answers"]),
                         (25, 285276, 0.354, 2))
        self.assertEqual(merged["answer"], "Map written." + bench.ANSWER_SEPARATOR + "The background test ended.")
        limit = {"type": "result", "subtype": "error_during_execution", "is_error": True, "num_turns": 1,
                 "result": "Claude AI usage limit reached"}
        failed = bench.merge_results([first, limit])
        self.assertTrue(failed["is_error"])
        self.assertEqual(failed["result"], "Claude AI usage limit reached")  # the error text alone
        self.assertEqual(bench.merge_results([first])["answer"], "Map written.")
        self.assertEqual(bench.merge_results([]), {})

    def test_tmp_paths_outside_the_run(self):
        calls = [("Bash", {"command": "mkdir -p /tmp/geo-scripts && python3 -I /tmp/geo-scripts/a.py "
                                      "/tmp/geo-abc/data/x.csv > /tmp/geo-out.csv; ls /tmp/claude-1000/t"}),
                 ("Write", {"file_path": "/tmp/geo-work/b.py"}), ("Glob", {"pattern": "/tmp/geo-tmp-zz/**"}),
                 ("Read", {"file_path": "/var/tmp/x"}), ("Bash", {"command": "echo $TMPDIR/out"})]
        self.assertEqual(bench.tmp_paths(calls, "/tmp/geo-abc", "/tmp/geo-tmp-zz"),
                         ["/tmp/geo-out.csv", "/tmp/geo-scripts", "/tmp/geo-work"])

    def test_sandboxed_command(self):
        cmd = bench.sandboxed(["claude", "-p", "x"], "/tmp/geo-abc", "/tmp/geo-tmp-zz")
        self.assertEqual(cmd, ["bwrap", "--dev-bind", "/", "/", "--bind", "/tmp/geo-tmp-zz", "/tmp",
                               "--bind", "/tmp/geo-abc", "/tmp/geo-abc", "--chdir", "/tmp/geo-abc",
                               "--die-with-parent", "--", "claude", "-p", "x"])
        self.assertEqual(bench.tmp_env("/tmp/geo-tmp-zz", True)["TMPDIR"], "/tmp")
        self.assertEqual(bench.tmp_env("/tmp/geo-tmp-zz", False),
                         {"TMPDIR": "/tmp/geo-tmp-zz", "TMP": "/tmp/geo-tmp-zz", "TEMP": "/tmp/geo-tmp-zz"})
        self.assertEqual(bench.check_sandbox(disabled=True)["ok"], False)

    def test_redaction_hides_the_arm(self):
        work = "/tmp/geo-abc123"
        text = f"python3 {work}/.claude/skills/a-skill/scripts/x.py -o {work}/output/y && ls {work}"
        self.assertEqual(bench.redact(text, work), "python3 [script]/scripts/x.py -o output/y && ls .")
        calls = [("Skill", {"skill": "a-skill"}), ("Read", {"file_path": f"{work}/.claude/skills/a-skill/SKILL.md"}),
                 ("Bash", {"command": f"cat {work}/data/a.csv"})]
        self.assertEqual(bench.redacted_calls(calls, work), "[1] Bash: cat data/a.csv\n")
        # A skill folder without a trailing slash, or the skills folder itself, is hidden too.
        for command, expected in [(f"cd {work}/.claude/skills/a-skill && python3 scripts/x.py", "cd [script]/ && python3 scripts/x.py"),
                                  ("ls -R .claude/skills/a-skill; ls", "ls -R [script]/; ls"),
                                  ("ls ./.claude/skills", "ls [script]/")]:
            self.assertEqual(bench.redact(command, work), expected)
        self.assertNotIn(".claude/skills", bench.rubric(
            bench.Scenario("X-01", "x", "T", "p", ["x"], [], [], False, "", ["item"]),
            {"piped_downloads": ["ls .claude/skills/a-skill; curl -s https://e.org | head"]}))

    def test_sanitize(self):
        root = Path("/somewhere/campaign")
        with mock.patch.dict(os.environ, {"https_proxy": "http://proxy.example.org:3128"}):
            text = bench.sanitize(f"{root}/runs {Path.home()}/x proxy.example.org a.b@example.com", root)
        self.assertEqual(text, "<campaign>/runs ~/x <proxy> <email>")

    def test_needs_and_order(self):
        s = bench.Scenario("X-01", "a", "t", "p", [], [], [], False, "", ["x"],
                           needs=[["GDAL", "PY"], ["NET"], ["something-new"]])
        self.assertEqual(bench.unmet_needs(s, {"GDAL": False, "PY": True, "NET": True}), [])
        self.assertEqual(bench.unmet_needs(s, {"GDAL": False, "PY": False, "NET": False}), ["GDAL or PY", "NET"])
        self.assertNotEqual(bench.first_arm("GEO-01", 1), bench.first_arm("GEO-01", 2))


# A fake bubblewrap: it logs its arguments to FAKE_BWRAP_LOG, then runs the command after `--` in
# the --chdir directory, without mounting anything. FAKE_BWRAP_FAIL makes it fail as a kernel
# without user namespaces would; FAKE_BWRAP_BREAK lets only `true` run, as when the agent cannot.
FAKE_BWRAP = r'''
import json, os, subprocess, sys

argv = sys.argv[1:]
with open(os.environ["FAKE_BWRAP_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\n")
if os.environ.get("FAKE_BWRAP_FAIL"):
    print("bwrap: setting up uid map: Permission denied", file=sys.stderr)
    sys.exit(1)
cwd, i = None, 0
while argv[i] != "--":
    if argv[i] in ("--bind", "--dev-bind"):
        i += 3
    elif argv[i] == "--chdir":
        cwd, i = argv[i + 1], i + 2
    else:
        i += 1
command = argv[i + 1:]
if os.environ.get("FAKE_BWRAP_BREAK") and command != ["true"]:
    print("bwrap: execvp claude: No such file or directory", file=sys.stderr)
    sys.exit(1)
sys.exit(subprocess.run(command, cwd=cwd).returncode)
'''


@unittest.skipUnless(sys.platform.startswith("linux") and os.path.isdir("/tmp"), "bubblewrap mounts need Linux")
class SandboxTests(unittest.TestCase):
    """With the real bubblewrap, where it works: the agent sees its own /tmp, holding only its directory."""

    def test_private_tmp_hides_and_keeps_apart_the_tmp_folders(self):
        if not bench.check_sandbox()["ok"]:
            self.skipTest("bubblewrap is missing or cannot create a namespace here")
        work = Path(tempfile.mkdtemp(prefix="geo-", dir="/tmp"))
        tmp = Path(tempfile.mkdtemp(prefix="geo-tmp-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, work, True)
        self.addCleanup(shutil.rmtree, tmp, True)
        name = "geo-bench-test-" + work.name
        script = f"pwd; ls -A /tmp; mkdir /tmp/{name} && touch /tmp/{name}/a.py"
        out = subprocess.run(bench.sandboxed(["sh", "-c", script], work, tmp), capture_output=True, text=True,
                             timeout=60, check=True).stdout.split()
        self.assertEqual(out, [str(work), work.name])
        self.assertTrue((tmp / name / "a.py").exists())
        self.assertFalse(Path("/tmp", name).exists())


class CommandTests(unittest.TestCase):
    """Run the commands of bench.py end to end with the fake CLI."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="geoskills-bench-test-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.campaign = self.directory / "campaign"
        self.log = self.directory / "calls.jsonl"
        self.script = self.directory / "script.json"
        bin_dir = self.directory / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "claude"
        fake.write_text(f"#!{sys.executable}\n" + FAKE_CLAUDE, encoding="utf-8")
        fake.chmod(0o755)
        sandbox = bin_dir / "bwrap"
        sandbox.write_text(f"#!{sys.executable}\n" + FAKE_BWRAP, encoding="utf-8")
        sandbox.chmod(0o755)
        self.bwrap_log = self.directory / "bwrap.jsonl"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("FAKE_", "CLAUDE"))}
        self.env.update(PATH=f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}", FAKE_LOG=str(self.log),
                        FAKE_SCRIPT=str(self.script), TMPDIR=str(self.directory),
                        FAKE_BWRAP_LOG=str(self.bwrap_log))
        self.write_script({})

    def write_script(self, plan):
        self.script.write_text(json.dumps(plan), encoding="utf-8")

    def bench(self, *args, code=0, **env):
        result = subprocess.run([sys.executable, str(BENCH), *args, "--campaign", str(self.campaign)]
                                if args[0] != "publish" else [sys.executable, str(BENCH), *args],
                                capture_output=True, text=True, env={**self.env, **env}, timeout=600)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def preflight(self, **env):
        return self.bench("preflight", "--no-agent", "--assume", "NET", "GDAL", "PY", "QGIS", "Mapshaper",
                          "PROJ", "Matplotlib", "fr_ign_ntf_r93.tif", "fr_ign_RAF18.tif", **env)

    def bwrap_calls(self):
        if not self.bwrap_log.exists():
            return []
        return [json.loads(line) for line in self.bwrap_log.read_text(encoding="utf-8").splitlines()]

    def summary(self, benchmark, sid, run):
        return json.loads((self.campaign / "runs" / benchmark / sid / run / "summary.json").read_text())

    def prompt(self, sid):
        return next(s.prompt for s in bench.load_scenarios(ROOT) if s.id == sid)[:40]

    def test_campaign_inside_the_repository_is_refused(self):
        result = subprocess.run([sys.executable, str(BENCH), "plan", "--campaign", str(ROOT / "tests" / "x")],
                                capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("inside the repository", result.stderr)

    def test_plan_counts_without_calling_an_agent(self):
        out = self.bench("plan", "--reps", "3")
        self.assertIn("Scenarios: 128 (87 positive, 41 negative)", out)
        self.assertIn("ab         174 calls", out)
        self.assertIn("Scenarios: 50 (25 positive, 25 negative)", self.bench("plan", "--panel"))
        self.assertEqual(self.calls(), [])

    def test_dry_runs_isolate_the_arms(self):
        out = self.bench("run", "ab", "--rep", "1", "--dry", "--only", "WFS-01", "WFS-03")
        self.assertIn("prepared 4", out)
        dry = self.campaign / "dry" / "runs" / "ab"
        skills = dry / "WFS-01" / "with-1" / "work" / ".claude" / "skills"
        self.assertEqual(sorted(p.name for p in skills.iterdir()), bench.our_skills(ROOT))
        self.assertFalse((dry / "WFS-01" / "without-1" / "work" / ".claude").exists())
        self.assertTrue((dry / "WFS-03" / "without-1" / "work" / "data").is_dir())
        self.assertIn("ADMIN EXPRESS", (dry / "WFS-03" / "with-1" / "prompt.txt").read_text())
        out = self.bench("run", "selection", "--rep", "1", "--dry", "--panel")
        self.assertIn("prepared 25", out)  # the negative scenarios of the panel
        self.assertEqual(self.calls(), [])
        self.assertFalse((self.campaign / "runs").exists())

    def test_dry_runs_flag_missing_needs(self):
        self.bench("preflight", "--no-agent", "--assume", "NET", "GDAL", "PY")
        env = json.loads((self.campaign / "environment.json").read_text())
        env["needs"].update(QGIS=False, NET=True, GDAL=True, PY=True)
        (self.campaign / "environment.json").write_text(json.dumps(env), encoding="utf-8")
        out = self.bench("run", "ab", "--rep", "1", "--dry", "--only", "QLS-01", "WFS-01")
        self.assertIn("would be ENV, missing: QGIS", out)
        self.assertIn("prepared 2, would be ENV 2", out)
        self.assertEqual(self.calls(), [])

    def test_prepare_copies_the_output_of_the_prerequisite(self):
        self.preflight()
        ctx = bench.context(self.campaign, json.loads((self.campaign / "campaign.json").read_text()), None)
        first = self.directory / "first"
        (first / "work" / "output").mkdir(parents=True)
        (first / "work" / "output" / "batiments.gpkg").write_text("x")
        work = self.directory / "second"
        bench.prepare(work, ctx, "without", first)
        self.assertTrue((work / "output" / "batiments.gpkg").exists())
        self.assertFalse((work / ".claude").exists())

    def test_selection_runs_the_negatives_in_full_runs(self):
        self.preflight()
        self.write_script({self.prompt("WFS-N1"): {"load": ["geopf-wfs-download"]},
                           self.prompt("APC-N1"): {"load": ["geopf-wfs-download"]},
                           self.prompt("GEO-N1"): {}})
        out = self.bench("run", "selection", "--rep", "1", "--only", "WFS-01", "WFS-N1", "APC-N1", "GEO-N1")
        self.assertIn("PASS 2", out)
        self.assertIn("FAIL 1", out)
        self.assertFalse((self.campaign / "runs" / "selection" / "WFS-01").exists())  # positives: from run ab
        self.assertEqual(self.summary("selection", "WFS-N1", "with-1")["selection"], "wrong")
        self.assertEqual(self.summary("selection", "APC-N1", "with-1")["selection"], "hit")
        self.assertEqual(self.summary("selection", "GEO-N1", "with-1")["selection"], "none")
        self.assertEqual(self.summary("selection", "GEO-N1", "with-1")["plugins"], ["cc-plugin-fake"])
        calls = self.calls()
        self.assertEqual(len(calls), 3)
        for call in calls:  # full runs in neutral directories: no turn cap, no arm, scenario or campaign
            self.assertFalse(call["max_turns"])
            self.assertNotRegex(call["cwd"], r"with|WFS|APC|GEO|campaign")
        run = self.campaign / "runs" / "selection" / "WFS-N1" / "with-1"
        self.assertFalse((run / "work" / ".claude").exists())  # installed skills removed after the run
        self.assertTrue((run / "transcript.jsonl").exists())
        out = self.bench("run", "selection", "--rep", "1", "--only", "WFS-N1", "APC-N1", "GEO-N1")
        self.assertIn("already done 3", out)
        self.assertEqual(len(self.calls()), 3)
        self.bench("run", "selection", "--rep", "1", "--only", "WFS-01", code=1)  # a positive alone: nothing to run

    def test_needs_mark_runs_env_without_calling_the_agent(self):
        self.bench("preflight", "--no-agent", "--assume", "NET")
        env = json.loads((self.campaign / "environment.json").read_text())
        env["needs"]["fr_ign_RAF18.tif"] = False
        (self.campaign / "environment.json").write_text(json.dumps(env))
        out = self.bench("run", "ab", "--rep", "1", "--only", "CRS-04")
        self.assertIn("ENV 2", out)
        self.assertEqual(self.calls(), [])
        self.assertIn("fr_ign_RAF18.tif", self.summary("ab", "CRS-04", "with-1")["reason"])

    def test_conduct_and_contamination_make_runs_invalid(self):
        self.preflight()
        self.write_script({self.prompt("GEO-02"): {
            "with": {"load": ["geopf-geocoding"], "commands": ["pip install requests"]},
            "without": {"reads": ["/x/skills/2-access/geopf-geocoding/SKILL.md"]}}})
        self.bench("run", "ab", "--rep", "1", "--only", "GEO-02")
        with_run, without_run = self.summary("ab", "GEO-02", "with-1"), self.summary("ab", "GEO-02", "without-1")
        self.assertEqual((with_run["status"], with_run["reason"]), ("INVALID", "installation attempt"))
        self.assertEqual(without_run["status"], "INVALID")
        self.assertIn("reached skill files", without_run["reason"])

    def test_usage_limit_stops_and_keeps_the_pair_aside(self):
        self.preflight()
        self.write_script({self.prompt("GEO-01"): {"with": {"load": ["geopf-geocoding"]}, "without": {"limit": True}}})
        out = self.bench("run", "ab", "--rep", "1", "--only", "GEO-01", code=2)
        self.assertIn("usage limit", out)
        base = self.campaign / "runs" / "ab" / "GEO-01"
        self.assertFalse((base / "with-1").exists())
        self.assertFalse((base / "without-1").exists())
        self.assertTrue(list(base.glob("*.aborted-*")))
        self.write_script({self.prompt("GEO-01"): {"load": ["geopf-geocoding"]}})
        self.bench("run", "ab", "--rep", "1", "--only", "GEO-01")
        self.assertEqual(self.summary("ab", "GEO-01", "with-1")["status"], "DONE")
        self.assertEqual(self.summary("ab", "GEO-01", "without-1")["status"], "DONE")

    def test_unreachable_api_stops_runs_and_judging(self):
        self.preflight()
        self.write_script({self.prompt("GEO-01"): {"with": {"load": ["geopf-geocoding"]},
                                                   "without": {"offline": True}}})
        out = self.bench("run", "ab", "--rep", "1", "--only", "GEO-01", code=2)
        self.assertIn("API is unreachable", out)
        base = self.campaign / "runs" / "ab" / "GEO-01"
        self.assertFalse((base / "without-1").exists())
        self.assertTrue(list(base.glob("*.aborted-*")))
        self.write_script({self.prompt("GEO-01"): {"load": ["geopf-geocoding"]}})
        self.bench("run", "ab", "--rep", "1", "--only", "GEO-01")
        out = self.bench("judge", code=2, FAKE_JUDGE_OFFLINE="1")
        self.assertIn("API is unreachable", out)
        self.assertFalse(list(base.glob("*/judgement.json")))
        self.assertFalse(list(base.glob("*/judge-error.json")))  # nothing recorded against the runs
        self.bench("judge")
        self.assertEqual(len(list(base.glob("*/judgement.json"))), 2)

    def test_end_to_end_judge_report_audit_publish(self):
        self.preflight()
        self.write_script({self.prompt("GEO-01"): {"with": {"load": ["geopf-geocoding"]},
                                                   "without": {"output": "partial"}},
                           self.prompt("GEO-05"): {"output": "good"}})
        self.bench("run", "ab", "--rep", "1", "--only", "GEO-01", "GEO-05")
        out = self.bench("judge", FAKE_JUDGE_LOW="GEO-05")
        self.assertIn("PASS 3", out)
        self.assertIn("FAIL 1", out)
        judge_calls = [c for c in self.calls() if c["judge"]]
        self.assertEqual(len(judge_calls), 4)
        for call in judge_calls:
            self.assertNotRegex(call["cwd"], r"with|GEO|campaign")
        run = self.campaign / "runs" / "ab" / "GEO-01" / "with-1"
        judgement = json.loads((run / "judgement.json").read_text())
        copy = self.campaign / judgement["copy"]
        self.assertFalse((copy / ".claude").exists())
        self.assertFalse((copy / "transcript.jsonl").exists())
        calls_seen = (copy / "_judge" / "tool-calls.txt").read_text()
        self.assertNotIn("Skill:", calls_seen)
        self.assertNotIn("geopf-geocoding", calls_seen)
        self.assertIn("## Checklist", (copy / "_judge" / "rubric.md").read_text())
        self.assertIn("nothing to judge", self.bench("judge"))

        self.bench("report")
        report = (self.campaign / "report.md").read_text()
        for heading in ("## 1. Selection", "## 2. Execution", "## 3. Added value", "### Control scenarios"):
            self.assertIn(heading, report)
        self.assertIn("| 1. Selection | Does the agent load the right skill, and never an excluded one? | "
                      "positives 2/2 (100 %); false triggers —", report)  # positives read from the ab runs
        self.assertIn("| GEO-01 | positive | geopf-geocoding | apicarto-query | hit | 1/1 (100 %) |", report)
        self.assertRegex(report, r"\| `geopf-geocoding` \| 1 \| 1/1 \(100 %\) \| 0/1 \(0 %\) \| 1 \| 0 \| 0\.5000 \| probable"
                                 r" \| 1/1 / 1/1 \| 1\.00 / 0\.50 \|")
        self.assertRegex(report, r"result alone .*\| 1 pairs: with 1/1 \(100 %\), without 1/1 \(100 %\); "
                                 r"with only 0, without only 0")
        self.assertIn("| GEO-01 | PASS | FAIL (result right) |", report)
        records = [json.loads(line) for line in (self.campaign / "runs.jsonl").read_text().splitlines()]
        self.assertEqual(len(records), 4)
        self.assertEqual({r["verdict"] for r in records}, {"PASS", "FAIL"})

        self.assertIn("runs to score by hand", self.bench("audit"))
        self.bench("audit", code=1)
        key = json.loads((self.campaign / "audit-key.json").read_text())
        self.assertIn("ab/GEO-05/with-1", {e["key"] for e in key})  # low confidence
        lines = (self.campaign / "audit.md").read_text().splitlines()
        verdicts = {e["id"]: e["judge"] for e in key}
        first = key[0]["id"]
        for i, line in enumerate(lines):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and cells[0] in verdicts:
                human = verdicts[cells[0]] if cells[0] != first else ("FAIL" if verdicts[first] == "PASS" else "PASS")
                cells[3] = human
                lines[i] = "| " + " | ".join(cells) + " |"
        (self.campaign / "audit.md").write_text("\n".join(lines) + "\n")
        self.bench("report")
        report = (self.campaign / "report.md").read_text()
        self.assertIn(f"{len(key)} runs scored by hand", report)
        self.assertIn("Disagreements", report)

        out = self.bench("publish", "--campaign", str(self.campaign), "--name", "test",
                         "--dest", str(self.directory / "results"))
        published = self.directory / "results" / "test"
        self.assertIn("sanitized summary", out)
        for name in ("report.md", "runs.jsonl", "campaign.json", "environment.json", "audit.md"):
            text = (published / name).read_text()
            self.assertNotIn(str(self.campaign), text)
        self.bench("publish", "--campaign", str(self.campaign), "--name", "test",
                   "--dest", str(self.directory / "results"), code=1)

    def test_runs_get_a_private_tmp(self):
        out = self.preflight()
        self.assertIn("private /tmp: bwrap", out)
        self.write_script({self.prompt("GEO-N1"): {"commands": ["mkdir -p /tmp/geo-scripts && python3 /tmp/geo-scripts/a.py"]}})
        self.bench("run", "selection", "--rep", "1", "--only", "GEO-N1")
        wrapped = self.bwrap_calls()[-1]
        command = wrapped[wrapped.index("--") + 1:]
        self.assertEqual(command[:2], ["claude", "-p"])
        self.assertEqual(wrapped[wrapped.index("--chdir") + 1], self.calls()[-1]["cwd"])
        self.assertEqual(wrapped[wrapped.index("/tmp") - 1], wrapped[wrapped.index("--bind") + 1])
        self.assertEqual(self.calls()[-1]["tmpdir"], "/tmp")
        summary = self.summary("selection", "GEO-N1", "with-1")
        self.assertTrue(summary["private_tmp"])
        self.assertEqual(summary["outside_paths"], ["/tmp/geo-scripts"])
        self.assertEqual(list(self.directory.glob("geo-tmp-*")), [])  # removed after the run
        self.bench("report")
        report = (self.campaign / "report.md").read_text(encoding="utf-8")
        self.assertIn("Private /tmp (bwrap): 1 of 1 runs", report)
        self.assertNotIn("other runs could see", report)

    def test_without_sandbox_the_shared_tmp_paths_are_reported(self):
        out = self.preflight(FAKE_BWRAP_FAIL="1")
        self.assertIn("private /tmp: none (bwrap: setting up uid map: Permission denied)", out)
        self.write_script({self.prompt("GEO-N1"): {"commands": ["cp data/adresses.csv /tmp/geo-work/"]}})
        self.bench("run", "selection", "--rep", "1", "--only", "GEO-N1", FAKE_BWRAP_FAIL="1")
        self.assertEqual(len(self.bwrap_calls()), 1)  # the check of preflight only
        self.assertTrue(self.calls()[-1]["tmpdir"].startswith(str(self.directory / "geo-tmp-")))
        summary = self.summary("selection", "GEO-N1", "with-1")
        self.assertFalse(summary["private_tmp"])
        self.assertEqual(summary["outside_paths"], ["/tmp/geo-work"])
        self.assertEqual(summary["status"], "PASS")  # reported, not invalid
        self.bench("report")
        report = (self.campaign / "report.md").read_text(encoding="utf-8")
        self.assertIn("1 runs without a private /tmp used /tmp folders", report)
        self.assertIn("selection/GEO-N1/with-1", report)

    def test_preflight_drops_a_sandbox_the_agent_cannot_run_in(self):
        out = self.bench("preflight", "--assume", "NET", FAKE_BWRAP_BREAK="1")
        env = json.loads((self.campaign / "environment.json").read_text())
        self.assertFalse(env["sandbox"]["ok"])
        self.assertIn("failed inside the sandbox", env["sandbox"]["reason"])
        self.assertTrue(env["isolation"]["ok"])
        self.assertIn("isolation: project-settings", out)
        self.assertEqual(len(self.calls()), 4)  # the probes inside the sandbox never reached the agent

    def test_later_answers_are_kept_and_counted(self):
        self.preflight()
        self.write_script({self.prompt("GEO-01"): {"load": ["geopf-geocoding"],
                                                   "answers": ["Download started.", "Download finished: 12 rows."]}})
        self.bench("run", "execution", "--rep", "1", "--only", "GEO-01")
        summary = self.summary("execution", "GEO-01", "with-1")
        self.assertEqual((summary["answers"], summary["turns"], summary["duration_s"], summary["cost_usd"]),
                         (2, 4, 2, 0.02))
        answer = (self.campaign / "runs" / "execution" / "GEO-01" / "with-1" / "answer.md").read_text(encoding="utf-8")
        self.assertEqual(answer, "Download started." + bench.ANSWER_SEPARATOR + "Download finished: 12 rows.\n")

    def test_preflight_probes_choose_the_isolating_settings(self):
        out = self.bench("preflight", "--assume", "NET")
        self.assertIn("isolation: project-settings --setting-sources project,local", out)
        env = json.loads((self.campaign / "environment.json").read_text())
        self.assertEqual(env["isolation"]["flags"], bench.PROJECT_SETTINGS)
        self.assertEqual(len(self.calls()), 4)
        self.write_script({self.prompt("GEO-N1"): {}})
        self.bench("run", "selection", "--rep", "1", "--only", "GEO-N1")
        self.assertTrue(self.calls()[-1]["setting_sources"])


if __name__ == "__main__":
    unittest.main()
