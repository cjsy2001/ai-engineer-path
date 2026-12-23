# Cross-artifact analysis: Foundations

> seq: 001 · ai-engineer-path · 2026-12-22 · run analyze-001-20261222-1 · fresh session (picked up from H-001)

Inputs read: spec.md, research.md, plan.md, data-model.md, contracts/openapi.yaml,
contracts/advisory-extraction.schema.json, tasks.md, `.claude/rules/*.md`, CLAUDE.md, and the current
Makefile, `.gitignore` and `secrets.yml`. The artefacts were not changed.

## Verdict

**Fail.** Health score **62** (the gate needs 80 or more). High findings: **0**. Critical findings: **0**.

| Severity | Count | Points each | Total |
|---|---|---|---|
| Critical | 0 | −15 | 0 |
| High | 0 | −8 | 0 |
| Medium | 7 | −4 | −28 |
| Low | 10 | −1 | −10 |
| **Score** | | | **62** |

The seven Medium findings alone bring the score to 72, so the result does not depend on how the Low findings
are grouped. Six of the seven (F-01 to F-06) sit in the plan-phase artefacts (plan.md, research.md, data-model.md), so the
earliest phase at fault is **plan**.

Nothing found breaks a rule in `.claude/rules/`. Requirement coverage is complete in both directions.

## Findings

| Id | Pass | Severity | Where | Finding | Suggested fix |
|---|---|---|---|---|---|
| F-01 | Inconsistency | Medium | plan.md Project skeleton, Embeddings, CI; tasks T001, T027 | `numpy` is only in the `exercises` dependency group, but the ranking logic is "cosine similarity in numpy" and its test lives in `tests/test_exercises.py`, which runs in the offline suite. `make install` and CI run `uv sync --locked` with no group, so the suite cannot import the ranking code. T027's own test command runs `pytest` before it syncs the group, so the task fails as written. NFR-005, SC-001 and FR-016 depend on this. | Decide in plan: put `numpy` in the `dev` group (or runtime), keep only `fastembed` in `exercises`, and import `fastembed` inside the function that builds the embedder. |
| F-02 | Underspecification | Medium | plan.md Model client, Exercises; tasks T009, T030, T033 | `ModelClient` has one method, `extract(system, document, schema)`, and `ClaudeClient` always calls `messages.parse` with `output_format`. The hallucination exercise needs a free-text reply, and prompt variant `v1` needs a call with no schema enforcement. T030 says "through `ModelClient`" and the diagram shows exercises using the interface, but no call shape covers either case. | Define the interface for both cases in plan (for example `schema` optional, with a plain `messages.create` path that returns raw text), and add the FakeClient and ClaudeClient tests for it to T009 and T015. |
| F-03 | Underspecification | Medium | spec NFR-004; plan.md Exercises table; tasks T022, T037 | `live_extract.py` writes no result file ("printed 5 of 5") and the service response carries no token usage, so the script cannot print its token use (NFR-004), and T037's sum over `results/*.json` leaves out the 5 extraction calls that research R-12 counts. | Give `live_extract.py` a result file. It can read usage from the service log line, or the service can return usage in response headers. Choose one in plan. |
| F-04 | Underspecification | Medium | research R-07; plan.md `config.py`, Test strategy; tasks T005, T006 | R-07 says Settings read the key "from the environment or a gitignored `.env`". The offline fixture only deletes `ANTHROPIC_API_KEY` from the environment. Once a real `.env` exists (from T004 on), Settings would still load the key from the file, so the `not_configured` tests fail on the development machine and tests hold a live key. The live commands already pass `--env-file .env`, so it is unclear which mechanism is meant. | Choose one in plan: Settings read the environment only and `make run` passes `--env-file .env`, or the fixture also turns off `.env` loading. State it in T005 and T006. |
| F-05 | Inconsistency | Medium | spec A-006, SC-010; plan.md Hallucination, Risks R2; task T030 | Under the string rule, every reply other than exactly `NOT_IN_CONTEXT` is unsupported. The baseline prompt never mentions that token, so the baseline rate is about 100% by construction, including honest replies such as "the text does not say". Risk R2 says the opposite ("both rates are near zero"). SC-010 is then met almost automatically and the exercise measures whether a prompt names a sentinel, not whether grounding reduces unsupported answers. | In plan, tell both prompts how to decline (the same sentinel) and make grounding the only difference, or score declines by a wider string rule. Correct R2. If A-006 or SC-010 must change, that is the user's decision. |
| F-06 | Underspecification | Medium | research R-04; plan.md Validation and the repair attempt; tasks T015, T019 | plan.md treats `stop_reason` `max_tokens` as a validation failure that gets the repair attempt. research R-04 records that `parse()` raises on cut-short JSON, so the client never returns a reply to check. No task catches that exception or tests it, and data-model.md has no error code for an unexpected failure, so the request ends as an untyped 500 (FR-004 asks for a typed error). Separately, R-04 sizes `max_tokens` at "about twice the expected output" while R-03 records that thinking cannot be turned off; whether thinking tokens count against `max_tokens` on this model is not cited. | In plan, say that `ClaudeClient` turns the `parse()` exception into an invalid reply, add the case to T015, and add AV-09 for the `max_tokens` sizing, checked in T004. |
| F-07 | Inconsistency | Medium | research R-07; task T036 | T036 tells the README to offer `ant auth login` as credential setup. R-07 rejected the profile route: the service reports `not_configured` unless `ANTHROPIC_API_KEY` is set, and `ant` on this machine is Apache Ant. A reader who follows the README gets a 503. The command and the "CLI quickstart link" have no source in research.md. | Remove `ant auth login` from T036 and document only `ANTHROPIC_API_KEY` in `.env`. |
| F-08 | Invariants | Low | tasks T001, T003, T004, T010, T021, T037 (and T024 for AV-04) | Six tasks write results back into research.md, which the plane hashed at the plan phase. `stf_verify` will report lifecycle drift from T001 onward. The plugin treats drift as a warning (`src/factory.ts` line 1123), so nothing blocks, but every later handoff carries the warning. T024 does not say where the AV-04 result is recorded. | Record assumption results in the notes or in a new `verification.md`, and leave research.md as planned. |
| F-09 | Inconsistency | Low | tasks T003, T007, T008 | `[P]` markers that do not hold: T003 edits research.md, as does T001; T008 builds an `ErrorBody`, which T007 defines. | Drop `[P]` from T003 and T008, or remove the shared file and dependency. |
| F-10 | Ambiguity | Low | tasks T017, T018 | The `-k "limit or 413"` and `-k "line"` selectors do not narrow anything useful: pytest matches `-k` against the module name too, so `limit` selects all of `test_limits.py`. Both tasks' tests need the app wiring from T020 unless the tests build a minimal ASGI app. | Give T017 and T018 a unit test that runs without `app.py`, or state that they are verified by T020. |
| F-11 | Underspecification | Low | research AV-03; plan.md R5; task T025 | AV-03 (an over-limit request is not billed) is checked only by sending the request. If it is billed, one call of more than 1M input tokens costs over USD 4 at the R-03 price, four times the NFR-004 ceiling. AV-04 gets a docs check first; AV-03 does not. | Check the docs before the first run, and start with the smallest input that exceeds the limit. |
| F-12 | Inconsistency | Low | tasks T004, T006, T019 | T004 sets the `FOUNDATIONS_FALLBACKS` default, but `config.py` is created by T006. With risk R6 open, tasks.md does not say that the offline tasks (T005 to T018) can proceed while T004 waits for a key; only T019 depends on it. | T004 records the result; T006 reads it. State the dependency (T019 only) in the tasks.md header notes. |
| F-13 | Underspecification | Low | plan.md Embeddings; tasks T002, T027 | The embedding script is run with plain `uv run` after `uv sync --locked --group exercises`. That works only because `uv run` does not do an exact sync by default (`uv run --help` lists `--exact` as an option). The `live` target in T002 does not name the group at all. | Use `uv run --group exercises python -m exercises.embeddings` in T027 and in the `live` target. |
| F-14 | Inconsistency | Low | task T037; data-model.md Result file | The T037 plan says to run `make live` once, and its test command runs it again, which doubles the spend. `make live` needs the service running, which T037 does not say. The sum needs `usage.cost_usd` in every result file, including the embedding one, which has no token cost. | Split the test into the sum only; state the running-service precondition; state that `cost_usd` is 0 for embeddings and token counting. |
| F-15 | Coverage | Low | plan.md Security controls, Test strategy; tasks T013, T014 | No test covers a `document` over 60,000 characters (the "field length limit" in Security controls) or the `invalid_request` body shape for a 422. The Test strategy table omits four test files that tasks add (`test_config.py`, `test_error_types.py`, `test_fake_client.py`, `test_offline_guard.py`), and the component tables omit `exercises/spike_sdk.py`. | Add the two cases to T013 and bring the plan tables in line. |
| F-16 | Underspecification | Low | tasks T017, T020 | The 413 response is created in `limits.py` before the route runs, and its `ErrorBody` needs a request id. The request id is introduced in T020. Where the id is created, and whether a 413 writes a log line (FR-009), is not stated. | State in plan that the request id is created in the outermost layer and that every outcome, 413 included, writes one log line. |
| F-17 | Ambiguity | Low | spec header and Clarifications; plan.md header and Prompt comparison; task T007 | Wording that is stale or can be read two ways: spec.md still says `status: draft`; the spec lists SC-009 among checks that need a key, though the embedding exercise needs none; the plan header cites "D-001 to D-004" while D-005 and D-006 are in force; T007 says validators reject "an unknown severity" while `unknown` is a valid enum value; the prompt comparison does not say whether the repair attempt is used when scoring the schema-valid rate. | Correct the wording when the phases are reopened. |

## The six passes

1. **Duplication.** No finding. The body limit, the error codes and the log keys each appear in plan.md,
   data-model.md and openapi.yaml with the same values.
2. **Ambiguity.** F-10, F-17. No TODO or placeholder text in any artefact, and no `[NEEDS CLARIFICATION]` marker.
3. **Underspecification.** F-02, F-03, F-04, F-06, F-11, F-13, F-16.
4. **Invariants and constraints.** F-08 only. Checked against `.claude/rules/`: no secret in any artefact;
   `.env` is gitignored and `.env.example` is kept (`.gitignore`); `actions/checkout@v4` and a SHA-pinned uv
   action (T003 tests for a 40-character SHA); no `continue-on-error`; `permissions: contents: read`; lockfile
   committed and `--locked` installs; no cloud resource, so the Azure rules do not apply; every task has a
   `{tier/effort}` suffix; no task commits without the user asking.
5. **Coverage.** F-15. Every FR-001 to FR-016 has at least one task, every task names at least one FR, and
   every SC-001 to SC-013 has a task that produces its evidence.
6. **Inconsistency.** F-01, F-05, F-07, F-09, F-12, F-14.

### Requirement coverage

| Requirement | Tasks |
|---|---|
| FR-001 | T001, T002, T036 |
| FR-002 | T010, T011 |
| FR-003 | T007, T013, T020, T021, T022 |
| FR-004 | T008, T012, T016 |
| FR-005 | T013, T017 |
| FR-006 | T002, T006, T008, T013, T020 |
| FR-007 | T004, T005, T009, T015, T019 |
| FR-008 | T008, T014, T015, T019, T020 |
| FR-009 | T014, T018, T020 |
| FR-010 | T024, T037 |
| FR-011 | T025, T037 |
| FR-012 | T027, T037 |
| FR-013 | T029, T030, T037 |
| FR-014 | T032, T033, T037 |
| FR-015 | T023, T026, T028, T031, T034, T035 |
| FR-016 | T003, T038 |

## The three points the handoff asked to check

- **T004 as the live spike.** Its place is consistent across plan.md, research.md (AV-01, AV-02) and
  tasks.md, and T019 waits for it. Two small gaps: F-12.
- **US2 tests before code.** T012 to T015 come before T016 to T020, and each states which task makes it pass.
  This matches the tests-first rule. The partial selectors in T017 and T018 are F-10.
- **`tests/test_exercises.py`.** T022, T024, T027, T030 and T033 all extend it and none is marked `[P]`.
  That is correct. The file is also where F-01 shows up.

## Open decisions for the user (not settled here)

- Cost ceiling: the estimate of USD 0.86 to 1.02 straddles USD 1.00 (plan risk R1). F-03 and F-11 both bear on it.
- Whether a Claude API key is available (R6), and 30-day data retention for `claude-opus-5-6` (R4).
- F-05: whether SC-010 and A-006 stay as written once the baseline prompt is fixed.
