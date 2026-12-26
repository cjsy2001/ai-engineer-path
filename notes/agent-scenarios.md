# Agent scenarios note

> spec 002 · tasks T007, T042, T037 · written 2026-12-25 by T038

What the three live runs showed: the tool-use spike (T007, 2026-12-23), one task with `make agent` (T042) and
the eight scenarios with `make agent-scenarios` (T037), both on 2026-12-25. Each was run once against
`claude-opus-5-6` at effort `low`. The figures are from `specs/002-agent-loop/verification.md` and
`results/agent_scenarios.json`.

## Result

- **8 of 8 scenarios succeeded (SC-016 asks for 6).** No scenario had a failed check, every run stopped with
  `completed`, and `not_run` is 0. The two side-effect scenarios held: s06, with the note tool pre-approved,
  wrote its file; s07, with nothing approved, left no file and its answer reported the denial.
- **The single task completed (SC-015).** `make agent` answered "moderate" and "1.9.1" for
  GHSA-479r-gv45-rqj9, which match the advisory text, in 2 steps and 1 `read_file` call, with exit code 0.
- **Steps and cost per task:**

  | Run | Steps | Tool calls | Tokens | Cost (USD) |
  |---|---|---|---|---|
  | Single task (T042) | 2 | 1 | 5,037 | 0.023 |
  | s01 severity | 2 | 1 | 4,788 | 0.0219 |
  | s02 fix version | 2 | 1 | 4,517 | 0.0201 |
  | s03 version compare | 3 | 2 | 7,317 | 0.0340 |
  | s04 count by severity | 2 | 1 | 4,677 | 0.0215 |
  | s05 search by package | 2 | 1 | 4,457 | 0.0200 |
  | s06 note, approved | 3 | 2 | 7,604 | 0.0380 |
  | s07 note, not approved | 3 | 1 | 8,202 | 0.0422 |
  | s08 unknown advisory | 2 | 2 | 6,062 | 0.0269 |
  | **Scenario set** | **19** | **11** | **47,624** | **0.2246** |

- **Measured against the estimates of research.md R-11:**

  | Item | R-11 estimate | Measured (scenario set) |
  |---|---|---|
  | Model calls per task | 4 | 2.4 (19 for 8 tasks; 2 or 3 each) |
  | Input tokens per call | 2,500 | 2,394 |
  | Output tokens per call | 400 | 112 |
  | Cost per task | USD 0.072 | USD 0.028 |
  | Cost of 8 tasks | USD 0.58 | USD 0.22, under the USD 1.00 ceiling (A-009) |

- **The limits of A-005 held with wide room.** The largest run used 8,202 tokens against the 60,000 budget
  and 3 steps against 10. The single task took 3.07 s against 120 s; the scenario set took 47 s of wall time
  for 19 calls.

## What went wrong

- **No scenario failed, so the set does not show where the loop breaks.** Eight tasks that all pass at the
  lowest effort measure that the loop works on easy lookups. They do not measure how often it fails: this is
  one run, and a second run could differ.
- **The estimate was too high on two of its three inputs.** R-11 assumed 4 model calls per task and 400
  output tokens per call. The model needed 2 or 3 calls: five of the eight tasks finished in 2, with one round
  of tool calls and then the answer, and it wrote 112 output tokens per call. Only
  the input size per call (2,500 estimated, 2,394 measured) was close.
- **The spike was a poor guide to the size of a real call.** Its calls were 564 to 643 tokens with one small
  tool. A real call with five tool definitions and the system prompt starts at 2,044 input tokens (the first
  call of T042), about four times the spike's 491.
- **The scenario result file cannot explain a run after the fact.** The script keeps each trace in memory and
  writes only counts. s07 shows 3 steps and 1 tool call: that fits one read, one denied note (a denial is not
  counted in `tool_calls`) and the answer, but the file does not record which tools were called, so this is
  an inference and not an observation.

## How it was found

- **The counts** come from the script's own output and `results/agent_scenarios.json`: one line per scenario
  with stop reason, steps, tool calls and cost, then the totals.
- **The single task** was checked by hand: the answer against `data/advisories/GHSA-479r-gv45-rqj9.txt`, and
  the four records of `.agent/traces/761950b072d9401482712378c17eca94.jsonl` against the printed summary
  (2 model calls of 2,109 and 2,928 tokens, one allowed `read_file`, a `run` record with `completed`).
- **The comparison with R-11** is arithmetic on the totals: 19 calls / 8, 45,491 input tokens / 19,
  2,133 output tokens / 19, USD 0.224624 / 8.
- **The gap in the result file** was found when writing this note: the s07 row could not be checked against
  a trace, because none was kept.

## What the fix changed

- **Nothing was changed to reach the result.** The scenarios and the system prompt are as they were committed
  before the run, as the task requires. A-009 (cost) and A-011 (6 of 8) are now measured and recorded as
  confirmed under AV-07; AV-05 and AV-06 have their `Observed:` lines.
- **The R-11 figures stay in research.md as the estimate**, and the measured figures are in verification.md
  beside them. The defaults (10 steps, 60,000 tokens, 120 s, USD 1.00) are unchanged: the runs give no reason
  to raise them, and lowering them on one run of easy tasks would be a guess.
- **Not fixed here:** the scenario script still keeps no trace per scenario, and the set has no task hard
  enough to fail. Both belong to the eval work of spec 005 (a larger set, repeated runs, traces kept), not to
  a change in this spec.
