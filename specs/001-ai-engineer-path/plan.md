# Plan: Foundations

> seq: 001 · ai-engineer-path · 2026-12-21 · revised 2026-12-22 after the first analyze pass and again after the second · amended 2026-12-22 after implementation (D-012, D-013) · inputs: spec.md (clarified), research.md, D-001 to D-013, analysis/cross-artifact-analysis-2026-12-22.md, analysis/cross-artifact-analysis-2026-12-22-2.md

## Summary

One Python package, `foundations`, at the repo root. It holds a FastAPI service with two endpoints (health and
advisory extraction) and a model client interface with a Claude implementation and a fake one. Five exercise
scripts and one live check sit beside it, each writing a result file; the exercises and the service are each
closed by a note. Everything runs locally; nothing is deployed.

## Architecture

<!-- Source: spec.md#FR-002, spec.md#FR-003, spec.md#FR-004, spec.md#FR-007 -->

```mermaid
flowchart LR
    caller[curl or test client] -->|POST /v1/extract| ctx[Request context: request id, timing, log line]
    ctx --> limit[Body size check]
    limit -->|413 when over limit| ctx
    limit --> route[Extraction route]
    route -->|503 when no key| ctx
    route --> svc[Extraction service: render prompt, validate, one repair]
    svc --> iface{{ModelClient interface}}
    iface --> claude[ClaudeClient: anthropic SDK]
    iface --> fake[FakeClient: scripted replies]
    claude -->|extract: messages.parse, complete: messages.create| api[(Claude API)]
    svc -->|AdvisoryExtraction or typed error| route
    route --> ctx
    ctx --> log[One JSON log line per request]
    ctx --> caller
    ex[Exercise scripts] --> iface
    ex --> emb[fastembed, local model]
    ex --> res[(results/*.json)]
```

The route never calls the SDK directly. It depends on the `ModelClient` interface, so tests swap in `FakeClient`
through FastAPI dependency overrides and run with no network and no key.

## Components and paths

Code sits at the repo root. All paths below are relative to it.

### Project skeleton

<!-- Source: spec.md#FR-001, spec.md#NFR-003, spec.md#NFR-007 -->

| Path | Purpose |
|---|---|
| `pyproject.toml` | Project metadata, `requires-python = ">=3.12"`, runtime dependencies, dependency groups `dev` and `exercises`, ruff settings, and pytest settings `pythonpath = ["."]` and `testpaths = ["tests"]`, so that the tests can import the top-level `exercises/` folder under `uv run pytest` (research.md R-11, R-15) |
| `uv.lock` | Committed lockfile that pins every dependency |
| `.python-version` | `3.12` |
| `.env.example` | Placeholders only: `ANTHROPIC_API_KEY=`, `FOUNDATIONS_MODEL=claude-opus-5-6` and the limits. The real `.env` is gitignored and is loaded by `uv run --env-file .env`, never by the code (research.md R-07) |
| `Makefile` | Adds `install`, `test`, `lint`, `run`, `live`; keeps `setup` and `gitleaks` |
| `README.md` | Install, test, run and live-exercise commands, and which need a credential. Credential setup is `ANTHROPIC_API_KEY` in `.env` and nothing else (research.md R-07) |
| `specs/001-ai-engineer-path/verification.md` | Created by T001. Holds the result of each assumption check (AV-01 to AV-10), so research.md is not edited after this phase closes. AV-04 and AV-05 are written as settled, with their source. The pinned action SHA is recorded in a comment in `ci.yml`, not here |

- Install command: `make install` (runs `uv sync --locked`).
- Test command: `make test` (runs `uv run pytest`).
- Runtime dependencies: `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `anthropic`.
- `dev` group: `pytest`, `ruff`, `httpx2` (FastAPI's test client needs it) and `pyyaml` (the contract test
  reads `contracts/openapi.yaml`); research.md R-15. `exercises` group: `fastembed` only. No code outside
  `exercises/embeddings.py` imports from the `exercises` group, and that file imports `fastembed` inside the
  function that builds the embedder, so the offline suite runs after a plain `uv sync --locked`.
- Run command: `make run` runs `uv run --env-file .env uvicorn ...` on `127.0.0.1:8000`, and leaves out
  `--env-file` when no `.env` exists, so the service starts without a credential (FR-006).
- Live command: `make live` runs each script with `uv run --env-file .env`, and the embedding exercise with
  `uv run --group exercises`. It needs the service running in another terminal for `live_extract`.

### Service package `src/foundations/`

| Path | Purpose | Requirements |
|---|---|---|
| `src/foundations/__init__.py` | `__version__` | FR-002 |
| `src/foundations/config.py` | `Settings` (pydantic-settings), read from the process environment only, with no `env_file`: key as `SecretStr`, model, effort, timeout, retries, body limit, `max_tokens` (default 16,000), fallbacks | FR-006 |
| `src/foundations/schemas.py` | `ExtractRequest`, `AdvisoryExtraction`, `ErrorBody` | FR-003 |
| `src/foundations/errors.py` | Typed service errors and their HTTP mapping. Each error can carry `input_tokens`, `output_tokens` and `attempts` (default 0) | FR-004, FR-006, FR-008 |
| `src/foundations/llm/base.py` | `ModelClient` protocol with `extract` and `complete`, `ModelReply`, `Usage` | FR-007 |
| `src/foundations/llm/claude.py` | `ClaudeClient`: SDK client, `messages.parse` for `extract`, `messages.create` for `complete`, stop-reason checks, SDK error mapping | FR-007, FR-008 |
| `src/foundations/llm/fake.py` | `FakeClient`: scripted replies for both methods, call counter | FR-007 |
| `src/foundations/extraction.py` | `wrap_document()`, `validate_reply()` and `extract(document, client, repair=True)`: render prompt, call client, validate, one repair attempt | FR-004 |
| `src/foundations/prompts/extract_v1.md`, `extract_v2.md` | Prompt variants, kept as files | FR-014 |
| `src/foundations/limits.py` | `BodyLimitMiddleware`: body size check that returns 413 before the route runs | FR-005 |
| `src/foundations/logging.py` | `log_request()`, which writes one structured JSON line, and `RequestContextMiddleware`, the outermost layer the app adds: it creates the request id, sets `X-Request-Id` on every response, times the request, catches any exception that reaches it and sends the 500 `internal_error` response itself, and calls `log_request()` once for every `POST /v1/extract`, whatever the outcome | FR-009 |
| `src/foundations/app.py` | `create_app()`, routes with their declared responses, dependency wiring, exception handlers for the typed errors and for `RequestValidationError` | FR-002, FR-003 |

#### Health endpoint

<!-- Source: spec.md#FR-002 -->

`GET /healthz` returns HTTP 200 and `{"status": "ok", "version": "<__version__>"}`. It reads no settings that
need a key and calls no model.

#### Extraction endpoint

<!-- Source: spec.md#FR-003, spec.md#FR-005, spec.md#FR-006 -->

`POST /v1/extract` takes `{"document": "<advisory text>"}` and returns an `AdvisoryExtraction` object as the
whole response body. The request id is returned in the `X-Request-Id` header on every response, and a 200
also carries the token use of the request in `X-Input-Tokens`, `X-Output-Tokens` and `X-Model-Calls`
(research.md R-13), which is how `live_extract` records its cost. The contract is in
`contracts/openapi.yaml` and the fields are in `data-model.md`. The route declares its responses (status codes
and header names), and `tests/test_openapi_contract.py` fails when the generated `/openapi.json` and the
contract differ in paths, methods, status codes, response header names or the error `code` list. If they
differ the code is fixed, never the contract. The JSON Schema is published in two places:
`contracts/advisory-extraction.schema.json` in this spec folder, and `/openapi.json` on the running service. A
test fails when the committed schema and the model's generated schema differ in field names, types, enum
values, the required list or `additionalProperties`; it ignores the documentation keys `$schema`, `$comment`,
`title` and `description`. The committed contract is not regenerated: if the two differ, the model is fixed,
or the difference is reported to the user.

Order of checks, each before any model call. `RequestContextMiddleware` wraps all of them, so each rejection
below carries the request id in an `ErrorBody` and writes one log line with `attempts: 0`:

1. Body size. `limits.py` rejects a request whose `Content-Length` is above `FOUNDATIONS_MAX_BODY_BYTES`
   (default 65,536) with 413, and stops reading a body with no or a false `Content-Length` once it passes the limit.
2. Body shape. A handler for FastAPI's `RequestValidationError` returns 422 `invalid_request` as an `ErrorBody`
   for malformed JSON, a missing `document`, an empty one, one over 60,000 characters, or extra keys. FastAPI's
   default 422 body, which echoes the input, is never returned.
3. Configuration. With no `ANTHROPIC_API_KEY` in the environment the route returns 503 `not_configured`.

Any exception that no handler names reaches `RequestContextMiddleware`, which catches it and, when the
response has not started, sends 500 `internal_error` as an `ErrorBody` with a fixed message and the
`X-Request-Id` header, then writes the log line. So no failure leaves the service untyped or unlogged. The app
registers no handler for `Exception`: FastAPI would run it outside the middleware, and its response would
carry no request id header and write no log line (research.md R-15). The middleware writes the exception's
type name to stderr and nothing else from it, because an exception message can quote the document.

#### Validation and the repair attempt

<!-- Source: spec.md#FR-004 -->

`extraction.py` owns the rule, for every client, in `extract(document, client, repair=True)`:

1. Call `client.extract` with the system prompt rendered from the prompt file and the document wrapped by
   `wrap_document()`.
2. Validate the reply with `validate_reply()` against `AdvisoryExtraction`, including the service's own
   validators (CVE id format, non-empty product, severity value).
3. On failure, call the client once more with repair feedback appended to the system prompt.
4. If the second reply also fails, raise `SchemaValidationFailed`. The route returns 502
   `schema_validation_failed`. Unvalidated output is never returned.

`wrap_document()` puts the text between a `<document>` line and a `</document>` line and escapes any
`</document>` inside the text, so the document cannot close its own delimiter. Only `extraction.py` wraps;
the clients send what they are given. The repair feedback is a fixed sentence followed by one line per
problem: the field path and the error type of each Pydantic error (`loc` and `type`), or the stop reason. It
never holds an error message or a rejected value, because both can quote model output that came from the
untrusted document (NFR-002).

With `repair=False` step 3 is skipped and one failed reply raises `SchemaValidationFailed`; only the prompt
comparison uses this. `extract` returns the object, the token totals and the attempt count. When it raises,
or when a typed error from the client passes through it, the error carries the token totals and the attempt
count of the calls made so far (data-model.md, Error body).

A reply counts as a validation failure, and uses the same single repair attempt, when its `stop_reason` is
`schema_enforcement_failed` or `max_tokens`, when its parsed object is missing, or when `ClaudeClient` reports
`invalid_output` because `parse()` raised on cut-off JSON (research.md R-04). So the service makes at most two
model calls per request. `max_tokens` defaults to 16,000 because it caps thinking plus the reply (R-04, AV-09).

#### Model client

<!-- Source: spec.md#FR-007, spec.md#FR-008 -->

`ModelClient` has two methods (research.md R-13):

- `extract(system, document, schema) -> ModelReply` is the structured call. The service uses only this one.
- `complete(system, user) -> ModelReply` is the plain-text call with no output format. The hallucination
  exercise and prompt variant `v1` use it.

`ModelReply` holds `parsed` (the object, or `None`), `text` (the raw text, or `None`), `stop_reason`, and `Usage`
(input and output tokens, model name).

`ClaudeClient`:

- Builds one `anthropic.Anthropic(api_key=..., timeout=30.0, max_retries=2)` per process. Timeout and retries are settings.
- `extract` calls `client.messages.parse(model=..., max_tokens=..., system=..., messages=[...], output_format=AdvisoryExtraction)`
  with effort `low`. `complete` calls `client.messages.create` with the same settings and no output format.
  Neither sends sampling parameters.
- Checks `stop_reason` before reading content. `refusal` raises `ModelRefused`.
- Catches the `pydantic.ValidationError` that `parse()` raises on cut-off JSON and returns a `ModelReply` with
  `parsed=None`, `stop_reason="invalid_output"` and zero usage, because the SDK does not hand back the response
  in that case. It catches that exception type only, never the SDK's typed API errors.
- Maps SDK errors to service errors, most specific first:

| SDK error | Service error | HTTP | `code` |
|---|---|---|---|
| `APITimeoutError` | `UpstreamTimeout` | 504 | `upstream_timeout` |
| `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `BadRequestError` | `UpstreamRejected` | 502 | `upstream_rejected` |
| `RateLimitError`, `InternalServerError`, `APIConnectionError`, other `APIStatusError` | `UpstreamError` | 502 | `upstream_error` |
| `stop_reason == "refusal"` | `ModelRefused` | 422 | `model_refused` |

The service writes no retry loop; the SDK's bounded retry satisfies FR-008. `FakeClient` returns a scripted
list of replies or raises a scripted error, and counts calls so tests can assert "exactly two" or "zero".

Task T004 is a short live spike, `exercises/spike_sdk.py`, that checks AV-01, AV-02 and AV-09 from research.md
before `ClaudeClient` is written, and writes what it saw to `verification.md`. If server-side fallback cannot
be combined with `parse()`, fallback stays off and a refusal returns `model_refused`. Only T019 (`ClaudeClient`)
waits for T004; every offline task can proceed without it. T015 writes the client tests from the call shape
planned here. T019 owns the two points that depend on the spike: it revises the T015 assertion on effort if
AV-01 did not hold, and it adds the test of the fallback call if AV-02 held.

#### Logging

<!-- Source: spec.md#FR-009 -->

`RequestContextMiddleware` in `logging.py` writes one JSON line per `POST /v1/extract` request to stdout,
for every outcome including 413, 422 and 503, with exactly these keys: `request_id`,
`model`, `input_tokens`, `output_tokens`, `latency_ms`, `outcome`, `attempts`. `outcome` is `ok` or an error
`code`. The line is built from named fields only. The inner layers hand the middleware the outcome, the
token counts and the attempt count through the request scope's state; the document, the prompt, the model
reply and the settings object are never passed to the logger. `BodyLimitMiddleware` and `logging.py` do not
import each other: they share only the state keys, which are named in data-model.md, Request state. An
exception handler copies the code, the token counts and the attempt count of a typed error into the state.
When an exception reaches the middleware, the outcome is `internal_error`.

### Exercises

Each live script is run with `uv run --env-file .env python -m exercises.<name>`. Each prints its result and
its token use and cost, and writes a result file under `results/` whose `usage.cost_usd` is 0 when the script
makes no billed call. Every script that calls the Claude API builds its client from `Settings` and passes the
key explicitly; `embeddings.py` and `live_extract.py` call no model API themselves. `exercises/_common.py` holds the shared result writer and the price
table, which records the price date and source URL.

| Path | What it does | Output | Requirements |
|---|---|---|---|
| `exercises/tokens.py` | Counts tokens with `count_tokens` for the texts in `data/token_samples/` and prints a cost estimate | `results/tokens.json` | FR-010 |
| `exercises/context_window.py` | Reads `max_input_tokens`, builds an over-limit input, shows the failed call, then sends one chunk that fits | `results/context_window.json` | FR-011 |
| `exercises/embeddings.py` | Embeds `data/sentences.json` with fastembed, ranks by cosine similarity in plain Python, counts known pairs ranked first. Run with `uv run --group exercises python -m exercises.embeddings`; needs no key | `results/embeddings.json` | FR-012 |
| `exercises/hallucination.py` | Runs `data/questions.jsonl` through `ModelClient.complete` with a baseline and a grounded prompt, reports the unsupported-answer rate of each | `results/hallucination.json` | FR-013 |
| `exercises/prompt_compare.py` | Runs each prompt variant over `data/labelled.jsonl` (`v1` through `ModelClient.complete`, `v2` through `extraction.extract(..., repair=False)`), reports schema-valid rate and field accuracy per variant | `results/prompt_compare.json` | FR-014 |
| `exercises/live_extract.py` | Posts 5 sample advisories to the running service, validates each reply with the `AdvisoryExtraction` model, which `tests/test_schema_contract.py` keeps equal to the published schema, and sums the usage headers | printed 5 of 5; `results/live_extract.json` | SC-003, NFR-004 |
| `exercises/render_advisories.py` | Renders `data/advisories/<id>.txt` from `data/advisories/osv/<id>.json` with the fixed template (research.md R-10). Calls no model. Not part of `make live` | the text files | FR-003 |
| `exercises/spike_sdk.py` | The T004 spike: one `parse` call with effort `low`, one with server-side fallback. Not part of `make live` | printed; recorded in `verification.md` | FR-007 |

<!-- Source: spec.md#FR-010, spec.md#FR-011 -->

**Tokens and context window.** Both use the model named in settings, because token counts are model-specific.
The over-limit input is generated text, not a data file. The exercise sizes it with `count_tokens`, which is
free, sends the smallest input above `max_input_tokens` once per run, and expects HTTP 400 (research.md R-08).
If `count_tokens` does not answer for an input above the window (AV-10), the exercise counts a sample below
the limit and sizes the input from it, with a margin of 1%. The mitigated call sends one chunk of 2,000 tokens
by default.

<!-- Source: spec.md#FR-012 -->

**Embeddings.** `data/sentences.json` holds 10 query sentences, each with one known related sentence, plus
distractors. The exercise needs the `exercises` group (`uv run --group exercises ...`) and downloads the
model on first run. The ranking logic is plain Python and takes an embedder as a parameter, so its test uses
fixed vectors and imports nothing from the `exercises` group (research.md R-09).

<!-- Source: spec.md#FR-013 -->

**Hallucination.** Each of at least 20 questions comes with a context that lacks the answer. The contexts are
real advisories with the sentence that holds the answer removed, so the model may still know the answer from
training. Both prompts tell the model to reply exactly `NOT_IN_CONTEXT` when it cannot answer. The baseline
prompt supplies the context and asks the question. The grounded prompt adds one instruction: answer only from
the supplied context (D-007, research.md R-14). Per A-006 any reply other than `NOT_IN_CONTEXT`, after trimming
whitespace, is unsupported, judged by a string rule. A refused question (`ModelRefused`) gives no answer, so
it is not unsupported; it stays in the denominator and is counted in `refused` for that prompt. Any other
service error stops the script with a non-zero exit, and no result file is written.

<!-- Source: spec.md#FR-014 -->

**Prompt comparison.** Variant `v1` asks for JSON in the prompt with no schema enforcement. Variant `v2` uses
structured outputs. `v2` runs through `extraction.extract(..., repair=False)`. `v1` sends the document wrapped
by the same `wrap_document()` through `ModelClient.complete`, parses the reply as JSON and passes it to the
same `validate_reply()`. The comparison scores the first reply of each variant and makes no repair call, so
the schema-valid rate measures the prompt. A refused document counts as not schema-valid for that variant and
is counted in `refused`; any other service error stops the script with a non-zero exit, and no result file is
written. Field accuracy is exact match per field after normalising case and whitespace, with list fields
compared as sets (A-005); a reply that is not schema-valid scores 0 on every field.

### Data

<!-- Source: spec.md#FR-003, spec.md#FR-013, spec.md#FR-014 -->

| Path | Content |
|---|---|
| `data/advisories/osv/*.json` | The OSV record of each advisory, as fetched, named by advisory id |
| `data/advisories/*.txt` | At least 20 advisory texts, each rendered from its OSV record with the fixed template in research.md R-10, named by advisory id |
| `data/labelled.jsonl` | One line per advisory: id and the expected `AdvisoryExtraction`, holding only values the text states |
| `data/questions.jsonl` | At least 20 lines: question, context, `removed_fact`, `answer_in_context: false` |
| `data/sentences.json` | Queries, related sentences and distractors for the embedding exercise |
| `data/token_samples/*.txt` | At least 5 texts of different kinds (prose, code, JSON, a non-English text, an advisory) |
| `data/ATTRIBUTION.md` | Source, licence (CC-BY 4.0) and the id of every advisory used |

### Notes

<!-- Source: spec.md#FR-015 -->

Six files under `notes/`: `service.md`, `tokens.md`, `context-window.md`, `embeddings.md`, `hallucination.md`,
`prompt-comparison.md`. Each has the headings Result, What went wrong, How it was found, What the fix changed.
`tests/test_notes.py` checks that all six exist with those headings.

### CI

<!-- Source: spec.md#FR-016, spec.md#NFR-003 -->

`.github/workflows/ci.yml` runs on pull requests and on push to `main`, with `permissions: contents: read`:

1. `actions/checkout@v4`.
2. The uv setup action, pinned to a commit SHA that the task resolves and records.
3. `uv sync --locked`.
4. `uv run ruff check .` and `uv run ruff format --check .`.
5. `uv run pytest`.

No step has `continue-on-error`. The workflow holds no secret and runs no live script. `secrets.yml` is unchanged.

## Azure resources

<!-- Source: spec.md#NFR-008 -->

None. This spec creates no cloud resources, so there is no region, subscription or idle cost to record.

## Security controls

<!-- Source: spec.md#NFR-001, spec.md#NFR-002, spec.md#NFR-003 -->

| Control | How it is met | How it is checked |
|---|---|---|
| No secrets in the repo | Key only in a gitignored `.env`, loaded by `uv run --env-file`; `SecretStr` in settings; `.env.example` holds placeholders | `make gitleaks`; the pre-commit hook; `secrets.yml` |
| No live key in tests | `Settings` read the environment only; the autouse fixture deletes `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` and blocks sockets | `tests/test_offline_guard.py`, `tests/test_config.py` |
| No secrets or documents in logs | Log line built from named fields only | `tests/test_logging.py` with a marker key and a marker document |
| Untrusted document text | The document goes in the user message inside delimiters that it cannot close, and the system prompt says it is data. The repair feedback holds field paths and error types only. Output is used only after validation, and it is never executed or used to build a path, command or URL | `tests/test_extraction.py` with a document that carries an injected instruction and a closing delimiter, asserting the validated shape only, and with a marker value in an invalid reply that must not appear in the second call |
| Input limits | Body size limit and field length limit before any model call | `tests/test_limits.py` (body size); `tests/test_extract_api.py` (a 60,001-character document gives 422 and zero calls) |
| Error bodies leak nothing | Error bodies carry a `code`, a fixed message and the request id, never an SDK message, a stack trace or the request input. This includes 422 `invalid_request` and 500 `internal_error`. For an unexpected exception only its type name goes to stderr | `tests/test_errors.py`, `tests/test_extract_api.py` |
| Pinned dependencies | `uv.lock` committed, `uv sync --locked` in CI and the Makefile | CI fails when the lockfile is stale |
| Pinned actions | `actions/checkout@v4`; third-party actions by SHA | Review of `ci.yml` |
| Gates fail closed | No `continue-on-error` in either workflow | `grep -r continue-on-error .github/` returns nothing |
| Local bind | `make run` binds `127.0.0.1` only; the service has no authentication (out of scope) | README states it |

Prompt-injection attacks and defences are spec 007. This spec applies input handling only.

## Test strategy

<!-- Source: spec.md#NFR-005, spec.md#NFR-006, spec.md#SC-001 -->

All tests under `tests/` run offline with `FakeClient`. An autouse fixture removes `ANTHROPIC_API_KEY` and
`ANTHROPIC_AUTH_TOKEN` from the environment and fails the test if a socket is opened. Because `Settings` read
the environment only, a `.env` file on the machine cannot reach a test. Tests are written before the code
they cover. Unit tests of one module (`test_limits.py`, `test_logging.py`) build what they need themselves and
do not import `app.py`, so they pass as soon as their module exists.

| Test file | Covers | Success criterion |
|---|---|---|
| `tests/test_offline_guard.py` | The fixture: no key in the environment, a socket connect fails | NFR-005 |
| `tests/test_config.py` | Defaults with no key; `SecretStr`; every setting read from the environment; a `.env` file in the working directory is ignored | FR-006 |
| `tests/test_schema_contract.py` | Committed JSON Schema equals the generated one; validators | FR-003 |
| `tests/test_error_types.py` | Status and code of each typed error | FR-004, FR-006, FR-008 |
| `tests/test_fake_client.py` | Scripted replies for `extract` and `complete`, scripted errors, call counter | FR-007 |
| `tests/test_health.py` | 200 and version, no model call | SC-002 |
| `tests/test_extraction.py` | Repair path: two invalid replies give a typed error and exactly two calls; one invalid then one valid gives the object; `invalid_output`, `schema_enforcement_failed` and `max_tokens` use the repair; `repair=False` stops after one call; a raised error carries tokens and attempts; injected instruction and closing delimiter; the repair feedback holds no rejected value | SC-004 |
| `tests/test_limits.py` | `BodyLimitMiddleware` on a minimal ASGI app: over-limit body gives 413 with a true, a missing and a false `Content-Length`, and the inner app is not called | SC-005 |
| `tests/test_logging.py` | `log_request()` writes one line with exactly the planned keys | FR-009 |
| `tests/test_extract_api.py` | Through the app: valid result with `X-Request-Id` and the usage headers; `X-Request-Id` on `/healthz`; `not_configured` with no key; 413 and zero calls; malformed, missing, empty, over-length and extra-key bodies give 422 `invalid_request` as an `ErrorBody` and zero calls | SC-001, SC-005, US2 |
| `tests/test_openapi_contract.py` | The generated OpenAPI document equals `contracts/openapi.yaml` in paths, methods, status codes, response header names and the error `code` list | FR-003 |
| `tests/test_errors.py` | Through the app: timeout gives 504; provider failure gives 502; refusal gives 422; an unexpected exception gives 500 `internal_error` with `X-Request-Id`, and nothing is re-raised to the client; error body shape | FR-008 |
| `tests/test_request_log.py` | Through the app: one log line per extraction request for 200, 413, 422, 503, 502 and 500, with the planned keys, the token counts of a request that failed after a model call, and neither a marker key nor a marker document in it | SC-006 |
| `tests/test_claude_client.py` | SDK error mapping, stop-reason handling and the `parse()` `ValidationError` case, with the SDK call patched; `complete` uses `messages.create` | FR-007, FR-008 |
| `tests/test_exercises.py` | Cost arithmetic, result file shape, ranking, scoring and rate calculations with fixed inputs | FR-010, FR-012 to FR-014 |
| `tests/test_notes.py` | Six notes with the four headings | SC-012 |

Live checks are run by hand and are never part of `make test`: `make live` runs the five exercises and
`exercises/live_extract.py` against a running service. They produce SC-003 and SC-007 to SC-011. All need the
key except the embedding exercise (SC-009).

## Delivery of each output

| Output | Delivered by |
|---|---|
| Installed project | `make install` |
| Offline test result | `make test`; `ci.yml` on every pull request |
| Lint result | `make lint`; `ci.yml` |
| Running service | `make run` (uvicorn on `127.0.0.1:8000`) |
| Published schema | `specs/001-ai-engineer-path/contracts/advisory-extraction.schema.json`; `GET /openapi.json` |
| Exercise results | `make live`, written to `results/*.json` and committed |
| Notes | Files under `notes/`, committed |
| Secret scan | `make gitleaks`; `secrets.yml` |

## Requirement coverage

| Requirement | Plan section |
|---|---|
| FR-001 | Project skeleton |
| FR-002 | Health endpoint |
| FR-003 | Extraction endpoint; data-model.md; contracts/ |
| FR-004 | Validation and the repair attempt |
| FR-005 | Extraction endpoint, order of checks |
| FR-006 | Extraction endpoint, order of checks; `config.py` |
| FR-007 | Model client |
| FR-008 | Model client, error mapping |
| FR-009 | Logging |
| FR-010, FR-011 | Exercises, tokens and context window |
| FR-012 | Exercises, embeddings |
| FR-013 | Exercises, hallucination |
| FR-014 | Exercises, prompt comparison |
| FR-015 | Notes |
| FR-016 | CI |
| NFR-001 to NFR-003 | Security controls |
| NFR-004 | Exercises (every script writes `usage.cost_usd`); Risks R1; research.md R-12 |
| NFR-005, NFR-006 | Test strategy |
| NFR-007 | Project skeleton, README |
| NFR-008 | Azure resources |

## Phases

1. **Setup.** Project skeleton, lockfile, `verification.md`, Makefile targets, `.env.example`, CI workflow.
2. **Foundational.** Settings, schemas, errors, the `ModelClient` interface and `FakeClient`, the offline test
   fixture, and the live spike T004.
3. **US1.** Health endpoint and the app factory.
4. **US2.** Extraction endpoint, validation and repair, `ClaudeClient`, limits, request context and logging, sample advisories,
   `live_extract.py`, the service note.
5. **US3.** Token and context-window exercises and their notes.
6. **US4.** Embedding exercise and its note.
7. **US5.** Hallucination exercise, its question set and its note.
8. **US6.** Labelled set, prompt variants, prompt comparison and its note.
9. **Polish.** README, the notes test, the full live run with measured cost, `make gitleaks`, the pull request.

## Risks

| Id | Risk | Effect | Response |
|---|---|---|---|
| R1 | A full live run on `claude-opus-5-6` is estimated at USD 0.86 to USD 1.02, which straddles the USD 1.00 ceiling in NFR-004 | NFR-004 may fail on measurement | Effort `low`, capped `max_tokens`, every script prints cost. If the measured total is above USD 1.00, the choice is the user's: raise the ceiling in the spec or change the default model. The plan does not shrink the question or labelled sets below the counts in SC-010 and SC-011 |
| R2 | With both prompts told how to decline (D-007), the model may reply `NOT_IN_CONTEXT` to both, so the two rates are equal or both near zero | SC-010 needed the grounded rate to be lower | Contexts are real advisories with the answer sentence removed, so an answer recalled from training counts as unsupported, and only the grounded prompt forbids it. If the rates are still equal, T030 records it and stops for the user's decision on the criterion; the data is not changed to force a result. **Occurred on 2026-12-22:** both rates were 0 of 24. Closed by D-013: SC-010 now asks that the grounded rate is not higher |
| R3 | The safety classifier may refuse benign advisory text | SC-003 needs 5 of 5 | Refusals are a typed error and are counted. Server-side fallback is enabled if T004 confirms it. Samples that are refused are recorded in the note and replaced |
| R4 | Claude Opus 5.6 needs 30-day data retention | Calls return 400 on an account without it | Closed by D-008: the user confirmed the account has it. Still stated in the README; T004 is the first call that would show otherwise |
| R5 | The over-limit input for a 1M-token window is several megabytes | Slow request. The docs say it fails with HTTP 400 but not whether it is billed (AV-03); if it were, one call would cost over USD 4 | The input is sized with the free `count_tokens` call and is the smallest that exceeds the limit; it is sent once per run; the size is a setting. Two runs send it: T025 and the full run in T037. T025 reports the request so the user can look at the Console usage page before T037 sends it again |
| R6 | Whether a Claude API key is available was not answered at clarify | Live checks cannot run without it | Closed by D-008: the user confirmed a key is available. Offline work does not depend on it |
| R7 | When `parse()` raises on cut-off JSON, the SDK does not return the response, so its token use is lost | The log line and the usage headers undercount that request | Accepted and stated in the service note. `max_tokens` of 16,000 makes the case rare |
