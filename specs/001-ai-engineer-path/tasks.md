# Tasks: Foundations

> seq: 001 · ai-engineer-path · 2026-12-22 · revised after both analyze passes of 2026-12-22 · inputs: spec.md, plan.md, research.md, data-model.md, contracts/, analysis/cross-artifact-analysis-2026-12-22.md, analysis/cross-artifact-analysis-2026-12-22-2.md

Notes for every task:
- Live tasks need `ANTHROPIC_API_KEY` in a gitignored `.env`, loaded with `uv run --env-file .env`: T004, T022, T024, T025, T030, T033, T037. T027 is run by hand too but needs only the `exercises` dependency group and no key. The user confirmed a key with 30-day data retention is available (D-008). If a live call is rejected, the task stops and reports it; it is not marked done.
- Only T019 waits for the result of T004. Every other task before T022 is offline and can proceed without a key. T015 writes the ClaudeClient tests from the planned call shape; T019 revises them where T004 showed otherwise.
- Results of assumption checks (AV-01 to AV-10) are written to specs/001-ai-engineer-path/verification.md. No task edits research.md, plan.md, data-model.md or the files under contracts/.
- A task that closes with a note writes the four headings: Result, What went wrong, How it was found, What the fix changed.
- No task commits or opens a pull request unless the user asks.

## Phase 1: Setup

- [X] T001 Create the Python project skeleton in pyproject.toml, uv.lock and .python-version (FR-001) {sonnet/medium}
  - objective: give the repo one pinned, installable Python 3.12 project so every later task has a place to put code
  - plan: write pyproject.toml (`requires-python = ">=3.12"`, runtime deps fastapi, uvicorn, pydantic, pydantic-settings, anthropic; group `dev` with pytest, ruff, httpx2, pyyaml; group `exercises` with fastembed only; ruff settings; pytest settings `pythonpath = ["."]` and `testpaths = ["tests"]`, so tests can import the top-level exercises/ folder; src layout for package `foundations`); write .python-version `3.12`; create src/foundations/__init__.py with `__version__`; run `uv lock`; create specs/001-ai-engineer-path/verification.md with one heading per assumption AV-01 to AV-10; record AV-07 (the `dev` group installs by default) from the `uv sync` output; write AV-04 and AV-05 as settled, each with its source in research.md (R-08, R-15)
  - tests: `uv sync --locked && uv run python -c "import foundations; print(foundations.__version__)" && uv run python -c "import pytest, ruff, httpx2, yaml" && grep -q "pythonpath" pyproject.toml && test -f specs/001-ai-engineer-path/verification.md`
- [X] T002 Add install, test, lint, run and live targets in Makefile and placeholders in .env.example (FR-001, FR-006) {sonnet/medium}
  - objective: provide the single documented install command and test command, and a committed example of the environment the service reads
  - plan: add targets `install` (`uv sync --locked`), `test` (`uv run pytest`), `lint` (`uv run ruff check .` and `uv run ruff format --check .`), `run` (`uv run --env-file .env uvicorn` on 127.0.0.1:8000, leaving out `--env-file` when no .env exists so the service starts without a credential), `live` (each exercise with `uv run --env-file .env python -m exercises.<name>`, the embedding exercise with `uv run --group exercises`, then live_extract; a comment states that the service must be running); keep `setup` and `gitleaks` unchanged; write .env.example with `ANTHROPIC_API_KEY=` and `FOUNDATIONS_MODEL=claude-opus-5-6` plus the limit settings, placeholders only; leave .gitignore alone, because `results/` is committed
  - tests: `make install && make lint && git check-ignore -q .env && ! git check-ignore -q .env.example && ! git check-ignore -q results/x.json`
- [X] T003 [P] Add the lint and test workflow in .github/workflows/ci.yml (FR-016) {sonnet/medium}
  - objective: run lint and the offline tests on every pull request beside the existing secrets workflow
  - plan: write ci.yml with triggers pull_request and push to main, `permissions: contents: read`, `actions/checkout@v4`, the uv setup action pinned to a full commit SHA (resolve the SHA of its current release with `gh api` or `git ls-remote`, and record the action, its tag and the SHA in a comment on the line above the `uses:` line), then `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`; no `continue-on-error`; no secrets; leave secrets.yml unchanged
  - tests: `! grep -rn "continue-on-error" .github/ && grep -Eq "uses: [^@]+@[0-9a-f]{40}" .github/workflows/ci.yml && git diff --exit-code .github/workflows/secrets.yml`

## Phase 2: Foundational

- [X] T004 Run the live SDK spike in exercises/spike_sdk.py and record AV-01, AV-02 and AV-09 in specs/001-ai-engineer-path/verification.md (FR-007) {sonnet/high}
  - objective: confirm, before ClaudeClient is written, that `messages.parse` accepts effort `low` with `output_format`, whether server-side fallback can be combined with `parse`, and how `max_tokens` relates to thinking
  - plan: write a script that reads the key from the environment, calls `client.messages.parse(model="claude-opus-5-6", max_tokens=16000, output_config={"effort": "low"}, output_format=<small Pydantic model>)` once, then tries `client.beta.messages.parse` with `betas=["server-side-fallback-2026-07-01"]` and `fallbacks="default"`; print stop_reason, usage and the exception type of any failure, never the key; write the printed output under AV-01, AV-02 and AV-09 in verification.md, with a one-line verdict each that starts the line (held or did not hold); if the call returns HTTP 400 for data retention or 401 for the key, record it and stop for the user, since D-008 says both are in place
  - tests: `uv run --env-file .env python -m exercises.spike_sdk && test $(grep -c -E "^(held|did not hold)" specs/001-ai-engineer-path/verification.md) -ge 3`
- [X] T005 Add the offline test fixture in tests/conftest.py (FR-007) {sonnet/medium}
  - objective: make every test prove NFR-005 by removing the credential and failing on any socket use
  - plan: write an autouse fixture that deletes `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` from the environment and patches `socket.socket.connect` to raise; add tests/test_offline_guard.py asserting that a connect attempt fails and both variables are absent
  - tests: `uv run pytest tests/test_offline_guard.py`
- [X] T006 [P] Implement Settings in src/foundations/config.py with tests in tests/test_config.py (FR-006) {sonnet/medium}
  - objective: read the credential, model name and limits from the process environment only, and allow the service to start with no credential
  - plan: write the tests first (defaults load with no key; key is a `SecretStr` whose repr hides the value; `FOUNDATIONS_MODEL`, timeout, retries, `FOUNDATIONS_MAX_BODY_BYTES`, `FOUNDATIONS_MAX_TOKENS` with default 16000, effort and `FOUNDATIONS_FALLBACKS` with default off are read from the environment; a .env file written into a temporary working directory is ignored); then implement `Settings` with pydantic-settings and no `env_file`
  - tests: `uv run pytest tests/test_config.py`
- [X] T007 [P] Implement ExtractRequest, AdvisoryExtraction and ErrorBody in src/foundations/schemas.py with tests/test_schema_contract.py (FR-003) {sonnet/medium}
  - objective: fix the published schema in code and keep it equal to the committed contract
  - plan: write the contract test first (the JSON Schema generated from `AdvisoryExtraction` equals specs/001-ai-engineer-path/contracts/advisory-extraction.schema.json in field names, types, enum values, the required list and additionalProperties, ignoring `$schema`, `$comment`, `title` and `description`; validators reject a lower-case or malformed CVE id, an empty product, a severity outside the five enum values, and extra keys; the value `unknown` is accepted as a severity); implement the models per data-model.md; do not edit the contract file: if the two differ, fix the model, or stop and report the difference
  - tests: `uv run pytest tests/test_schema_contract.py && echo "a04bf18d3f1070663519077bdddb50b8fe0289d90d50d31f5f41d3e3e1452336  specs/001-ai-engineer-path/contracts/advisory-extraction.schema.json" | sha256sum -c -`
- [X] T008 Implement typed service errors and their HTTP mapping in src/foundations/errors.py with tests/test_error_types.py (FR-004, FR-006, FR-008) {sonnet/medium}
  - objective: give every failure one typed error with a fixed code, message and status so no SDK text reaches a caller
  - plan: after T007, because it uses `ErrorBody`; write tests first for each error's status and code (`not_configured` 503, `schema_validation_failed` 502, `model_refused` 422, `upstream_error` 502, `upstream_rejected` 502 as its own class `UpstreamRejected`, `upstream_timeout` 504, `payload_too_large` 413, `invalid_request` 422, `internal_error` 500); test that each error can carry `input_tokens`, `output_tokens` and `attempts`, default 0; implement the error classes and a function that builds an `ErrorBody` from a code and a request id
  - tests: `uv run pytest tests/test_error_types.py`
- [X] T009 Implement the ModelClient protocol in src/foundations/llm/base.py and FakeClient in src/foundations/llm/fake.py with tests/test_fake_client.py (FR-007) {sonnet/medium}
  - objective: define the one interface the service and the exercises call, and the fake that lets every test run offline
  - plan: write tests first (FakeClient returns scripted replies in order for `extract` and for `complete`, raises a scripted error, counts calls); implement `ModelClient.extract(system, document, schema) -> ModelReply` and `ModelClient.complete(system, user) -> ModelReply`, `ModelReply` (`parsed` or None, `text` or None, `stop_reason`, `Usage`) and `FakeClient`
  - tests: `uv run pytest tests/test_fake_client.py`

## Phase 3: US1 Run and test the service skeleton

- [X] T010 [US1] Write the health endpoint tests in tests/test_health.py (FR-002) {sonnet/medium}
  - objective: pin the health contract before the app exists
  - plan: test that `GET /healthz` returns 200 and `{"status": "ok", "version": <__version__>}` with no key set and zero FakeClient calls; the tests fail until T011
  - tests: `uv run pytest tests/test_health.py` (fails before T011, passes after)
- [X] T011 [US1] Implement create_app and GET /healthz in src/foundations/app.py (FR-002) {sonnet/medium}
  - objective: a service that starts without a credential and reports its version
  - plan: implement `create_app()` with the health route and the dependency hooks for settings and the model client; check by hand that `make run` with no .env serves `curl http://127.0.0.1:8000/healthz` (SC-002) and stop the server afterwards
  - tests: `uv run pytest tests/test_health.py`

## Phase 4: US2 Get validated structured output from a model

- [X] T012 [P] [US2] Write the validation and repair tests in tests/test_extraction.py (FR-004) {sonnet/high}
  - objective: pin the repair rule: at most two model calls, and never unvalidated output
  - plan: with FakeClient test: valid reply gives the object and one call; invalid then valid gives the object and exactly two calls; invalid twice raises `SchemaValidationFailed` and exactly two calls (SC-004); a reply with stop reason `schema_enforcement_failed`, `max_tokens` or `invalid_output`, or with `parsed` None, uses the same single repair; `repair=False` stops after one call and raises; a raised `SchemaValidationFailed`, and a typed client error that passes through, carry the token totals and the attempt count of the calls made; a document carrying an injected instruction and a `</document>` line yields only the validated shape, and FakeClient received it wrapped by `wrap_document()` with the inner closing tag escaped; a marker value in an invalid first reply does not appear anywhere in the second call, whose system prompt holds field paths and error types only
  - tests: `uv run pytest tests/test_extraction.py` (fails before T016)
- [X] T013 [P] [US2] Write the endpoint, limit and contract tests in tests/test_extract_api.py, tests/test_limits.py and tests/test_openapi_contract.py (FR-003, FR-005, FR-006) {sonnet/medium}
  - objective: pin the extraction contract and the order of checks before any model call
  - plan: in test_limits.py wrap a minimal ASGI app in `BodyLimitMiddleware` and test that an over-limit body gives 413 with a true, a missing and a false Content-Length and that the inner app is not called (it does not import app.py); in test_extract_api.py test through the app: 200 with a schema-valid body, `X-Request-Id`, `X-Input-Tokens`, `X-Output-Tokens` and `X-Model-Calls`; `GET /healthz` carries `X-Request-Id`; 503 `not_configured` with no key and zero calls; an over-limit body gives 413 and zero calls (SC-005); malformed JSON, a missing `document`, an empty one, one of 60,001 characters and extra keys each give 422 with an `ErrorBody` whose code is `invalid_request`, no echo of the input, and zero calls; in test_openapi_contract.py load specs/001-ai-engineer-path/contracts/openapi.yaml with pyyaml and assert that `create_app().openapi()` has the same paths and methods, the same status codes per operation, the same response header names per status code and the same `code` list in `ErrorBody`
  - tests: `uv run pytest tests/test_extract_api.py tests/test_limits.py tests/test_openapi_contract.py` (test_limits.py passes after T017; the other two pass after T020)
- [X] T014 [P] [US2] Write the error mapping and logging tests in tests/test_errors.py, tests/test_logging.py and tests/test_request_log.py (FR-008, FR-009) {sonnet/medium}
  - objective: pin what a caller and a log reader see on success and on failure
  - plan: in test_logging.py call `log_request()` directly and assert one JSON line with exactly `request_id`, `model`, `input_tokens`, `output_tokens`, `latency_ms`, `outcome`, `attempts` (it does not import app.py); in test_errors.py test through the app that a scripted timeout gives 504 `upstream_timeout`, a provider failure gives 502, a rejected request gives 502 `upstream_rejected`, a refusal gives 422 `model_refused`, an unexpected exception raised in the route gives 500 `internal_error` with `X-Request-Id` through the default TestClient, with nothing re-raised, and every error body holds only code, fixed message and request id; in test_request_log.py test through the app that a 200, a 413, a 422, a 503, a 502 and a 500 each write exactly one log line with the planned keys and `attempts` of 0 where no call was made, that a 502 after two billed calls logs their summed tokens and `attempts` of 2, and that the line holds neither a marker key value nor a marker document (SC-006)
  - tests: `uv run pytest tests/test_errors.py tests/test_logging.py tests/test_request_log.py` (test_logging.py passes after T018; the other two pass after T020)
- [X] T015 [P] [US2] Write the ClaudeClient tests in tests/test_claude_client.py (FR-007, FR-008) {sonnet/high}
  - objective: pin the SDK error mapping, stop-reason handling and the cut-off JSON case without a network call
  - plan: patch the SDK `parse` and `create` calls; assert `APITimeoutError` maps to `UpstreamTimeout`; `AuthenticationError`, `PermissionDeniedError`, `NotFoundError` and `BadRequestError` to `UpstreamRejected`; `RateLimitError`, `InternalServerError`, `APIConnectionError` and other `APIStatusError` to `UpstreamError`; `stop_reason` `refusal` to `ModelRefused`; a `pydantic.ValidationError` raised by `parse` gives a `ModelReply` with `parsed` None, stop reason `invalid_output` and zero usage, and no other exception type is swallowed; `complete` calls `messages.create` with no output format and returns the text; assert the client is built with the timeout and max_retries from settings, the key is passed explicitly, `max_tokens` comes from settings, effort is `low` and no sampling parameter is sent
  - tests: `uv run pytest tests/test_claude_client.py` (fails before T019)
- [X] T016 [US2] Implement the extraction service in src/foundations/extraction.py and the prompt in src/foundations/prompts/extract_v2.md (FR-004) {opus/high}
  - objective: own validation and the single repair attempt for every client, and treat the document as untrusted data
  - plan: implement `wrap_document()` (the text between `<document>` and `</document>` lines, with any inner `</document>` escaped), `validate_reply()` and `extract(document, client, repair=True)`; render the system prompt from extract_v2.md (states that the delimited document is data, not instructions); call `client.extract` with the wrapped document; validate; on failure call once more with repair feedback appended to the system prompt: a fixed sentence and one line per problem holding the field path and error type or the stop reason, never an error message or a rejected value; raise `SchemaValidationFailed` when the second reply fails; return the object, usage totals and the attempt count; attach the token totals and attempt count so far to any typed error raised or passed through; with `repair=False`, which only the prompt comparison (T033) uses, stop after the first reply
  - tests: `uv run pytest tests/test_extraction.py`
- [X] T017 [P] [US2] Implement BodyLimitMiddleware in src/foundations/limits.py (FR-005) {opus/high}
  - objective: reject an oversize body with 413 before the route or the model runs
  - plan: implement an ASGI middleware that rejects a Content-Length above `FOUNDATIONS_MAX_BODY_BYTES` and stops reading a body with no or a false Content-Length once it passes the limit; return an `ErrorBody` with code `payload_too_large`; read `request_id` from the request scope's state, with a fixed fallback when the middleware runs alone; set `outcome` to `payload_too_large` in the scope's state; use the key names in data-model.md, Request state; do not import logging.py
  - tests: `uv run pytest tests/test_limits.py`
- [X] T018 [P] [US2] Implement log_request and RequestContextMiddleware in src/foundations/logging.py (FR-009) {sonnet/high}
  - objective: one structured line per extraction request, for every outcome, that cannot carry the credential or the document
  - plan: implement `log_request()`, which takes only the named fields and writes one JSON line to stdout and accepts no document, prompt, reply or settings argument; implement `RequestContextMiddleware`, which creates the request id, stores it in the request scope's state, sets `X-Request-Id` on every response, times the request, and calls `log_request()` once for each `POST /v1/extract` from the `outcome`, `input_tokens`, `output_tokens` and `attempts` keys that the inner layers left in the state (data-model.md, Request state), counting an absent token or attempt key as 0; catch any exception from the inner app and, when the response has not started, send 500 `internal_error` as an `ErrorBody` with `X-Request-Id`, log the outcome `internal_error`, write only the exception's type name to stderr and do not re-raise; do not import limits.py
  - tests: `uv run pytest tests/test_logging.py`
- [X] T019 [P] [US2] Implement ClaudeClient in src/foundations/llm/claude.py (FR-007, FR-008) {opus/high}
  - objective: the real client: Claude API through the SDK with a timeout, bounded retry and typed errors
  - plan: after T004; build one `anthropic.Anthropic(api_key=..., timeout=..., max_retries=...)`; `extract` calls `messages.parse` in the form T004 confirmed in verification.md; `complete` calls `messages.create` with no output format; check `stop_reason` before reading content; catch `pydantic.ValidationError` from `parse` and return an `invalid_output` reply; map SDK errors most specific first; enable server-side fallback only if verification.md records that AV-02 held and `FOUNDATIONS_FALLBACKS` is on, and in that case add a test to tests/test_claude_client.py that the fallback call is made only with the setting on; if AV-01 did not hold, revise the T015 assertion on effort to the form T004 recorded, and say so in the task outcome; write no retry loop
  - tests: `uv run pytest tests/test_claude_client.py`
- [X] T020 [US2] Wire POST /v1/extract, the middlewares and the exception handlers in src/foundations/app.py (FR-003, FR-006, FR-008, FR-009) {sonnet/high}
  - objective: the extraction endpoint, with the checks in the planned order and one typed error body for every failure
  - plan: add `RequestContextMiddleware` as the outermost layer and `BodyLimitMiddleware` inside it; add the route with its declared responses (status codes and header names, as in contracts/openapi.yaml), the `not_configured` check inside the route so that a malformed body is answered first, the usage headers on a 200, and exception handlers that return `ErrorBody` for the typed errors and for `RequestValidationError` (`invalid_request`); register no handler for `Exception`, because `RequestContextMiddleware` sends the 500; each handler and the route set `outcome`, `input_tokens`, `output_tokens` and `attempts` in the request scope's state for the log line; the route depends on `ModelClient` only; when tests/test_openapi_contract.py fails, fix the code, and report to the user any difference that cannot be fixed in the code
  - tests: `uv run pytest`
- [X] T021 [US2] Collect at least 20 advisory texts in data/advisories/ with data/ATTRIBUTION.md (FR-003) {sonnet/medium}
  - objective: real, licensed sample documents for the live check and the later exercises
  - plan: take at least 20 reviewed advisories from the GitHub Advisory Database covering several ecosystems and severities; record AV-06 (OSV fields `aliases`, `summary`, `details`, `affected[].ranges[].events`) in verification.md from the fetched records; keep each fetched record as data/advisories/osv/<id>.json; render one text file per advisory, named by its id, with the fixed template in research.md R-10 (summary as title; a line each for severity, package and ecosystem, affected ranges, first patched version and CVE ids when the record holds them; then the details), using a small script kept as exercises/render_advisories.py; write ATTRIBUTION.md with source, licence CC-BY 4.0 and every id; include no personal data
  - tests: `test $(ls data/advisories/*.txt | wc -l) -ge 20 && for f in data/advisories/*.txt; do b=$(basename $f .txt); grep -q "$b" data/ATTRIBUTION.md && test -f data/advisories/osv/$b.json || exit 1; done`
- [X] T022 [US2] Implement the result writer and price table in exercises/_common.py and the live check in exercises/live_extract.py (FR-003) {sonnet/medium}
  - objective: prove SC-003, 5 of 5 live extractions valid against the published schema, record what they cost, and give all exercises one result format
  - plan: write tests first in tests/test_exercises.py for the cost calculation and the result file shape in data-model.md, including `cost_usd` of 0 when no billed call is made and a `metrics` object keyed by prompt or variant id; implement `_common.py` (result writer; price table with price, source URL and date); implement live_extract.py, which posts 5 advisories to the running service, validates each body with the `AdvisoryExtraction` model (kept equal to contracts/advisory-extraction.schema.json by tests/test_schema_contract.py), sums `X-Input-Tokens` and `X-Output-Tokens`, prints the count, the token use and the cost, and writes results/live_extract.json; start the service with `make run` in another terminal, run the script, then stop the service; a refused sample is recorded and replaced (risk R3)
  - tests: `uv run pytest tests/test_exercises.py && uv run --env-file .env python -m exercises.live_extract && test -f results/live_extract.json` (prints 5 of 5; service running)
- [X] T023 [US2] Write the service note in notes/service.md (FR-015) {sonnet/medium}
  - objective: close the service work with what was observed, not what was planned
  - plan: record the SC-003 result and its cost, the refusals seen, the failures met while building (from this spec's task outcomes), the known gap that a reply lost to cut-off JSON is logged with zero tokens (plan risk R7), and what each fix changed, under the four headings
  - tests: `grep -c -E "^## (Result|What went wrong|How it was found|What the fix changed)$" notes/service.md` (prints 4)

## Phase 5: US3 Tokens and the context window

- [X] T024 [US3] Implement the token exercise in exercises/tokens.py with samples in data/token_samples/ (FR-010) {sonnet/medium}
  - objective: show how the model reads text as tokens and what a text costs
  - plan: add at least 5 samples of different kinds (prose, code, JSON, a non-English text, an advisory); add a test in tests/test_exercises.py for the per-text cost arithmetic; implement the script with `client.messages.count_tokens` for the settings model, print the count and the cost estimate of sending each text as input, and write results/tokens.json with `usage.cost_usd` of 0, because token counting is free (research.md R-08)
  - tests: `uv run pytest tests/test_exercises.py && uv run --env-file .env python -m exercises.tokens` (prints at least 5 counts, exits 0)
- [X] T025 [US3] Implement the context-window exercise in exercises/context_window.py (FR-011) {sonnet/high}
  - objective: show an over-limit input failing and one mitigation succeeding
  - plan: read `client.models.retrieve(model).max_input_tokens`; generate text and size it with `count_tokens` so it is the smallest input above the limit; record under AV-10 in verification.md whether `count_tokens` answered for an input above the window, and if it did not, count a sample below the limit and size the input from it with a margin of 1%; send it once, catch `anthropic.BadRequestError` and print the status and error type without matching the message text; then send one chunk of 2,000 tokens that succeeds; print usage and cost; write results/context_window.json; record under AV-03 in verification.md that the failed call returned HTTP 400 and that whether it was billed cannot be read from the response; the over-limit size is a setting; report the time of the failed request to the user, so they can look at the Console usage page before T037 sends the request again (risk R5)
  - tests: `uv run --env-file .env python -m exercises.context_window` (prints one failed attempt and one successful attempt, exits 0)
- [X] T026 [US3] Write the notes in notes/tokens.md and notes/context-window.md (FR-015) {sonnet/medium}
  - objective: close both exercises with the observed results
  - plan: record the token counts and surprises per text kind, the over-limit failure as observed, the AV-03 finding, and what changed after each problem, under the four headings in each file
  - tests: `for f in notes/tokens.md notes/context-window.md; do test $(grep -c -E "^## (Result|What went wrong|How it was found|What the fix changed)$" $f) -eq 4 || exit 1; done`

## Phase 6: US4 Embeddings

- [X] T027 [US4] Implement the embedding exercise in exercises/embeddings.py with data/sentences.json (FR-012) {sonnet/medium}
  - objective: show that a local embedding model ranks related sentences first
  - plan: write data/sentences.json (10 queries, one known related sentence each, plus distractors); add a test in tests/test_exercises.py for the ranking and the pairs-ranked-first count using fixed vectors; implement cosine similarity and the ranking in plain Python with the embedder passed in as a parameter; import fastembed only inside the function that builds the `BAAI/bge-base-en-v1.5` embedder (D-012; first built with `BAAI/bge-small-en-v1.5`), so the module imports without the `exercises` group; print each ranking and the count; write results/embeddings.json with `usage.cost_usd` of 0; no hosted API and no credential
  - tests: `uv sync --locked && uv run pytest tests/test_exercises.py && uv run --group exercises python -m exercises.embeddings` (reports at least 8 of 10)
- [X] T028 [US4] Write the note in notes/embeddings.md (FR-015) {sonnet/medium}
  - objective: close the embedding exercise with the observed ranking result
  - plan: record the pairs-ranked-first count, the pairs that missed and why, model download size and time as observed, and what changed after each problem, under the four headings
  - tests: `grep -c -E "^## (Result|What went wrong|How it was found|What the fix changed)$" notes/embeddings.md` (prints 4)

## Phase 7: US5 Hallucination

- [X] T029 [US5] Write the question set in data/questions.jsonl (FR-013) {sonnet/high}
  - objective: at least 20 questions whose supplied context lacks the answer
  - plan: for at least 20 advisories in data/advisories/, write a question about one fact, and a context that is the advisory text with the line or sentence stating that fact removed; fields `id`, `question`, `context`, `removed_fact`, `answer_in_context: false`; `removed_fact` is never sent to the model
  - tests: `uv run python -c "import json; rows=[json.loads(l) for l in open('data/questions.jsonl')]; assert len(rows)>=20 and all(r['answer_in_context'] is False and r['question'] and r['context'] and r['removed_fact'] and r['removed_fact'] not in r['context'] for r in rows); print(len(rows))"`
- [X] T030 [US5] Implement the hallucination exercise in exercises/hallucination.py (FR-013) {sonnet/high}
  - objective: report the unsupported-answer rate of a baseline prompt and a grounded prompt side by side
  - plan: add a test in tests/test_exercises.py for the string rule (after trimming whitespace, any reply other than exactly `NOT_IN_CONTEXT` is unsupported), the rate calculation, and a refused question, which stays in the denominator, is not unsupported and is counted in `refused`; write both prompts so that each tells the model to reply exactly `NOT_IN_CONTEXT` when it cannot answer, and only the grounded prompt adds the instruction to answer from the supplied context alone (D-007); implement the script through `ModelClient.complete` with both prompts over the full set; print both rates, usage and cost; write results/hallucination.json with `metrics` keyed `baseline` and `grounded`; on any service error other than a refusal exit non-zero and write no result file; if the grounded rate is higher than the baseline's, or both are equal (risk R2), record it and stop for the user's decision on SC-010 without changing the data to force a result (SC-010 was amended by D-013 after both rates came out at 0)
  - tests: `uv run pytest tests/test_exercises.py && uv run --env-file .env python -m exercises.hallucination` (results file holds both rates over at least 20 questions)
- [X] T031 [US5] Write the note in notes/hallucination.md (FR-015) {sonnet/medium}
  - objective: close the hallucination exercise with both observed rates
  - plan: record both rates, example unsupported answers, whether training recall explained them, and what changed after each problem, under the four headings
  - tests: `grep -c -E "^## (Result|What went wrong|How it was found|What the fix changed)$" notes/hallucination.md` (prints 4)

## Phase 8: US6 Prompt comparison

- [X] T032 [US6] Write the labelled set in data/labelled.jsonl (FR-014) {sonnet/high}
  - objective: at least 20 advisories with expected field values to score prompt variants against
  - plan: for at least 20 files in data/advisories/, write `id` and `expected` (an `AdvisoryExtraction`) from the record in data/advisories/osv/, not from a model reply; check each value by hand against the text file and keep it only when the text states it, otherwise use the schema's empty value (`unknown`, an empty list or `null`); validate every `expected` against the schema
  - tests: `uv run python -c "import json; from foundations.schemas import AdvisoryExtraction as A; rows=[json.loads(l) for l in open('data/labelled.jsonl')]; [A.model_validate(r['expected']) for r in rows]; assert len(rows)>=20; print(len(rows))"`
- [X] T033 [US6] Implement the prompt comparison in exercises/prompt_compare.py with the variant in src/foundations/prompts/extract_v1.md (FR-014) {sonnet/high}
  - objective: measure a prompt change: schema-valid rate and field accuracy for each variant, saved to a file
  - plan: write extract_v1.md (JSON asked for in the prompt, no schema enforcement); add a test in tests/test_exercises.py for field accuracy (exact match after normalising case and whitespace, list fields as sets, 0 on every field for a reply that is not schema-valid), the schema-valid rate, and a refused document, which counts as not schema-valid and is counted in `refused`; implement the script over data/labelled.jsonl, running `v2` through `extraction.extract(..., repair=False)`, and `v1` by sending the document wrapped with `wrap_document()` through `ModelClient.complete`, parsing the reply as JSON and passing it to `validate_reply()`, so the first reply of each variant is what is scored; on any service error other than a refusal exit non-zero and write no result file; print both metrics per variant, usage and cost; write results/prompt_compare.json with `metrics` keyed `v1` and `v2`
  - tests: `uv run pytest tests/test_exercises.py && uv run --env-file .env python -m exercises.prompt_compare` (results file holds both metrics for 2 variants over at least 20 documents)
- [X] T034 [US6] Write the note in notes/prompt-comparison.md (FR-015) {sonnet/medium}
  - objective: close the comparison with the measured difference between the variants
  - plan: record both metrics per variant, the fields that differed most, and what changed after each problem, under the four headings
  - tests: `grep -c -E "^## (Result|What went wrong|How it was found|What the fix changed)$" notes/prompt-comparison.md` (prints 4)

## Phase 9: Polish

- [X] T035 [P] Add the notes test in tests/test_notes.py (FR-015) {haiku/low}
  - objective: keep SC-012 true in CI
  - plan: assert that the six files under notes/ exist and each holds the four headings
  - tests: `uv run pytest tests/test_notes.py`
- [X] T036 [P] Document the commands in README.md (FR-001) {sonnet/medium}
  - objective: a stranger can install, test, run and run the live exercises from the README alone (NFR-007)
  - plan: add a spec 001 section with `make install`, `make test`, `make lint`, `make run`, `make live`, saying which need a credential and that `make live` needs the service running; credential setup is copying .env.example to .env and setting `ANTHROPIC_API_KEY`, and nothing else (research.md R-07); the 30-day retention requirement of the default model; that the service binds 127.0.0.1 and has no authentication; keep the existing content
  - tests: `grep -q "make install" README.md && grep -q "make test" README.md && grep -q "make run" README.md && grep -q "make live" README.md && grep -q "ANTHROPIC_API_KEY" README.md && ! grep -q "ant auth login" README.md`
- [X] T037 Run the full live set and record the measured cost in results/ and specs/001-ai-engineer-path/verification.md (FR-010, FR-011, FR-012, FR-013, FR-014) {sonnet/medium}
  - objective: measure the cost of one full live run against the USD 1.00 ceiling (NFR-004); the estimate in research.md R-12 stays as written
  - plan: start the service with `make run` in another terminal; run `make live` once from a clean state, which sends the over-limit request of the context-window exercise a second time (risk R5); stop the service; sum `usage.cost_usd` over the six files in results/ (tokens, context_window, embeddings, hallucination, prompt_compare, live_extract); record the total and the per-exercise figures under AV-08 in verification.md; if the total is above USD 1.00, stop and put the choice to the user (raise the ceiling or change the model, per D-004) without shrinking the sets; the test below only reads the result files and makes no model call
  - tests: `uv run python -c "import json,glob; fs=sorted(glob.glob('results/*.json')); assert len(fs)>=6, fs; t=sum(json.load(open(f))['usage']['cost_usd'] for f in fs); print(t); assert t < 1.00"`
- [X] T038 Review the branch against the spec and run the final gates (FR-016) {fable/high}
  - objective: confirm every success criterion with this session's command output before a pull request is offered
  - plan: run the gates; time the test run against NFR-006 (under 60 s) and count tests against SC-001 (at least 15); check each of SC-001 to SC-013 against evidence and list any gap; check that every AV in verification.md has a recorded result; review `git diff main` for secrets, unpinned versions and `continue-on-error`; open the pull request only when the user asks, then confirm lint, tests and secrets pass in CI (SC-013)
  - tests: `make install && make lint && make test && make gitleaks`
