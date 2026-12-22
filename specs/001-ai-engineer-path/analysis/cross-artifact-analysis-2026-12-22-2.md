# Cross-artifact analysis: Foundations (second pass)

> seq: 001 · ai-engineer-path · 2026-12-22 · run analyze-001-20261222-2 · fresh session (picked up from H-003)

Inputs read: spec.md, research.md, plan.md, data-model.md, contracts/openapi.yaml,
contracts/advisory-extraction.schema.json, tasks.md, the first report
(`cross-artifact-analysis-2026-12-22.md`), `.claude/rules/*.md`, CLAUDE.md, and the current Makefile,
`.gitignore` and `secrets.yml`. The artefacts were not changed. Their sha256 values matched the plane before
and after the pass.

Three findings rest on tool behaviour, which was checked in a throwaway project outside the repo with
fastapi 0.168.4, starlette 1.11.2 and pytest 9.2.0 (the versions in research.md R-01). The commands and their
output are quoted under "Probe results".

## Verdict

**Fail.** Health score **76** (the gate needs 80 or more). High findings: **0**. Critical findings: **0**.

| Severity | Count | Points each | Total |
|---|---|---|---|
| Critical | 0 | −15 | 0 |
| High | 0 | −8 | 0 |
| Medium | 2 | −4 | −8 |
| Low | 16 | −1 | −16 |
| **Score** | | | **76** |

The result does not depend on how the Low findings are grouped: a pass would need 12 or fewer, and 16 are
distinct. Both Medium findings sit in plan.md, so the earliest phase at fault is **plan**. The spec.md wording
points (G-17) were left open on purpose and are the user's decision.

The revision closed 15 of the 17 findings of the first pass in full. Nothing found breaks a rule in
`.claude/rules/`. Requirement coverage is complete in both directions.

## First-pass findings, checked against the text

| Id | Now | Evidence |
|---|---|---|
| F-01 | Closed | `exercises` group holds fastembed only (plan.md Project skeleton, T001); cosine in plain Python (research R-09, T027); T027 runs `uv sync --locked` and pytest before the group is used |
| F-02 | Closed | `extract` and `complete` are named the same way in plan.md Model client, data-model.md Prompt variant, research R-13 and T009, T015, T019, T030, T033 |
| F-03 | Closed | Usage headers in openapi.yaml, data-model.md and plan.md; tested in T013, set in T020, summed in T022; `results/live_extract.json` is counted in T037 |
| F-04 | Closed | `Settings` has no `env_file` (R-07, plan.md `config.py`); T006 tests that a `.env` in the working directory is ignored |
| F-05 | Closed | D-007, research R-14, plan.md Hallucination and T030 agree; risk R2 is corrected. spec.md US5 still reads as if only the grounded prompt may decline (see G-17) |
| F-06 | Closed | `ClaudeClient` turns the `parse()` `ValidationError` into `invalid_output` (plan.md, T015, T019); `internal_error` exists in data-model.md, openapi.yaml and T008; AV-09 is checked in T004 |
| F-07 | Closed | T036 documents `ANTHROPIC_API_KEY` only and its test fails on `ant auth login` |
| F-08 | Closed, with a remainder | No task edits a hashed artefact; results go to `verification.md`. Two bookkeeping gaps remain (G-07) |
| F-09 | Closed | T003 no longer touches a shared file; T008 is not `[P]` and names T007 |
| F-10 | Closed | `test_limits.py` and `test_logging.py` run without `app.py` (T013, T014, T017, T018) |
| F-11 | Closed, with a remainder | Smallest over-limit input, sized with the free `count_tokens`. Two points remain (G-11, G-16) |
| F-12 | Closed, with a remainder | `FOUNDATIONS_FALLBACKS` defaults to off in T006; the header says only T019 waits for T004. T015 still pins the call shape first (G-10) |
| F-13 | Closed | `uv run --group exercises` in T002 and T027 |
| F-14 | Closed | T037's test only reads result files; the running service and `cost_usd` of 0 are stated |
| F-15 | Closed | The 60,001-character case and the `invalid_request` body are in T013; the plan tables list every test file and the spike |
| F-16 | Open in part | The request id and the log line are placed in the outermost middleware, but that does not hold for the 500 path (G-01) |
| F-17 | Open in part | Plan header, T007 wording and the repair rule of the comparison are fixed. The two spec.md points remain, as the handoff said (G-17) |

## Findings

| Id | Pass | Severity | Where | Finding | Suggested fix |
|---|---|---|---|---|---|
| G-01 | Invariants | Medium | plan.md Extraction endpoint, Logging, `logging.py` row; data-model.md headers and log line; tasks T014, T018, T020 | plan.md calls `RequestContextMiddleware` "the outermost layer" and says every response carries `X-Request-Id` and every outcome writes one log line. For an unexpected exception that is not true. FastAPI runs a handler registered for `Exception` in Starlette's server-error layer, which sits outside every middleware added with `add_middleware`. Probe: the 500 body was returned, but it had no `X-Request-Id` header and the middleware never saw the response. So a 500 `internal_error` gets no header and, unless the middleware catches the exception itself, no log line (FR-009). No test covers the 500 log line: `test_request_log.py` lists 200, 413, 422, 503 and 502. Also, the default `TestClient` re-raises the exception, so the 500 test in `test_errors.py` fails as written. | In plan, make `RequestContextMiddleware` catch any exception from the inner app, send the 500 `ErrorBody` itself with the header, and write the log line. Add the 500 case to `test_request_log.py`. |
| G-02 | Inconsistency | Medium | plan.md Project skeleton, Exercises; tasks T001, T022, T024, T027, T030, T033; `ci.yml` | `tests/test_exercises.py` imports from the top-level `exercises/` folder, which is not part of the installed `foundations` package. Under `uv run pytest` the repo root is not on `sys.path`. Probe: `uv run pytest` gave `ModuleNotFoundError: No module named 'exercises'`, while `uv run python -m pytest` passed. `make test`, CI and the test commands of five tasks all use `uv run pytest`, so they fail as written. plan.md says only "ruff and pytest settings" for `pyproject.toml`. | In plan and T001, set `pythonpath = ["."]` and `testpaths = ["tests"]` in the pytest settings. |
| G-03 | Underspecification | Low | plan.md Validation and the repair attempt, Security controls; tasks T012, T016, T033 | The contents of the two model calls are not pinned. (a) "The validation error added to the prompt": a Pydantic error message quotes the rejected input value, which is model output derived from the untrusted document. Putting it in the system prompt works against NFR-002. (b) Which layer wraps the document in delimiters is not said. T012 asserts it through `FakeClient`, so it cannot be inside `ClaudeClient`. Whether variant `v1` reuses the wrapper is not said either. | In plan, `extraction.py` wraps the document, the repair feedback lists field paths and error types only, and `prompt_compare` reuses the wrapper. |
| G-04 | Inconsistency | Low | tasks T016, T033; plan.md Prompt comparison | T016 adds a `repair` flag to the extraction service "so the prompt comparison can score the first reply only". T033 calls `ModelClient.extract` directly and never uses the flag. plan.md does not mention the flag. | Choose one path in plan and name it in both tasks. |
| G-05 | Inconsistency | Low | contracts/openapi.yaml; data-model.md; task T020 | (a) data-model.md says `X-Request-Id` is on every response, errors included. openapi.yaml lists it under 200 only. (b) T020 compares `/openapi.json` with the contract by eye; no command checks it. Probe: the generated document lists no response headers and gives 422 FastAPI's default `HTTPValidationError` schema, so the two differ until the route declares its responses. | Add the header to the error responses in openapi.yaml, and give T020 a contract test. |
| G-06 | Underspecification | Low | data-model.md Question set; tasks T029, T031 | T029 checks by script that the removed fact does not occur in the context, and T031 judges whether training recall explains an unsupported answer. Both need the removed fact, and the question row has no field for it. | Add a `removed_fact` field. |
| G-07 | Inconsistency | Low | plan.md Project skeleton (`verification.md` row); tasks T001, T003, T038 | plan.md says `verification.md` holds the pinned action SHA; T003 records it in a comment in `ci.yml`. AV-04 was settled in research.md, so no task writes under its heading, and T038's check that every AV has a result finds a gap. | Record the SHA in `ci.yml` only; T001 writes AV-04 as settled, with its source. |
| G-08 | Ambiguity | Low | tasks T004, T007 | Two test commands that cannot fail when they should. T004: `grep -c` exits 0 on one match, though three verdicts are needed. T007: `git diff --exit-code specs/.../contracts/` reports nothing while `specs/` is untracked, which it is now. | Count to 3 in T004; compare the sha256 of the schema file in T007. |
| G-09 | Underspecification | Low | plan.md Logging; data-model.md; tasks T016, T017, T018, T020 | T017 and T018 are `[P]` and "share only the state keys", but no artefact names the keys. The failure paths are not covered either: when a typed error is raised after one or two billed calls, nothing says how the token counts and the attempt count reach the log line. T017 and T018 are independent only once the keys are fixed. | Add a request-state table to data-model.md, and say that a service error carries usage and attempts. |
| G-10 | Inconsistency | Low | tasks header, T004, T015, T019 | T015 asserts the call shape (effort `low` with `output_format`) before T004 has confirmed it, and the header says only T019 waits for T004. The fallback branch that T019 adds when AV-02 held has no test. | T019 revises the T015 assertions if AV-01 did not hold, and adds the fallback test if AV-02 held. Say so in the header. |
| G-11 | Inconsistency | Low | plan.md Risks R5; tasks T025, T037 | R5 says the over-limit request "is sent once". T025 sends it, and T037 runs `make live` again, which sends it a second time. If AV-03 fails, each one costs over USD 4. | State "once per run" and name both runs in R5 and T037. |
| G-12 | Underspecification | Low | plan.md Data; data-model.md Labelled set; tasks T021, T032 | T021 writes "one text file per advisory" without saying which OSV fields go into it. Severity, version ranges and the fix version are structured fields and are often absent from the prose. T032 takes labels from the structured record, so a label can name a value the text never states, and field accuracy then measures the data, not the prompt. The structured record is not kept, so the labels cannot be re-derived. | Fix a text template in plan, keep the OSV record beside the text, and label only what the text states. |
| G-13 | Underspecification | Low | plan.md Project skeleton; research R-01, AV-05; task T022 | (a) `live_extract` "validates each body against" the JSON Schema file, but no JSON Schema validator is a dependency. (b) Probe: starlette 1.11.2 warns "Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead". The `dev` group lists `httpx`. | Validate with the `AdvisoryExtraction` model, which a test keeps equal to the contract. Use `httpx2` in the `dev` group and restate AV-05. |
| G-14 | Underspecification | Low | plan.md Exercises, Risks R3; tasks T030, T033 | R3 expects refusals on advisory text, and `ClaudeClient` raises `ModelRefused`. Neither exercise says how a refused item, or an upstream error part-way through, is scored. | State the rule for each exercise in plan. |
| G-15 | Inconsistency | Low | data-model.md Result file; tasks T022, T030, T033 | The result file has one `variant` and one flat `metrics` object, but the hallucination and comparison files each hold two sets of metrics. T022 pins the shape in a test before those exercises exist. | Say that `metrics` is keyed by prompt or variant id in those two files. |
| G-16 | Underspecification | Low | research R-08, Assumptions; task T025 | The exercise sizes the over-limit input with `count_tokens`. Whether `count_tokens` returns a count for an input above the context window is not cited and is not listed as an assumption. | Add AV-10, with a fallback that sizes from a smaller sample. |
| G-17 | Ambiguity | Low | spec.md header, US5, Clarifications | Carried over from F-17 and left open on purpose: the header says `status: draft`; the Clarifications list SC-009 among the checks that need a key. New: US5 says "a grounded prompt that permits 'not in the context'", which reads as if the baseline may not decline. D-007 gives both prompts the same reply. | The user's decision: reopen clarify to correct the three wordings, or leave them, with D-007 as the record. |
| G-18 | Ambiguity | Low | plan.md Exercises; task T037 | T037's objective says "replace the cost estimate in research.md R-12", which reads as an edit to a hashed file, though its plan writes to `verification.md`. plan.md says "every script builds its SDK client from `Settings`", but `embeddings.py` and `live_extract.py` build none. | Correct both sentences. |

## Probe results

Run in a scratch project (`pyproject.toml` with fastapi, pydantic; `dev` group pytest, ruff, httpx; src layout).

- `uv run pytest -q` with a test that does `import exercises._common` → `ModuleNotFoundError: No module named
  'exercises'`. `uv run python -m pytest -q tests/test_imp.py` → `1 passed`. (G-02)
- A pure ASGI middleware added with `add_middleware`, plus `@app.exception_handler(Exception)`, and a route
  that raises `RuntimeError`:
  - default `TestClient` → the `RuntimeError` is re-raised in the test;
  - `TestClient(raise_server_exceptions=False)` → `STATUS 500 BODY {'code': 'internal_error', 'rid': 'rid-1'}
    HDR None MIDDLEWARE_SAW []`. The handler can read the request id from the scope state, but the middleware
    neither sees the response nor adds its header. (G-01)
- State set by the middleware in `scope["state"]` is visible to the route as `request.state`; malformed JSON
  gives 422. Both are as the plan assumes.
- `app.openapi()` → `'200': ([], …)`, `'422': ([], … "#/components/schemas/HTTPValidationError")`: no response
  headers, default 422 schema. (G-05)
- `uv run python -c "import pytest, ruff"` succeeds, so T001's test command is sound.
- Importing `fastapi.testclient` → `StarletteDeprecationWarning: Using httpx with starlette.testclient is
  deprecated; install httpx2 instead.` PyPI (2026-12-22): httpx2 2.18.1, `>=3.11`, BSD-3-Clause. (G-13)

## The six passes

1. **Duplication.** No finding. The body limit (65,536 bytes), the document limit (60,000 characters), the nine
   error codes with their statuses, and the seven log keys carry the same values in plan.md, data-model.md,
   openapi.yaml and T008, T013, T014.
2. **Ambiguity.** G-08, G-17, G-18. No TODO or placeholder text and no `[NEEDS CLARIFICATION]` marker.
3. **Underspecification.** G-03, G-06, G-09, G-12, G-13, G-14, G-16.
4. **Invariants and constraints.** G-01. Checked against `.claude/rules/`: no secret in any artefact; the key
   lives only in a gitignored `.env`, and `.env.example` holds placeholders; `actions/checkout@v4` and a
   SHA-pinned uv action (T003 tests for 40 hex characters); `permissions: contents: read`; no
   `continue-on-error`; lockfile committed and `--locked` installs; local bind only; no cloud resource, so the
   Azure rules do not apply; every task has a `{tier/effort}` suffix; no task commits without the user asking;
   no task edits a hashed artefact.
5. **Coverage.** No finding. Every FR-001 to FR-016 has a task, every task names an FR, and every SC-001 to
   SC-013 has a task that produces its evidence. The table of the first report still holds, with FR-012,
   FR-013 and FR-014 also covered by T037.
6. **Inconsistency.** G-02, G-04, G-05, G-07, G-10, G-11, G-15.

## The four points the handoff asked to check

- **Two-method `ModelClient`.** Consistent across plan.md, data-model.md, research R-13 and T009, T015, T019,
  T030, T033. What remains is the content of the calls (G-03), the unused `repair` flag (G-04) and how a
  refusal is scored in the exercises (G-14).
- **`logging.py` (T018) and `limits.py` (T017).** Neither imports the other, each has a unit test that runs
  without `app.py`, and they touch different files, so `[P]` holds for the files. They are independent in
  behaviour only once the state keys are named (G-09). The 500 path is the real gap (G-01).
- **Usage headers.** openapi.yaml, data-model.md, plan.md, T013, T020 and T022 agree on the three names and on
  200 only. `X-Request-Id` on error responses is missing from the contract (G-05).
- **No task edits a hashed artefact.** True for all 38 tasks. T037's objective is worded as if it did (G-18).

## Open decisions for the user (not settled here)

- G-17: whether to reopen clarify for the three spec.md wordings.
- Unchanged from the handoff: the USD 1.00 ceiling against the USD 0.86 to 1.02 estimate, decided when T037
  measures the total (D-004); AV-03 stays an assumption.
