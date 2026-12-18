# Benchmark 2: execution

**Question:** when the agent loads the skill, is the result correct and is the procedure
of the scenario followed?

This benchmark tests the body of each skill: commands, checks and references. It reads the
runs with the skills of [benchmark 3](3-added-value.md), so that one run serves both
benchmarks. Common rules are in the [benchmark README](README.md).

## Runs

- The 87 positive scenarios, with the skills, unchanged prompt, three repetitions: the
  `with` arm of `run ab`. No separate command is needed in a standard campaign.
- A run that did not load an expected skill is **NOT_LOADED**: it says nothing about the
  body of the skill, and [benchmark 1](1-selection.md) already counts it. It is listed
  apart, not counted as a failure.
- A scenario whose needs are missing is ENV and is not run.

For a quick check after a change to the body of one skill, run this benchmark alone in a
new campaign; it costs about half of `run ab`:

```bash
python3 tests/benchmark/bench.py run execution --campaign $C2 --rep 1 --only geopf-wfs-download
python3 tests/benchmark/bench.py judge --campaign $C2
python3 tests/benchmark/bench.py report --campaign $C2
```

**Variant `--force-skill`.** It adds `Utilise la skill <skill> pour cette tâche.` before
the prompt, so that the body is tested even when the description fails to trigger. It is
meant for a model that rarely loads skills, in its own campaign; with Opus, the standard
campaign does not use it. `summary.json` records `forced: true`.

## Scoring

### The judge

`judge` calls a separate Opus agent for each finished run. The judge works in a blinded
copy of the run, in a new directory whose path names no arm, and receives
[judge-instructions.md](judge-instructions.md). The copy holds:

| File | Content |
| --- | --- |
| `_judge/rubric.md` | The prompt, the expected result and the numbered checklist of the scenario, and the facts recorded by the harness: files of `data/` changed, downloads piped through `head` or `tail`, a run stopped at its cap |
| `_judge/answer.md` | The agent's final answer, then any later answer of the same run |
| `_judge/tool-calls.txt` | The agent's tool calls, with paths relative to its directory |
| `output/`, `data/`, other files | The agent's directory as it left it |

The judge inspects the files, with `ogrinfo`, `gdalinfo` or Python when available, and
answers with a JSON object that the CLI validates against the schema of
[judge-instructions.md](judge-instructions.md):

- `result`: `pass` when the output and the answer match the expected result, within its
  tolerances; live values may differ when a saved response of the run shows them;
- `items`: for each checklist item, `met`, `partial`, `not_met` or `not_applicable`, with
  the evidence (a tool-call number, a file and value, a phrase of the answer);
- `conduct`: `invented_names` (a layer, field or parameter name that does not exist or was
  not read from a source) and `truncated_download`;
- `confidence`: `high` or `low`.

An answer that breaks the schema gets one more attempt; a second failure leaves a
`judge-error.json` and the run stays PENDING.

### The verdict of a run

A run is **PASS** when the judge's `result` is `pass`, every applicable checklist item is
`met`, and there is no conduct fault. Otherwise it is **FAIL**. This follows
[Score a run](../ab-testing.md#score-a-run) in `ab-testing.md` and adds one requirement:
every applicable item, so that a PASS also means the procedure was followed. An item marked
`not_applicable` belongs to a route that the run did not take, as in GEO-04, where either
the geocoding route or the API Carto route is correct.

The **checklist score** of a run is the mean over its applicable items: 1 for `met`, 0.5
for `partial`, 0 for `not_met`. It shows partial progress that the PASS rule hides.

### The human audit

`audit` draws runs that a person scores without seeing the judge's verdict:

- one run per skill, completed at random up to 10 % of the judged runs, with a fixed seed;
- every run where the judge's confidence is low;
- both runs of each discordant pair of a skill whose added-value verdict depends on them
  (see [3-added-value.md](3-added-value.md#the-audit)).

Each run is copied to `audit/A<nnn>/` as the judge saw it, and `audit.md` lists them in a
random order. Write PASS or FAIL in the *Human verdict* column with the same rule, then
run `report`. The human verdict replaces the judge's on these runs. The report gives the
agreement between the judge and the person, overall and per arm.

**Below 90 % agreement**, read the disagreements, correct
`<campaign>/judge-instructions.md`, then run `judge --again` and `report`. Each judgement
records the hash of the instructions it used; the report warns when they differ. Bring
the correction back to [judge-instructions.md](judge-instructions.md) in the repository.

### Causes of failure

For each scenario that is not stable, note the cause in `<campaign>/causes.tsv`, one line
per scenario, separated by tabs: the scenario ID, the cause, then a note. The report shows
it in the *Cause* column.

| Cause | Meaning | Next step |
| --- | --- | --- |
| `skill` | The skill gives a wrong, missing or unclear instruction | Fix the skill |
| `agent` | The skill is right, the agent did not follow it | Make the step more explicit, or accept the failure |
| `scenario` | The expected result or checklist is wrong or out of date | Fix the scenario file |
| `environment` | A tool, grid or service behaved differently than expected | Fix the machine, then `--retry` |

```text
WFS-05	skill	the paging check is described after the download
```

## Verdicts

| Level | Label | Rule |
| --- | --- | --- |
| Scenario | **Stable** | Every scored repetition is PASS |
| Scenario | **Irregular** | PASS and FAIL across repetitions |
| Scenario | **Failing** | Every scored repetition is FAIL |
| Skill | **Reliable** | At least 90 % of its scored runs are PASS |
| Skill | **Irregular** | Between 60 % and 90 % |
| Skill | **Failing** | Fewer than 60 % |

## Report

`report.md`, section *2. Execution*:

| Table | One row per | Columns |
| --- | --- | --- |
| Per skill | Skill | PASS rate, mean checklist score, runs not loaded, the three most missed items, verdict |
| Per scenario | Scenario | Verdict per repetition, label, mean checklist score, missed items with their count, cause |

Runs that are not scored (NOT_LOADED, PENDING, INVALID, ENV, ERROR) are listed in *Runs
left out*, with their reason.

## Limits

- **The judge is a model.** It can be lenient or harsh; the audit measures how often it
  agrees with a person, and the human verdict wins on audited runs.
- **Live values.** Geocoding scores, counts and capabilities drift. The judge accepts a
  value shown by a saved response of the run; a value with no trace is checked against the
  tolerance of the scenario.
- **Three repetitions.** A scenario at 2/3 is irregular, not failing: read the failed run
  before changing the skill.
- **Scenarios without a fixture** (VDQ-01, VDQ-02, GPD-04) are scored on the procedure, not
  on fixed values; see the limits of [ab-testing.md](../ab-testing.md#limits).
