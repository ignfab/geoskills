# Benchmark 3: added value

**Question:** for each skill, does the same agent, on the same scenario, do better with
the skills installed than without them?

A skill earns its place when it turns failures into successes. When the agent succeeds
without it, the skill adds nothing measurable on that scenario, whatever its quality.
Common rules are in the [benchmark README](README.md).

## Runs

- The 87 positive scenarios, three repetitions, each run twice: **with** the 25 skills in
  `.claude/skills/`, and **without** them. Nothing else differs (see
  [Isolation](README.md#isolation)).
- The two runs of a pair run back to back; which one runs first alternates.
- Negative scenarios are not run: without skills they have no meaning.
- The `with` runs are also the runs of [benchmark 2](2-execution.md).

```bash
python3 tests/benchmark/bench.py run ab --campaign $C --rep 1
python3 tests/benchmark/bench.py judge --campaign $C
```

## Scoring

Both runs of a pair are scored by the judge of [benchmark 2](2-execution.md#the-judge),
with the same rubric and the same rule. The judge is blind to the arm:

- its directory and the copy of the run name no arm or scenario;
- the copy holds neither the transcript nor `.claude/`;
- `tool-calls.txt` leaves out calls to the `Skill` tool and reads of skill files, and
  writes the folder of a skill's helper script as `[script]/`.

A pair counts when both runs are PASS or FAIL. Here, unlike in benchmark 2, a run with
the skills that did not load the expected skill keeps its verdict: the question is what
installing the skills changes, triggering included.

| With | Without | Reading |
| --- | --- | --- |
| PASS | FAIL | Favourable pair: the skill made the difference |
| PASS | PASS | No difference in the result; compare turns and cost |
| FAIL | FAIL | The skill does not solve the task (see benchmark 2) |
| FAIL | PASS | Unfavourable pair: the skill misled the agent |

### The result alone

A run can reach the right result and still FAIL, because a checklist item is only
`partial` or a conduct fault was found: it read no capabilities before querying, gave no
access date, or left a check implicit. The report therefore counts the pairs a second
time on the judge's `result` alone, and gives the mean checklist score of each arm. The
verdict stays the one of the full rule; the second count says how much of it comes from
the result and how much from the procedure. In the pilot of December 2026, 13 of the 15
runs without the skills that failed had the right result.

## Verdicts

Let *b* be the favourable pairs and *c* the unfavourable ones. If the skills changed
nothing, each discordant pair would be favourable or not with probability ½. The exact
one-sided McNemar test gives the probability of at least *b* favourable pairs out of
*b + c* under that assumption: `p = Σ C(b+c, k) / 2^(b+c)` for *k* from *b* to *b + c*.

| Verdict | Rule |
| --- | --- |
| **Demonstrated** | *b > c* and *p* < 0.05 |
| **Probable** | *b > c*, but *p* ≥ 0.05: too few pairs to conclude |
| **None measurable** | *b = c*, usually because both arms pass; the report gives the cost and turns of each arm |
| **Negative** | *c > b*: the skill does more harm than good on these scenarios |

The verdict is given per skill, over its pairs, and once overall, over every pair of the
campaign. Control scenarios (marked *control* in the
[scenario matrix](../ab-testing.md#scenario-matrix): CRS-05, RAS-01, RAS-04, GPD-01, GEO-05)
are expected to pass in both arms. They are left out of the verdicts and shown apart.

### How many pairs

| Unfavourable pairs *c* | Favourable pairs *b* needed | *p* |
| --- | --- | --- |
| 0 | 5 | 0.031 |
| 1 | 7 | 0.035 |
| 2 | 9 | 0.033 |
| 3 | 10 | 0.046 |

Nine skills have only two positive scenarios, so six pairs over three repetitions. They
can reach *demonstrated* only with at least five favourable pairs and no unfavourable one.
A *probable* verdict on such a skill is not evidence against it: add a scenario that tests
what the skill brings, or run more repetitions in a new campaign.

## The audit

The human audit of [benchmark 2](2-execution.md#the-human-audit) covers both arms. It also
takes both runs of every discordant pair of a skill whose verdict is not *none
measurable*, because these pairs make the verdict. The report gives the agreement between
the judge and the person separately for each arm: a judge that favours one arm would show
there.

## Report

`report.md`, section *3. Added value*, and the overview at its top:

| Table | One row per | Columns |
| --- | --- | --- |
| Overview | Benchmark | Pairs, PASS rate per arm, favourable and unfavourable pairs, *p*, overall verdict; the same on the result alone, with the mean checklist score per arm |
| Per skill | Skill | Pairs, PASS with, PASS without, favourable, unfavourable, *p*, verdict, right results and mean checklist score per arm, mean cost and turns per arm |
| Per scenario | Scenario | Verdict per repetition in each arm, marked *(result right)* when a FAIL had the right result, and the trap that the run without the skills should fall into (*Watch in B*) |
| Control scenarios | Control scenario | Verdict per repetition in each arm |

## Limits

- **Partial blinding.** Helper scripts and the way a run works can still betray the arm:
  `[script]/` appears only in runs with the skills. Files written by the agent are not
  redacted. The judge is told to score what the run did, and the audit checks its
  agreement in each arm.
- **What "without" means.** The agent without the skills keeps its own knowledge, web
  search and the public documentation of the services. The benchmark measures what the
  skills add to Opus with these tools, not what they add to an agent with no knowledge.
- **One model.** A smaller model may gain more from the skills; the
  [model sweep](../ab-testing.md#model-sensitivity) addresses selection across models.
- **Checklists written with the skills.** The checklist items come from the same authors
  as the skills, and often name a step that the skill teaches. A run without the skills
  that skips such a step fails even with the right result: read the verdict with the
  count on the result alone.
- **Effort.** A pair where both runs pass can still differ in cost, turns or risk. The
  per-skill table gives the cost and turns; the verdict counts results only.
- **Live data.** A service that changes between two campaigns can change a verdict;
  compare campaigns by their pairs, not by a single run.
- **Chained scenario.** WFS-03 extends the output of WFS-01 of the same arm: a failure of
  WFS-01 can carry over to WFS-03.
