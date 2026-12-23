# Cross-artifact analysis: Foundations (third pass)

> seq: 001 · ai-engineer-path · 2026-12-22 · run analyze-001-20261222-3 · fresh session (picked up from H-004)

Inputs read: spec.md, research.md, plan.md, data-model.md, contracts/openapi.yaml,
contracts/advisory-extraction.schema.json, tasks.md, both earlier reports, `.claude/rules/*.md`, CLAUDE.md,
and the current Makefile, `.gitignore` and `secrets.yml`. The artefacts were not changed. `stf_verify` reported
no lifecycle drift before the pass, and the schema file still has sha256 `a04bf18d…`.

The design points of D-010 that rest on tool behaviour were checked again in a new scratch project outside
the repo (fastapi 0.168.4, starlette 1.11.2, pytest 9.2.0, httpx2 2.18.1). The output is quoted under
"Probe results".

## Verdict

**Pass.** Health score **88** (the gate needs 80 or more). High findings: **0**. Critical findings: **0**.

| Severity | Count | Points each | Total |
|---|---|---|---|
| Critical | 0 | −15 | 0 |
| High | 0 | −8 | 0 |
| Medium | 0 | −4 | 0 |
| Low | 12 | −1 | −12 |
| **Score** | | | **88** |

No finding makes a task fail as written or breaks a rule in `.claude/rules/`. Each of the 12 is a point where
an implementer has to choose something the artefacts do not state, or a check that is weaker than it reads.
They are listed so the task that meets each one can settle it and say so in its outcome. Requirement coverage
is complete in both directions.

## Second-pass findings, checked against the text

| Id | Now | Evidence |
|---|---|---|
| G-01 | Closed | plan.md (`logging.py` row, Extraction endpoint, Logging) and data-model.md (`internal_error` row, Request state) say the middleware catches the exception and sends the 500, and the app registers no `Exception` handler. T014 tests the 500 through the default `TestClient` and its log line; T018 implements it; T020 registers no handler. The probe confirms the behaviour |
| G-02 | Closed | `pythonpath = ["."]` and `testpaths = ["tests"]` in plan.md Project skeleton, research R-11 and T001, whose test greps for it. Probe: `uv run pytest` imports `exercises._common` |
| G-03 | Closed | `wrap_document()` in `extraction.py` only; repair feedback holds field paths and error types (plan.md, T012, T016); `v1` reuses the wrapper (T033) |
| G-04 | Closed | `extract(document, client, repair=True)` in plan.md; T033 runs `v2` through `extraction.extract(..., repair=False)`. One sentence of data-model.md still names the inner call (H-10) |
| G-05 | Closed | openapi.yaml lists `X-Request-Id` on every response of both paths; `tests/test_openapi_contract.py` is in plan.md and T013, and T020 fixes the code when it fails |
| G-06 | Closed | `removed_fact` in data-model.md, plan.md Data and T029, whose test asserts it is not in the context |
| G-07 | Closed | The SHA is recorded in `ci.yml` only; T001 writes AV-04 and AV-05 as settled. Every AV-01 to AV-10 has a task that writes its result |
| G-08 | Closed, with a remainder | T007 compares the sha256. T004 counts to 3, but the count can be met from another task's line (H-06) |
| G-09 | Closed, with a remainder | data-model.md has the Request state table and T017, T018, T020 name it. The log line's `model` has no source (H-02), and what a client error carries is not complete (H-03) |
| G-10 | Closed | Tasks header, plan.md Model client and T019 state who revises the T015 assertions and who adds the fallback test |
| G-11 | Closed | "once per run", and both runs are named in plan.md R5, T025 and T037 |
| G-12 | Closed, with a remainder | Template in research R-10; OSV records kept; labels only for stated values (plan.md Data, data-model.md, T021, T032). Two points remain (H-08, H-09) |
| G-13 | Closed | `live_extract` validates with the `AdvisoryExtraction` model; `httpx2` and `pyyaml` are in the `dev` group; AV-05 is settled. Probe: `import httpx2` works |
| G-14 | Closed | Refusal and error rules for both exercises in plan.md, T030 and T033 |
| G-15 | Closed | `metrics` keyed by prompt or variant id in data-model.md, T022, T030 and T033 |
| G-16 | Closed | AV-10 in research.md, with the fallback in R-08, plan.md and T025 |
| G-17 | Open, as intended | spec.md is unchanged (H-01) |
| G-18 | Closed, with a remainder | T037's objective and the plan.md sentence are corrected. The same sentence is still in research R-07 (H-10) |

## Findings

| Id | Pass | Severity | Where | Finding | Suggested handling |
|---|---|---|---|---|---|
| H-01 | Ambiguity | Low | spec.md header, US5, Clarifications | G-17 carried over, left open on purpose. The header says `status: draft`; the Clarifications list SC-009 among the checks that need a key, though the embedding exercise needs none; US5 reads as if only the grounded prompt may decline, while D-007 gives both prompts the same reply. | The user's decision: reopen clarify to correct the wording, or leave it with D-007 as the record. |
| H-02 | Underspecification | Low | plan.md Logging; data-model.md Request log line, Request state; T018, T020 | The log line holds `model`, "model id from settings". `RequestContextMiddleware` reads four keys from the request state, and `model` is not one of them. A 413 never reaches the route, so the route cannot supply it. No artefact says how the middleware gets the value. | T018 takes the model id as a constructor argument, and T020 passes it when it adds the middleware. Say so in both outcomes. |
| H-03 | Underspecification | Low | plan.md Validation and the repair attempt, Model client; data-model.md Error body; T012, T016, T019, T030, T033 | A typed error "carries the token totals and the attempt count of the calls made so far". Two things are not said: whether the call that raised is counted in `attempts` (a refusal or timeout on the first call: 0 or 1), and whether `ClaudeClient` puts the usage of a refusal, a billed HTTP 200, on `ModelRefused`. The exercises that call `complete` directly lose the cost of a refused item if it does not. | T012 pins it: the failing call counts as an attempt, and `ModelRefused` carries the usage of the refused reply. T015 and T019 follow. |
| H-04 | Underspecification | Low | plan.md Validation and the repair attempt, Prompt comparison; T016, T033 | `validate_reply()` is used by `extract()` on a `ModelReply` and by `prompt_compare` on JSON parsed from `v1` text. Its input type is not stated, nor whether the stop-reason checks are inside it. | T016 fixes the signature (the parsed value in, the object out or a validation failure; stop-reason checks in `extract`) and records it for T033. |
| H-05 | Inconsistency | Low | data-model.md Error body; plan.md Security controls | `ErrorBody` is "returned for every non-2xx response the service creates". The framework's own 404 and 405 are not covered. Probe: `GET /v1/extract` returns 405 `{"detail": "Method Not Allowed"}`. The header is present and the body leaks nothing, so this is a wording gap, not a leak. | Leave the framework's 404 and 405 as they are and say so in the service note, or add a handler in T020. |
| H-06 | Ambiguity | Low | T004, T023, T028, T031, T034 | Test commands that can pass when they should not. T004 needs 3 verdict lines, but T001 writes AV-07 into the same file, and if that line starts with "held" two spike verdicts are enough. T023, T028, T031 and T034 use `grep -c`, which exits 0 on one heading; T026 uses the strict `-eq 4` form. T035 later checks all six notes in pytest. | T001 writes AV-07 in another form (for example "confirmed:"). The note tasks compare the count with 4, as T026 does. |
| H-07 | Invariants | Low | T038; tasks header | The final gate checks secrets with `make gitleaks`, which scans git history, and `git diff main`, which shows tracked files. The header says no task commits unless the user asks. If T038 runs before the work is committed, both checks see nothing new. The pre-commit hook and `secrets.yml` still scan at commit and push, so no rule is broken. | T038 runs after the user has asked for the commit, or it also scans the working tree and says which it did. |
| H-08 | Underspecification | Low | research R-10, AV-06; T021 | The template renders severity, package and ecosystem. AV-06 names only `aliases`, `summary`, `details` and `affected[].ranges[].events`. Which OSV fields hold severity and the package name is neither cited nor an assumption. | T021 records the fields it found for severity and package under AV-06. |
| H-09 | Underspecification | Low | data-model.md Extraction result, Labelled set; T021, T032 | `product` and `fix_version` are single values. An advisory with several affected packages or several ranges with different fixed versions has no single right label, and "first fixed version" does not settle it. Field accuracy then measures a labelling convention. | T021 prefers advisories with one package and one fixed version, and T032 writes the rule it used for the rest in the labelled-set note. |
| H-10 | Inconsistency | Low | research R-07; plan.md Exercises; data-model.md Prompt variant; T004 | Wording that the revision left behind. R-07 still says "Every exercise builds its SDK client from the same `Settings`", which G-18 corrected in plan.md. plan.md says every script that calls the Claude API builds its client from `Settings`, but the T004 spike runs before `Settings` exists and reads the key from the environment. data-model.md says `v2` "goes through `ModelClient.extract`", while plan.md and T033 name `extraction.extract(..., repair=False)`. | No effect on the code. Correct them if plan is ever reopened. |
| H-11 | Ambiguity | Low | plan.md Tokens and context window, Risks R5; T025 | The over-limit input is "the smallest that exceeds the limit" and also "the size is a setting". A computed size and a setting are two different things, and the setting is not named in T006 or `.env.example`. | T025 treats the setting as an optional override and names it in its outcome. |
| H-12 | Underspecification | Low | plan.md `fake.py` row; T009, T012 | T012 asserts what `FakeClient` received: the wrapped document, and a second call that holds no marker value. T009 gives `FakeClient` scripted replies and a call counter only. T012 is a test-only `[P]` task and does not own `fake.py`. | T009 records the arguments of every call. |

## Probe results

Scratch project (`pyproject.toml` with fastapi, pydantic; `dev` group pytest, ruff, httpx2, pyyaml; src layout;
`pythonpath = ["."]`, `testpaths = ["tests"]`), a pure ASGI middleware added with `add_middleware` that sets
`scope["state"]["request_id"]`, adds the header, catches any exception and sends the 500 itself; no handler
for `Exception`; a handler for `RequestValidationError`; routes with declared responses.

- `uv run python -c "import pytest, ruff, httpx2, yaml"` succeeds: fastapi 0.168.4, starlette 1.11.2,
  pytest 9.2.0, httpx2 2.18.1. T001's test command is sound.
- `uv run pytest -q` with a test that does `import exercises._common` → `1 passed`. (G-02)
- Route raises `RuntimeError`, default `TestClient` → `500 {'error': {'code': 'internal_error', …,
  'request_id': 'rid-1'}}`, header `x-request-id: rid-1`, nothing re-raised, and the middleware saw the outcome
  `internal_error`. (G-01, T014)
- Malformed JSON → 422 from the `RequestValidationError` handler, with the header, and the middleware read
  `outcome = invalid_request` that the handler set through `request.state`. (G-09)
- `GET /v1/extract` → `405 {'detail': 'Method Not Allowed'}` with the header; `GET /nope` → `404 {'detail':
  'Not Found'}`. (H-05)
- `app.openapi()` with declared responses → `/healthz get {'200': ['X-Request-Id']}`; `/v1/extract post`
  lists the header names per status, 422 refers to `ErrorBody` and not to `HTTPValidationError`, and the
  `code` enum is in the generated schema. So the contract test in T013 can be met. (G-05)

## The six passes

1. **Duplication.** No finding. The body limit (65,536 bytes), the document limit (60,000 characters), the
   nine error codes with their statuses, the seven log keys, the four response headers and the four state
   keys carry the same values in plan.md, data-model.md, openapi.yaml and T008, T013, T014, T017, T018, T020.
2. **Ambiguity.** H-01, H-06, H-11. No TODO or placeholder text and no `[NEEDS CLARIFICATION]` marker.
3. **Underspecification.** H-02, H-03, H-04, H-08, H-09, H-12.
4. **Invariants and constraints.** H-07. Checked against `.claude/rules/`: no secret in any artefact; the key
   lives only in a gitignored `.env`, `.env.example` holds placeholders, and `Settings` read the environment
   only; `actions/checkout@v4` and a SHA-pinned uv action (T003 tests for 40 hex characters);
   `permissions: contents: read`; no `continue-on-error`; lockfile committed and `--locked` installs; local
   bind only; no cloud resource, so the Azure rules do not apply; every task has a `{tier/effort}` suffix; no
   task commits without the user asking; no task edits a hashed artefact.
5. **Coverage.** No finding. Every FR-001 to FR-016 has a task, every task names an FR, and every SC-001 to
   SC-013 has a task that produces its evidence.
6. **Inconsistency.** H-05, H-10.

## The points the handoff asked to check

- **The 500 path.** Consistent across plan.md, data-model.md, research R-15 and T014, T018, T020, and
  confirmed by the probe. The middleware's own behaviour is first tested through the app (T014's
  `test_request_log.py` and `test_errors.py`, which pass after T020); T018's own command covers `log_request()`.
- **Request-state keys.** The four keys and who sets and reads them agree between data-model.md and T017,
  T018, T020. The `model` value of the log line is outside the table (H-02).
- **`extract(document, client, repair=True)`, `wrap_document()`, `validate_reply()`.** Named the same way in
  plan.md and T012, T016, T033. What remains is the input type of `validate_reply()` (H-04), the attempt and
  usage rule for a client error (H-03) and what `FakeClient` records (H-12).
- **The contract test.** T013 compares paths, methods, status codes, header names and the `code` list, and
  openapi.yaml lists each of them. The probe shows FastAPI can generate a matching document.
- **The advisory template and `data/advisories/osv/`.** research R-10, plan.md Data, data-model.md and T021,
  T029, T032 agree. H-08 and H-09 remain.
- **Task size.** T012, T016, T018 and T020 each change one file for one behaviour, so each is still one
  task. Their lines are long because they carry the rules that the second pass found missing.

## Open decisions for the user (not settled here)

- D-010 was written by the earlier analyze session without a ruling. This pass found its design sound and
  consistent, but it is still the user's to accept. An objection to a point of it means reopening plan.
- H-01 (G-17): whether to reopen clarify for the three spec.md wordings.
- Unchanged: the USD 1.00 ceiling against the USD 0.86 to 1.02 estimate, decided when T037 measures the
  total (D-004); AV-03 stays an assumption.
