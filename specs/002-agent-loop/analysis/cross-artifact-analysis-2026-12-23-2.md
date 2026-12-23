# Cross-artifact analysis: Agent loop (second pass)

> seq: 002 · agent-loop · 2026-12-23 · run analyze-002-20261223-2 · fresh session (handoff H-014)
> inputs: spec.md, research.md, plan.md, data-model.md, tasks.md in the working tree, uncommitted on top of
> 7ba9929. Their sha256 values match the plane (`stf_verify`: no drift).

## Verdict

**Passes the gate.** Health score **91** (the gate is 80). Critical 0, High 0, Medium 0, Low 9.

`100 − (9 × 1) = 91`

All 17 findings of the first report (score 71) are fixed, and each fix is consistent across the five files.
The rework introduced no contradiction between spec, plan and tasks. The nine findings below are small:
six are loose ends of the rework and three were there before it. None blocks implementation. Each has a
"Handle in" column naming the task where the implementer settles it, so no phase has to be reopened.

## Findings

| Id | Sev | Pass | Where | Finding | Handle in |
|---|---|---|---|---|---|
| N1 | Low | coverage | spec.md SC-011; tasks.md T027, T030 | SC-011 asks for "the decision in the trace" for each of allow, deny and ask. T027 runs before the trace exists and asserts handler counts and results only. T030 asserts `decision` and `rule` for an allowed, a denied and an unknown call. No task asserts the trace record of an ask (approved, refused, no approver). | T030: add the three ask cases |
| N2 | Low | underspecification | tasks.md T024, T025, T035 | T025's command runs `test_agent_policy.py` with `-k "not test_approver_"` before `approval.py` exists (T026). If T024 imports `agentloop.approval` at the top of the file, collection fails and `-k` never applies. T035 has the same shape: "the check-function tests fail until T036" holds only if `exercises.agent_scenarios` is not imported at module level. Neither task says where the import goes. | T024, T035: import inside the tests or a fixture |
| N3 | Low | ambiguity | spec.md SC-016; data-model.md Result file; tasks.md T037 | After a cost stop the file still has 8 rows, some `not_run`. data-model.md does not say whether `scenarios` counts `not_run` rows, and SC-016 ("a results file for at least 8 tasks") does not say whether a `not_run` row is a task. T037's check `m['scenarios'] >= 8` passes either way. See "SC-016 and `not_run` rows" below for the reading that fits the artefacts. | T036: `scenarios` counts every row; T041 judges SC-016 with `not_run` as not succeeded |
| N4 | Low | inconsistency | plan.md Summary | "Decisions in force" lists D-018 and not D-019, though plan.md carries every D-019 addition (required trace, escaped prompt, `path_params` check, cost stop, `tool_use_without_calls`). | Next edit of plan.md; no behaviour depends on it |
| N5 | Low | inconsistency | plan.md Project changes; tasks.md T002; research.md R-11; data-model.md Run limits | plan.md says `.env.example` gains "the `AGENT_*` settings with their defaults". T002 lists 13 and leaves out `AGENT_ADVISORY_ROOT`, `AGENT_NOTES_ROOT` and `AGENT_TRACE_DIR`, which data-model.md gives to `AgentSettings`. The default of `trace_dir` (`.agent/traces`) is stated only through the trace file path in plan.md and R-13, not in the settings tables. | T002 and T005: add the three, with `data/advisories`, `.agent/triage`, `.agent/traces` |
| N6 | Low | inconsistency | plan.md Command; data-model.md Approver | The non-interactive case is stated twice. plan.md builds `CliApprover(PreApproved, TerminalApprover when stdin is a terminal)`, so the terminal part can be absent. data-model.md gives `TerminalApprover` an `is_interactive` argument that already answers False, and does not say `CliApprover.terminal` may be None. Both deny, so FR-016 holds either way. | T026: always build `TerminalApprover` and let `is_interactive` decide |
| N7 | Low | invariants | tasks.md T042, T033 | T042's command greps `.agent/traces/*.jsonl` for `"completed"`. Any trace there passes it, including one written by an offline run of the command with a scripted model. T033 says "tmp_path roots" and does not name the trace directory. The `Observed:` line under `## SC-015` is what carries the proof; the grep adds little. | T033: set `AGENT_TRACE_DIR` under tmp_path; T042: the implementer names the trace file in the `Observed:` line (already in its plan) |
| N8 | Low | underspecification | tasks.md T035, T036; plan.md Scenario run | The cost stop sits in `main()` (T036), which builds the real model. T035 must test it offline, and plan.md names only the check functions and the row loader as pure. No seam is named, where `cli.main` has `model=None`. | T035 fixes the seam in its test (a function that takes the model, or `main(model=None)`); T036 follows it |
| N9 | Low | invariants | tasks.md T007 | T007's test command starts with the live spike, so capturing the evidence makes a second billed run after the one in the plan step. T042 and T037 check artefacts only. The cost is a few cents (four calls), and the task is already gated on the user's agreement. | T007: run the command once and use that output for both |

## Points raised by the handoff

| Point | Judgement |
|---|---|
| Is each fix of the first report complete and consistent? | Yes, see the table in the next section. |
| `AGENT_SCENARIO_COST_CEILING_USD` | Consistent: research.md R-11 and R-14, plan.md (Scenario run, Security controls, R1), data-model.md (`scenario_cost_ceiling_usd`, default 1.00), T002 (`.env.example`), T005 (fields as in data-model.md, greater than 0), T035 (test), T036 (`settings.scenario_cost_ceiling_usd`). The comparison is "reached", which matches the `>=` rule of R-12. Related gap: N5. |
| `not_run` rows | Consistent between R-14, plan.md, data-model.md (row and metrics), T035, T036 and T037. Two things share the word: a tool-result kind in the loop and a row flag in the result file. They are in different files and types, so no clash. Open point: N3. |
| Required `trace` across T017, T028, T031 | Consistent. T017 states the signature "at this task" without `policy`, `approver` and `trace`, and says which task adds each. T028 adds `policy` and `approver`, T031 adds `trace` and `RunResult.run_id`. plan.md, data-model.md and R-13 all say the trace is required and mints the id. T034 uses `Trace.in_dir`, T036 a new in-memory `Trace`. |
| T042's position and test command | The position is right: after T034 (command) and T036, before T037, and the plane takes tasks in file order, so the id out of sequence does no harm. A-005 and AV-05 point at "the first single-task run", which is T042. The command: N7. |
| Does SC-016 still read correctly with `not_run` rows? | It reads correctly under one reading, which the artefacts support but do not state. See the section below and N3. |
| Do the `run` fixture changes of T028 and T031 leave earlier tests green? | Yes. Under `default_policy(registry)` with `DenyAll`, read-only tools are allowed, so every test of T016, T018, T020 and T022 with a read-only tool keeps passing. The two tests that need a side-effecting handler to run (T020 timeout message, T022 called exactly once) are named in T028 and get `PreApproved`. T013's tool tests call handlers directly. T031's default `Trace()` changes no behaviour. The suite is red only between a test task and its implementing task (T027 to T028, T030 to T031), which is the intended order. |
| API facts against the live docs | Not checked in this session either. They stay with the spike: AV-01 to AV-04 and AV-08 are settled by T007 before T009 writes the client, and T009 revises the T008 tests from the result. |

## The first report's findings, re-checked

| Id | State now |
|---|---|
| M1 | Fixed. FR-016 denies a non-interactive ask unless the tool was pre-approved by name; agrees with FR-025, D-015, T033. |
| M2 | Fixed. A-008 covers only `stop_reason == "refusal"`; agrees with R-03 and D-017. |
| M3 | Fixed. T028 names the two tests it revises and the fixture defaults. |
| M4 | Fixed. T001 creates no heading (and its command checks that); T007, T042, T037 add headings with an `Observed:` line and grep for it. The live single-task run is its own task, T042. Residue: N7. |
| L1 | Fixed. FR-017 and FR-014 agree; data-model.md `default_deny` matches. |
| L2 | Fixed. FR-009 is off T021. T016 tests that nothing runs, T020 the content. |
| L3 | Fixed. `tool_called` means the call reached its handler, read from the trace (R-14, data-model.md, T035, T036). |
| L4 | Fixed. One statement in R-13, plan.md, data-model.md, T031. |
| L5 | Fixed for T034 (`{ …; test $? = 2; }`) and for the test names of T024. Residue: N2. |
| L6 | Fixed. R-11 gives the measured basis and names the plain defaults. `wc -c` figures re-checked in the first report. |
| L7 | Fixed in plan.md and tasks.md. The record D-017 still cites R-01 to R-13; decision records are not edited, and D-019 corrects it. |
| L8 | Fixed. T016 compares by equality. |
| L9 | Fixed. FR-007, US3, R-12, plan.md and T018 all say reached or passed; FR-020, plan.md step 5 and T020 agree on the marker. |
| L10 | Fixed. Eight invalid cases in R-06, data-model.md, T010, T011 and the plan's test table. |
| L11 | Fixed. `json.dumps(..., ensure_ascii=True)` cut to 500 characters in R-09, plan.md, data-model.md, T024, T026. Checked in this session: it escapes U+001B, a newline, U+007F and U+009B. |
| L12 | Fixed. T007 lists block types per reply under AV-02. |
| L13 | Fixed. Cost stop in R-14, plan.md, data-model.md, T035, T036. |

## SC-016 and `not_run` rows

SC-016 has two parts: a results file for at least 8 tasks, and at least 6 of the 8 ending with the expected
outcome. With the cost stop:

- A `not_run` row has `success: false` (data-model.md, R-14), so it counts against "6 of 8". The second part
  stays well defined: a set stopped after five scenarios cannot meet it.
- The first part is met by row count only. That is the reading T037 uses (`scenarios >= 8`), and T037's plan
  tells the implementer to record the figures and ask the user when the script stopped at the ceiling.
- So a cost stop cannot make SC-016 pass by accident. What is missing is one sentence saying `scenarios`
  counts every row (N3). A stop at the ceiling also means NFR-005 was missed, which A-009 already sends to
  the user.

## Passes

1. **Duplication.** None new. Defaults appear in research.md, `.env.example` and `config.py` by design.
2. **Ambiguity.** N3. No TODO and no clarification marker in any of the five files.
3. **Underspecification.** N2, N8.
4. **Invariants and constraints.** N7, N9. No secret, no cloud resource, no new dependency, no workflow
   change, no `continue-on-error`. The three live tasks are gated on the user's agreement. Deny by default,
   ask for side-effecting tools, path confinement before any rule, and no bypass argument are stated the
   same way in spec, plan, data-model and tasks.
5. **Coverage.** All 29 FR have at least one task. All 42 tasks cite an FR and carry a tier. SC-001 to
   SC-018 each have a test or a task; SC-011 is partly covered (N1). Every unmeasured number has an
   assumption and a confirming task: A-005 → AV-05 → T007 and T042; A-009 and A-011 → AV-07 → T037; effort
   → AV-06 → T037; NFR-007 has a measured basis; SC-001 is covered by A-010.
6. **Inconsistency.** N4, N5, N6.

## Repo facts checked in this session

- `Makefile`: `ENV_FILE` is `--env-file .env` when `.env` exists, else empty; `.PHONY` and `live` as the
  plan assumes.
- `exercises/_common.py`: price for claude-opus-5-6 at 4.0 and 20.0, `cost_usd(model, input_tokens,
  output_tokens, *, calls)`, `write_result(exercise, *, model, variant, metrics, ...)`.
- `pyproject.toml`: `packages = ["src/foundations"]`, `pythonpath = ["."]`, `testpaths = ["tests"]`.
- `data/ATTRIBUTION.md` exists; `data/advisories/GHSA-479r-gv45-rqj9.txt` exists; `results/` is tracked.
- Spec 001's tests read `pyproject.toml` only for existence and `.env.example` only in a comment, so the
  edits of T001 and T002 do not break them.
- `json.dumps(..., ensure_ascii=True)` on Python 3.12 escapes U+007F and U+009B as well as U+0000 to U+001F.

## Next

The spec moves to **done**. Implementation starts at T001. N1 to N9 are handled in the tasks named above;
none needs a reopened phase.
