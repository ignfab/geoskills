# Benchmark 1: selection

**Question:** for each scenario, does the agent load the skill that the scenario expects,
and never a skill that it excludes?

A skill that is not loaded cannot help, and a skill loaded by mistake can mislead. This
benchmark isolates the `description` of each skill, the only text that the agent reads
before choosing. It is scored without a judge. Common rules are in the
[benchmark README](README.md).

## Runs

Every scenario of `tests/<skill>.md`, with the 25 skills installed, three repetitions, in
full runs: the same call as in benchmark 3, with no turn cap.

- **The 87 positive scenarios** are read from the runs with the skills of
  [benchmark 3](3-added-value.md), which run anyway: no separate call.
- **The 41 negative scenarios** (`-N`) run with `run selection`, with the skills and the
  French prompt unchanged. They are scored by the harness only, not by the judge. A
  negative scenario whose needs are missing is ENV.
- Runs under `--force-skill` are left out: their prompt names the skill.

```bash
python3 tests/benchmark/bench.py run ab --campaign $C --rep 1          # positives, with benchmark 3
python3 tests/benchmark/bench.py run selection --campaign $C --rep 1   # negatives
```

**Why no turn cap.** The first version stopped selection runs after 5 turns, to save
cost. In the December 2026 campaign, 9 scenarios gave a different outcome in the capped
and the full runs, and 8 of them loaded the skill only in the full run. That run loaded
it as its first action, while the capped run finished the task without it. The cap
changed what the agent did, not only when it stopped. A full run costs about $0.22
against $0.19 for a capped one.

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

## Reading the results

| Result | Likely cause | Next step |
| --- | --- | --- |
| `none` on positives | The description does not match the words of the request | Put the words users write in the description, with its `Use when …` clause |
| `other` on positives | A neighbouring skill claims the request | Sharpen both descriptions and name the boundary in each |
| `wrong` on negatives | The description is broader than the skill | Add the excluded case and the skill to use instead, with its exact name |
| Same scenario PASS and FAIL across repetitions | The choice is borderline | Read the transcripts; one repetition is not a verdict |

Change the description, then measure that skill again in a new campaign: `run execution
--only <skill>` for its positive scenarios and `run selection --only <skill>` for its
negative ones. The judge is not needed to read the selection.

## Limits

- **Positives and negatives in different runs.** Positives come from the A/B runs, where
  the agent also does the task; negatives run on their own. Both are full runs with the
  same call, so the agent sees no difference.
- **What counts as a load.** A skill read in a way the patterns above miss is not seen,
  for example through a script that prints it. Its transcript still shows the call.
- **One model.** A smaller model may choose differently; the
  [model sweep](../ab-testing.md#model-sensitivity) of `ab-testing.md` covers that question.
- **Global skills.** User-level skills and plugins are visible as in a real session;
  `other_skills_loaded` lists those that the agent loaded.
