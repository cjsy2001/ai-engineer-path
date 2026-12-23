# Cross-artifact analysis: Agent loop

> seq: 002 · agent-loop · 2026-12-23 · run analyze-002-20261223-1 · fresh session (handoff H-012)
> inputs: spec.md, research.md, plan.md, data-model.md, tasks.md at commit 7ba9929 (hashes match the plane)

## Verdict

**Fails the gate.** Health score **71** (the gate is 80). Critical 0, High 0, Medium 4, Low 13.

`100 − (4 × 4) − (13 × 1) = 71`

Two of the Medium findings are in spec.md, so the earliest phase at fault is **clarify**.

Nothing found is a design fault. The loop design, the order lookup → validation → policy → approval →
execution, and the limits are consistent across plan.md, data-model.md and tasks.md. The findings are two
spec statements that the decisions D-015 and D-017 changed without amending the text, two task-level
faults that would surface during implementation, and small gaps.

## Findings

| Id | Sev | Pass | Where | Finding | Fix (phase) |
|---|---|---|---|---|---|
| M1 | Medium | inconsistency | spec.md FR-016 against FR-025, D-015 | FR-016 says ask MUST resolve to deny when "the run is not interactive". FR-025 and D-015 let a run that is not interactive approve the tools named by the pre-approval flag, and the scenario script depends on it (s06). Two MUST statements on a security control disagree; plan and tasks follow D-015. | Amend FR-016: deny when no approver is configured, or when the run is not interactive and the tool is not pre-approved (clarify) |
| M2 | Medium | inconsistency | spec.md A-008 against research.md R-03, D-017 | A-008 says `refused` covers "a reply in which the model declines the task". R-03 and D-017 narrow it to `stop_reason == "refusal"`; a decline in plain text ends as `completed`. The narrowing is sound (it is the only signal a program can check) but spec.md still states the wider meaning, which is the drift the spec 001 retro rule names. | Amend A-008 to the narrowed meaning and cite D-017 (clarify) |
| M3 | Medium | underspecification | tasks.md T028 against T020, T022 | T028 changes the shared `run` fixture to `default_policy(registry)` with `DenyAll`. Under that policy a side-effecting tool is ask, so it is denied and its handler never runs. T020 (a timed-out side-effecting tool says the action may still have taken effect) and T022 (a side-effecting tool that fails has exactly one handler call, SC-009) then fail. T028's own test command runs the whole folder, and its plan names no test file to revise. | T028 names the tests it revises, or the fixture takes a policy and approver from T016 on (tasks) |
| M4 | Medium | underspecification | tasks.md T001, T007, T036 | T001 creates the headings AV-01 to AV-08, SC-015 and SC-016 in verification.md. The test commands of T007 and T036 then grep for those headings, so they pass with nothing recorded. T036's command never runs the live task, so SC-015 can be marked done with no live run. | Grep for a recorded result line (for example `^Result:` under the heading), or let the task that records create the heading (tasks) |
| L1 | Low | inconsistency | spec.md FR-014 against FR-017 | For a side-effecting tool with no matching rule, FR-014 says deny and FR-017 says "without an explicit rule its decision is ask". data-model.md takes deny (`default_deny`) and makes ask an explicit rule of `default_policy`. The stricter reading is built; the spec text is not. | Reword FR-017: the default policy gives ask, never allow (clarify) |
| L2 | Low | duplication | tasks.md T016, T017, T020, T021 | FR-009 is tested and built in T016 and T017, tested again in T020, and listed on T021, whose plan has no step for it. | Drop FR-009 from T021; keep the fuller test in T020 only (tasks) |
| L3 | Low | ambiguity | data-model.md Scenario, Run result | The check `tool_called` does not say whether it means asked for or run, and nothing says where the script reads it: `RunResult` holds a count only. | Define it (reached a handler, read from the trace) (plan) |
| L4 | Low | inconsistency | plan.md loop signature, tasks.md T031, research.md R-13 | `trace` is required in plan.md's signature and optional in T031. The trace file is named by `run_id`, which the loop mints, but the command must create the file before the run. | One statement of who mints `run_id` and whether `trace` is required (plan) |
| L5 | Low | invariants | tasks.md T034, T025 | T034's command `A && B; test $? = 2 && make lint` passes when pytest itself exits 2 (a collection error): the gate fails open. T025's `-k "not approver and not Approver"` depends on test names that T024 does not fix. | Group as `( B; test $? = 2 )`; name the tests or split the file (tasks) |
| L6 | Low | inconsistency | research.md R-11 | `AGENT_MAX_RESULT_CHARS` 8,000 is justified as "smaller than an OSV record dump". The largest OSV file is 4,297 bytes (`wc -c data/advisories/osv/*`), so no live result is cut. R-11 also says every figure in both tables is confirmed by AV-05 to AV-07, which do not cover this setting, the model timeout or `max_tokens`. | Correct the basis; say which settings are plain defaults (plan) |
| L7 | Low | inconsistency | plan.md, tasks.md, D-017 | Counts and references: plan.md and D-017 cite research R-01 to R-13, and research.md runs to R-15; the plan summary says two live commands and there are three; the test table omits `test_agent_errors.py` and `test_agent_config.py`; the tasks header says only T009 waits for T007, but T034 and T036 import `model/claude.py`. | Correct the four statements (plan, tasks) |
| L8 | Low | inconsistency | tasks.md T006 against T016 | `ScriptedModel` records a deep copy of every call, and T016 asserts the assistant content passed back is "the same object". Identity cannot be asserted on a copy. | Assert equality, or state how the test reaches the live list (tasks) |
| L9 | Low | ambiguity | spec.md FR-007, FR-020; plan.md | FR-007 says the budget is "passed"; plan.md stops at `>=`. FR-020 says a result is cut "to that size"; plan.md appends the marker after the cut, so the text is longer than the limit. | State `>=` and whether the marker is inside the limit (clarify, plan) |
| L10 | Low | coverage | tasks.md T010; research.md R-06 | T010 tests five of the six invalid cases of R-06; "JSON Schema not of type object" is missing. Nothing checks that a name in `path_params` is a field of the input model, so a misspelt name skips the policy's path check (the handler's check still runs). | Add both cases (plan, tasks) |
| L11 | Low | invariants | data-model.md Approver; tasks.md T026 | The terminal prompt prints arguments supplied by the model. Control characters are not escaped, so text could redraw the line the approver reads. | Print the arguments escaped (`repr` or JSON) (plan) |
| L12 | Low | underspecification | tasks.md T007; research.md AV-02 | AV-02 is about passing thinking blocks back unchanged. T007 does not ask whether a thinking block was present, so at effort `low` AV-02 can pass without being exercised. | Record the block types per reply under AV-02 (tasks) |
| L13 | Low | invariants | plan.md Scenario run; NFR-005 | The scenario script has no stop on total cost. Eight runs that each reach the 60,000 token budget cost at least USD 1.92, above the USD 1.00 ceiling; T037 checks only afterwards. | Stop the set when the running cost passes the ceiling (plan) |

## Points raised by the handoff

| Point | Judgement |
|---|---|
| A-008 against R-03 | Finding M2. The narrowing is right; the spec text is stale. |
| The loop is built across US2 to US7 and the permission step arrives at T028 | Acceptable as an order of work: every task leaves the suite green, and no command reaches the loop before T034, where policy and approver are required arguments. The real cost is M3. |
| FR-009 in T017 and T020 | Finding L2. |
| Unmeasured figures each have an assumption and a confirming task | Holds for every numeric criterion: A-005 → AV-05 → T007 and T036; A-009 and A-011 → AV-07 → T037; effort → AV-06 → T037; NFR-007 has a measured basis; SC-001 is covered by A-010. The gap is three settings that are not criteria (L6). |
| API facts come from the bundled reference and SDK introspection | Acceptable. The facts the code depends on are AV-01 to AV-04 and AV-08, and T007 settles them before T009 writes the client. This analysis did not check the API facts against the live docs. See L12. |

## Passes

1. **Duplication.** L2. The defaults appear in research.md, `.env.example` and `config.py` by design.
2. **Ambiguity.** L3, L9. No TODO and no clarification marker is left.
3. **Underspecification.** M3, M4, L12.
4. **Invariants and constraints.** L5, L11, L13. No secret, no cloud resource, no new dependency, no workflow
   change, no `continue-on-error`. Live tasks are gated on the user's agreement.
5. **Coverage.** All 29 FR have at least one task; all 41 tasks cite an FR and carry a tier. SC-001 to SC-018
   each have a test or a task. L10.
6. **Inconsistency.** M1, M2, L1, L4, L6, L7, L8.

## Repo facts checked in this session

- `pyproject.toml`: `packages = ["src/foundations"]`, `pythonpath = ["."]`, no agent framework in `uv.lock`;
  anthropic 2.24.0, pydantic 2.14.4.
- `Makefile` defines `ENV_FILE`; `.github/workflows/ci.yml` runs ruff and pytest over the whole repo.
- `tests/conftest.py` removes the credential and blocks sockets for every test.
- `data/advisories/`: 24 text files, 29,550 bytes, the largest 2,858; 24 OSV files, the largest 4,297.
  `GHSA-479r-gv45-rqj9` exists. The text files carry Severity, Package and First patched version lines.
- `exercises/_common.py` has the price for claude-opus-5-6, `cost_usd` and `write_result`.
- `tests/test_notes.py` names its six notes, so four new notes do not break it.

## Next

Reopen at **clarify** for M1, M2, L1 and L9; then plan (L3, L4, L6, L7, L9 to L11, L13) and tasks (M3, M4,
L2, L5, L7, L8, L10, L12); then analyze again in a fresh session.
