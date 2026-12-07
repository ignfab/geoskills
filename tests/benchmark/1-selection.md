# Benchmark 1: selection

**Question:** for each scenario, does the agent load the skill that the scenario expects,
and never a skill that it excludes?

A skill that is not loaded cannot help, and a skill loaded by mistake can mislead. This
benchmark isolates the `description` of each skill, the only text that the agent reads
before choosing. It is scored without a judge. Common rules are in the
[benchmark README](README.md).

## Runs

- Every scenario of `tests/<skill>.md`: 87 positive and 41 negative (`-N`), with the 25
  skills installed, three repetitions.
- The prompt is the French prompt of the scenario, unchanged.
- Each run stops after 5 turns (`--max-turns 5`) and costs about $0.12: selection happens
  in the first turns, and the task itself is scored in [benchmark 2](2-execution.md).
- WFS-03 runs without the output of WFS-01: its prompt is enough to choose a skill.
- Scenario needs are ignored: no tool is required to choose a skill.

```bash
python3 tests/benchmark/bench.py run selection --campaign $C --rep 1
```

## Scoring

The harness reads the transcript and lists the skills of this repository that the agent
loaded, in order:

- a call to the `Skill` tool;
- a read of a `SKILL.md` under `.claude/skills/`, with the `Read` tool or a shell command,
  including `cd .claude/skills/<skill>` followed by a read of `SKILL.md`.

A listing of `.claude/skills/`, a search for `SKILL.md` files or a read of a reference file
does not count as a load. The `**Expected skill:**` paragraph of the scenario gives the
accepted skills, companions that may be loaded too, and excluded skills (after `not`).

| Outcome | Positive scenario | Negative scenario |
| --- | --- | --- |
| `hit`: an accepted skill was loaded | PASS | PASS, unless an excluded skill was also loaded |
| `wrong`: an excluded skill was loaded | FAIL | FAIL |
| `other`: only other skills of this repository were loaded | FAIL | PASS |
| `none`: no skill of this repository was loaded | FAIL, or PASS when the scenario accepts no skill (`optional:`, `or local`) | PASS |

A negative scenario fails only by loading an excluded skill: it tests a boundary, not a
second positive.

## Verdicts

| Verdict per skill | Rule |
| --- | --- |
| **Reliable** | At least 90 % of its positive runs are PASS, and no negative run loads it by mistake |
| **Fragile** | Between the two |
| **Failing** | Fewer than 60 % of its positive runs are PASS, or more than 10 % of its negative runs load an excluded skill |

A *false trigger* is a negative run, among the scenarios of the skill's own test file, that
loads an excluded skill: in `tests/geopf-wfs-download.md`, WFS-N1 checks that
`geopf-wfs-download` is not loaded for a request that another skill covers.

## Report

`report.md`, section *1. Selection*:

| Table | One row per | Columns |
| --- | --- | --- |
| Per skill | Skill | Positives loaded, false triggers, verdict |
| Per scenario | Scenario | Kind, accepted and excluded skills, outcome per repetition, correct runs |
| Short runs against full runs | Scenario whose selection differs between the short runs and the full runs of benchmarks 2 and 3 | Outcomes in both |

## Reading the results

| Result | Likely cause | Next step |
| --- | --- | --- |
| `none` on positives | The description does not match the words of the request | Put the words users write in the description, with its `Use when …` clause |
| `other` on positives | A neighbouring skill claims the request | Sharpen both descriptions and name the boundary in each |
| `wrong` on negatives | The description is broader than the skill | Add the excluded case and the skill to use instead, with its exact name |
| Same scenario PASS and FAIL across repetitions | The choice is borderline | Read the transcripts; one repetition is not a verdict |

Change the description, then rerun the selection benchmark of that skill in a new
campaign: `run selection --only <skill>` costs about $1 per repetition.

## Limits

- **Turn limit.** A skill loaded after the fifth turn counts as `none`. The table *Short
  runs against full runs* shows how often this happens; if it lists many scenarios, raise
  `SELECTION_TURNS` in `bench.py` and start a new campaign.
- **What counts as a load.** A skill read in a way the patterns above miss is not seen,
  for example through a script that prints it. Its transcript still shows the call.
- **One model.** A smaller model may choose differently; the
  [model sweep](../ab-testing.md#model-sensitivity) of `ab-testing.md` covers that question.
- **Global skills.** User-level skills and plugins are visible as in a real session;
  `other_skills_loaded` lists those that the agent loaded.
