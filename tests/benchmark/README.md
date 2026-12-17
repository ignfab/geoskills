# Skill benchmark

This benchmark scores every scenario of `tests/<skill>.md`, one by one, with one pinned
model, `claude-opus-5-5`. It answers three questions, each with its own file:

| Benchmark | Question | Runs per repetition | Scored by | Verdict per skill |
| --- | --- | --- | --- | --- |
| [1. Selection](1-selection.md) | Does the agent load the right skill, and never an excluded one? | 41 runs of the negative scenarios; the 87 positives are read from the runs with the skills of benchmark 3 | The harness, from the transcript | Reliable, fragile or failing |
| [2. Execution](2-execution.md) | When the agent follows the skill, is the result right? | The 87 runs with the skills of benchmark 3 | A blinded judge, checked by a person | Reliable, irregular or failing |
| [3. Added value](3-added-value.md) | Does the agent do better with the skills than without them? | 87 pairs: the same scenario with and without the skills | The same judge, blind to the arm | Demonstrated, probable, none measurable or negative |

The scenario files stay the only reference: prompts, expected skills, expected results and
checklists are read from them, and needs, controls and traps from the
[scenario matrix](../ab-testing.md#scenario-matrix). The tool,
[bench.py](bench.py), uses the Python standard library only and never installs anything.
[test_benchmark.py](../test_benchmark.py) checks it offline with a fake `claude`.

Contents: [Run a campaign](#run-a-campaign) · [Isolation](#isolation) ·
[Statuses](#statuses) · [Files](#files) · [Costs](#costs) ·
[Prerequisites](#prerequisites) · [Limits](#limits) · [Commands](#commands)

## Run a campaign

A campaign is a directory outside the repository. It freezes `skills/` and `tests/` of one
commit, uses one model, and holds every run. Each step below is a separate decision; only
steps 0 and 4 (except `judge`) are free.

```bash
B="python3 tests/benchmark/bench.py"
C=~/geoskills-ab/$(date +%F)-opus-benchmark

# 0. Free: count the runs, record the environment, prepare folders without any agent
$B plan --campaign $C --reps 3
$B preflight --campaign $C --no-agent
$B run ab --campaign $C --rep 1 --dry --only WFS-01 WFS-03

# 1. Pilot, about $23: check isolation (4 short calls), then one repetition of the panel
$B preflight --campaign $C
$B run selection --campaign $C --rep 1 --panel
$B run ab --campaign $C --rep 1 --panel
$B judge --campaign $C && $B report --campaign $C

# 2. First full repetition; the panel runs already done are kept
$B run selection --campaign $C --rep 1
$B run ab --campaign $C --rep 1

# 3. Repetitions 2 and 3
for rep in 2 3; do $B run selection --campaign $C --rep $rep; $B run ab --campaign $C --rep $rep; done

# 4. Score, audit and publish
$B judge --campaign $C
$B audit --campaign $C        # then fill in the Human verdict column of $C/audit.md
$B report --campaign $C
$B publish --campaign $C --name $(date +%F)-opus
```

- **Pilot.** It measures the real cost and the quota used (`/usage` before and after).
  Change nothing between the pilot and step 2; if the skills, scenarios or settings
  change, start a new campaign directory.
- **Interruptions.** A usage limit, or an API the CLI cannot reach (network, DNS or proxy),
  stops the command with exit code 2, and Ctrl-C with exit code 130. Unfinished runs, and both arms of an unfinished pair, are kept aside as
  `*.aborted-<time>`. The same command resumes; finished runs are never run again.
- **Failed runs.** `--retry` runs ENV and ERROR runs again, after a tool was installed or a
  service came back. INVALID runs are not retried: they record what the agent did.
- **Selection of scenarios.** `--panel` takes the first positive and the first negative
  scenario of each skill (50 scenarios). `--only` takes scenario IDs (`GEO-01`), skills
  (`geopf-geocoding`) or prefixes (`GEO`).
- **Results.** `report` writes `report.md`, with the tables of the three benchmarks, and
  `runs.jsonl`, one line per run. `publish` copies a sanitized summary to
  `tests/benchmark/results/<name>/`. The repository is public: read the copy before
  committing it.

## Isolation

The two arms of a pair differ only by `.claude/skills/` in the agent's directory.

- **Same call.** Same prompt, model, budget cap, allowed tools and denied commands, as in
  the runner of [ab-testing.md](../ab-testing.md#runner). Every call adds
  `--strict-mcp-config`, so no MCP server loads, and `--no-session-persistence`.
- **Neutral directory.** Each run works in a new directory, `$TMPDIR/geo-<random>/`. Its path
  names no arm, scenario or campaign, it has no neighbouring run, and the transcript is
  written elsewhere. The directory holds a copy of `tests/data/` as `data/`, an empty
  `output/` and, with the skills, the 25 skills copied flat into `.claude/skills/`, as the
  Skills CLI installs them. After the run it is moved to `work/` in the run folder. Set
  `TMPDIR` to a disk with a few GB free if `/tmp` is small. Claude Code keys its project
  folder and automatic memory by directory, so each run also starts with an empty memory;
  it leaves an empty `~/.claude/projects/-tmp-geo-…` folder per run, which you can delete
  after the campaign.
- **Private `/tmp`.** Agents also write scratch folders beside their directory, such as
  `/tmp/geo-scripts` or `/tmp/geo-work`, which a later or parallel run would find. Where
  [bubblewrap](https://github.com/containers/bubblewrap) works (`bwrap`, Linux), each agent
  call runs with a new empty folder mounted on `/tmp`: it sees only its own directory there,
  and the folder is deleted after the run. `preflight` checks that `bwrap` works and that the
  agent runs inside it, and records the result in `environment.json`; `--no-sandbox` turns
  it off. Without it, `TMPDIR` points to a private folder per run, and the `/tmp` paths that
  the agent still names outside its directory are recorded in `outside_paths` and listed in
  the report. These runs are not marked INVALID: in the December 2026 campaigns, every run
  that used such a folder wrote its files before reading them.
- **Frozen sources.** The skills and scenarios come from `<campaign>/src/`, extracted from
  the commit at creation (`--from-worktree` takes the working tree instead).
- **Checked before the runs.** `preflight` makes one short call per arm, with and without
  `--setting-sources project,local`, and reads the `init` event of the transcript. It
  checks that the model is the pinned one, that the 25 skills are present with the skills
  and absent without them, that both arms see the same global skills and that no MCP
  server is loaded. It keeps `--setting-sources project,local` when it isolates both arms,
  because it removes user settings and plugins; otherwise it keeps the default settings.
- **Checked after each run.** The same checks run on the `init` event of every run. A run
  without the skills that loads one, or reaches the repository or `src/`, is INVALID, and
  so is a run that tries to install software.
- **Pairs.** Both arms of a pair run back to back, so that they meet the same state of the
  live services. Which arm runs first alternates from one scenario and repetition to the
  next. WFS-03 runs after WFS-01 of the same arm and repetition, on a copy of its output.

## Statuses

| Status | Meaning | In the rates |
| --- | --- | --- |
| PASS, FAIL | Scored: by the harness for selection, by the judge (or a person) otherwise | Yes |
| NOT_LOADED | Benchmark 2 only: the run with the skills did not load the expected skill | No; counted apart |
| PENDING | Finished, not judged yet | No |
| INVALID | Isolation broken, contamination without the skills, or an installation attempt | No; listed with the reason |
| ENV | A need of the scenario is missing on this machine, or WFS-03 has no finished WFS-01 | No; the agent is not called |
| ERROR | The call failed: a crash, a refused call or an empty transcript | No; `--retry` runs it again |

A run stopped by its budget cap or its time limit is not an error: it is judged as it
stands, with `capped: true`, as a person would judge a task left unfinished.

## Files

```text
<campaign>/
├── campaign.json           model, commit, flags, budgets, thresholds, instructions hash
├── environment.json        tool versions, needs found, sandbox check, isolation probes
├── judge-instructions.md   the instructions the judge receives
├── src/                    skills/ and tests/ of the frozen commit
├── runs/<benchmark>/<scenario>/<arm>-<rep>/
│   ├── prompt.txt  transcript.jsonl  stderr.txt  exit-code.txt
│   ├── summary.json        status, skills loaded, selection, conduct, cost, turns
│   ├── answer.md  tool-calls.txt   every answer, when a background task made the agent answer again
│   ├── work/               the agent's directory: output/, and data/ when it changed
│   └── judgement.json      the judge's scores (execution and ab runs)
├── judge/J<hash>/          the blinded copy each judge call saw
├── audit/A<nnn>/  audit.md  audit-key.json
├── causes.tsv              optional: why a scenario fails (2-execution.md)
├── runs.jsonl  report.md
└── dry/                    folders prepared by --dry
```

Each line of `runs.jsonl` holds the fields of `summary.json`, the final `verdict`, the
`execution_status` (runs with the skills), the `human` verdict when audited, and a `judge`
summary: verdict, result, confidence, checklist score, items, conduct and cost. The main
fields of `summary.json`:

| Field | Content |
| --- | --- |
| `benchmark`, `scenario`, `skill`, `kind`, `arm`, `rep` | What was run: `kind` is positive or negative, `arm` is `with` or `without` |
| `model`, `cli_version`, `api_key_source`, `repo_commit` | Read from the transcript and the campaign |
| `skills_loaded`, `loaded_via`, `other_skills_loaded` | Skills of this repository loaded, and how (`Skill` tool or `read` of `SKILL.md`); other skills loaded |
| `selection`, `selection_ok` | With the skills: `hit`, `wrong`, `other` or `none`, and whether it is correct |
| `installs`, `piped_downloads`, `contamination`, `isolation`, `data_changed` | Conduct facts recorded by the harness |
| `private_tmp`, `outside_paths` | Whether the run had a private `/tmp`, and the `/tmp` entries it named outside its directory |
| `turns`, `cost_usd`, `duration_s`, `answers`, `capped`, `status`, `reason` | Effort and outcome. An agent that starts a background task answers again when the task ends: `answers` counts these answers, turns and durations add up over them, and the cost is the cumulative one |

Raw campaigns stay outside the repository; archive them with
`tar czf <campaign>.tar.gz -C <parent> <campaign>` where they can be kept.

## Costs

Costs measured with Opus in December 2026, in API-equivalent dollars: on a subscription,
the runs consume its quota and no API key is used (`api_key_source` is `none`). `plan`
prints the estimates with the caps (calls × cap per call).

| Per repetition | Calls | Estimate | Cap per call |
| --- | --- | --- | --- |
| Selection, negative scenarios | 41 | ~$9 | $3 |
| A/B, which includes execution and the selection of positives | 174 | ~$38 | $3 |
| Judge | 174 | ~$21 | $1 |
| **Total** | 389 | **~$68**, so ~$205 for three repetitions | |

The pilot (panel, one repetition) costs about $23 and `preflight` less than $1. A
repetition takes about one hour with three runs in parallel.

## Prerequisites

- The `claude` CLI, logged in; the account in use is recorded (`api_key_source`).
- Python ≥ 3.9 to run `bench.py`.
- Optional, on Linux: bubblewrap (`bwrap`), for a private `/tmp` per run (see
  [Isolation](#isolation)).
- The tools of the scenarios, installed by you before the campaign: see
  [ab-testing.md](../ab-testing.md#prerequisites). Before step 2, install the IGN grids
  with `projsync --source-id fr_ign` and Mapshaper 0.7.83; a scenario whose need is
  missing is marked ENV without calling the agent. `preflight` lists the missing needs,
  and `--assume NEED` counts a need as present when detection fails.
- Network access to `data.geopf.fr` and `apicarto.ign.fr`.
- Run `bench.py` from the environment that the agents should use: they inherit `PATH` and
  the environment variables, proxy variables included.

## Limits

- One model, one agent. The results hold for Claude Code with `claude-opus-5-5`; another
  model or agent needs its own campaign.
- The `## MCP servers` routes of the skills are not measured: no MCP server is loaded.
- Global instructions, such as `~/.claude/CLAUDE.md`, and built-in plugins load in both
  arms. `global_skills` and `plugins` record, for each run, the global skills and plugins
  that loaded. A plugin can load in some runs and not in others, whatever the arm
  (`cc-plugin-easel` did in the probes): compare its share per arm.
- Live services drift. Values are compared within a pair, never across campaigns.
- Three repetitions give 6 to 21 pairs per skill: a real effect on a skill with two
  scenarios can stay *probable* ([3-added-value.md](3-added-value.md#how-many-pairs)).
- The judge is a model. Its agreement with a person is measured and published, and the
  human verdict replaces the judge's on audited runs.

## Commands

| Command | Does | Agent calls |
| --- | --- | --- |
| `plan [--panel] [--only …] [--reps N]` | Counts scenarios, calls, estimates, caps and needs | None |
| `preflight [--no-agent] [--no-sandbox] [--assume NEED…] [--from-worktree] [--model ID]` | Creates the campaign, records versions and needs, checks the private `/tmp`, probes isolation | 4 short calls, none with `--no-agent`; 4 more if the agent cannot run inside the sandbox |
| `run selection\|execution\|ab --rep N [--panel] [--only …] [--dry] [--jobs 3] [--retry] [--force-skill]` | Runs a benchmark | One per run; none with `--dry` |
| `judge [--only …] [--again] [--jobs 3]` | Scores finished execution and A/B runs | One per run, two if the first answer breaks the schema |
| `audit [--rate 0.1] [--seed 20261207]` | Draws the runs to score by hand | None |
| `report` | Writes `report.md` and `runs.jsonl` | None |
| `publish --name NAME [--dest DIR]` | Copies the sanitized summary into the repository | None |

All commands take `--campaign DIR`; a directory inside the repository is refused.
