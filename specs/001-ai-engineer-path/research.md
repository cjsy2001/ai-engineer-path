# Research: Foundations

> seq: 001 · ai-engineer-path · 2026-12-21 · revised 2026-12-22 after the first analyze pass (F-01 to F-17) and again after the second (G-01 to G-18)

Every fact below names its source: a URL fetched in this session, a command run in this session, or the
`claude-api` skill reference bundled with Claude Code (2.1.354 on 2026-12-21, 2.1.355 for the facts added on
2026-12-22). Anything not checked is listed under
**Assumptions to verify** and is never stated as fact elsewhere in the plan.

## R-01 Python version and dependency manager

- **Decision.** Python 3.12, pinned in `.python-version`, with `requires-python = ">=3.12"`. Dependencies are
  managed by `uv` with a committed `uv.lock`. CI and the Makefile install with `uv sync --locked`.
- **Rationale.** The newest releases of the chosen libraries need at least 3.11 (FastAPI, uvicorn,
  pydantic-settings, fastembed) and NumPy, which arrives as a dependency of fastembed, needs 3.12. uv already has CPython 3.12.12 installed on this machine,
  and the system Python is 3.10.12, which is too old.
- **Alternatives.** Python 3.13 or 3.14: available for download, but nothing in this spec needs them and 3.12 is
  already present. `pip` with `requirements.txt`: no lockfile with hashes by default, which weakens NFR-003.
- **Sources.**
  - `uv --version` → `uv 0.13.7`; `python3 --version` → `Python 3.10.12`.
  - `uv python list` → `cpython-3.12.12-linux-x86_64-gnu` installed under `~/.local/share/uv/python/`.
  - `uv sync --help` lists `--locked` ("Assert that the `uv.lock` will remain unchanged"), `--group`, `--no-dev`
    ("Disable the development dependency group") and `--no-default-groups`.
  - PyPI JSON (`https://pypi.org/pypi/<name>/json`, fetched 2026-12-21), latest version and `requires_python`:

| Package | Latest | requires_python | Licence |
|---|---|---|---|
| fastapi | 0.168.4 | >=3.11 | MIT |
| pydantic | 2.14.4 | >=3.10 | MIT |
| pydantic-settings | 2.16.4 | >=3.11 | MIT |
| anthropic | 2.24.0 | >=3.10 | Apache-2.0 |
| uvicorn | 0.58.0 | >=3.11 | BSD-3-Clause |
| httpx | 0.29.0 | >=3.10 | BSD-3-Clause |
| httpx2 | 2.18.1 | >=3.11 | BSD-3-Clause |
| pyyaml | 6.0.5 | >=3.10 | MIT |
| pytest | 9.2.0 | >=3.10 | MIT |
| ruff | 0.17.8 | >=3.7 | MIT |
| fastembed | 0.10.0 | >=3.11 | Apache-2.0 |
| numpy | 2.5.5 | >=3.12 | BSD-3-Clause and others |

## R-02 Service framework

- **Decision.** FastAPI with Pydantic v2 models, served by uvicorn. Settings come from `pydantic-settings`.
- **Rationale.** The README names FastAPI for this spec (A-001). Pydantic gives one model that is the request
  validator, the response schema, the published JSON Schema and the type the Claude SDK parses into.
- **Alternatives.** Flask or bare Starlette: no built-in schema validation or OpenAPI output.
- **Sources.** PyPI table in R-01.

## R-03 Model and how it is called

- **Decision.** The default model is `claude-opus-5-6` (D-004, chosen by the user). It is read from the
  `FOUNDATIONS_MODEL` environment variable so another model can be tried without a code change. The service
  calls it through the official `anthropic` Python SDK and never through raw HTTP.
- **Rationale.** User decision in this session. The SDK supplies retries, timeouts, typed errors and schema
  handling, so the service does not rebuild them.
- **Alternatives.** `claude-sonnet-5-6` (about half the cost) and `claude-haiku-5-5` (about 3% of the cost, but
  no server-side refusal fallback) were offered and not chosen.
- **Facts and sources.**
  - Price of Claude Opus 5.6: USD 4 per million input tokens and USD 20 per million output tokens. Source:
    <https://platform.claude.com/docs/en/about-claude/pricing> (fetched 2026-12-21).
  - Claude Opus 5.6 has a 1M-token context window and a 128K output cap. Source: `claude-api` skill, "Current
    Models" table (cached 2026-12-10).
  - On Claude Opus 5.6 thinking cannot be turned off, `budget_tokens` and non-default sampling parameters return
    HTTP 400, and the default effort is `medium`. Effort is set with `output_config={"effort": ...}`. Source:
    `claude-api` skill, "Thinking & Effort" table and `python/claude-api/README.md`.
  - Claude Opus 5.6 needs 30-day data retention on the account. Source: `claude-api` skill, "Current Models".
  - The same tokenizer family as Claude 4.7 and later produces about 30% more tokens for the same text than
    earlier models. Source: pricing page above, "Model pricing" note.
- **Consequences for the plan.** The service sends no `temperature`, `top_p` or `top_k`. It sets effort to `low`
  for extraction to hold cost down, and the value is a setting.

## R-04 Structured output

- **Decision.** The real client calls `client.messages.parse(..., output_format=AdvisoryExtraction)` and reads
  `response.parsed_output`. The service still validates the result itself and owns the single repair attempt.
- **Rationale.** `parse()` sends the Pydantic schema as `output_config.format`, transforms constraints the API
  does not support, and validates the reply. The service's own validation stays because FR-004 must hold for
  any client, including the fake one and a prompt variant that does not use structured outputs.
- **Alternatives.** Prompt-only JSON with no schema: kept as prompt variant `v1` in the comparison (FR-014) so
  the schema-valid rate of both approaches is measured. Forced tool use to obtain JSON: returns HTTP 400 on
  Claude Opus 5.6.
- **Facts and sources.**
  - Call shape, `output_format=Model` and `parsed_output`: <https://platform.claude.com/docs/en/build-with-claude/structured-outputs>
    (fetched 2026-12-21), Python tab.
  - "Parse JSON output only when the stop reason is `end_turn`. A refusal or the `max_tokens` limit can end a
    response that doesn't match your schema. On models later than Claude 5.5, the output might also never match
    your schema." Same page, Considerations.
  - On Claude Opus 5.6 a reply that never matches the schema is a billed HTTP 200 with
    `stop_reason: "schema_enforcement_failed"`; discard it, and resending can succeed. `parse()` raises on
    cut-short JSON and `parsed_output` is null when content is empty. Source: `claude-api` skill,
    `shared/tool-use-concepts.md`, "When output doesn't match the schema".
  - Schema rules: objects need `additionalProperties: false`; numerical constraints and `minItems` above 1 are
    rejected; `minLength` and `maxLength` are accepted but not enforced; `pattern` supports only simple regex;
    mark every property required and allow `null` for a value the input may lack. Source:
    <https://platform.claude.com/docs/en/build-with-claude/structured-outputs/schema-rules> (fetched 2026-12-21).
  - Forced `tool_choice` returns HTTP 400 on Claude Opus 5.6. Source: `claude-api` skill, "Common Pitfalls".
- **Consequences for the plan.** Every field of the schema is required and `fix_version` is nullable. The CVE id
  format and string lengths are checked by the service's own validators, because the API does not enforce them.
- **Added 2026-12-22 (F-06).**
  - `parse()` raises `pydantic.ValidationError` on cut-off JSON, but not on an empty reply; check
    `stop_reason != "end_turn"` before reading `parsed_output`. Source: `claude-api` skill,
    `python/claude-api/tool-use.md`, Structured Outputs example.
  - "`max_tokens` is a hard cap on thinking *plus* response text." Source: `claude-api` skill,
    `shared/model-migration.md`, Migrating to Claude Opus 5, Breaking change 1. The same file's guidance for
    non-streaming requests is a default of about 16,000 (`SKILL.md`, Common Pitfalls, "`max_tokens` defaults").
    That this cap rule holds on Claude Opus 5.6, where thinking is always on, is AV-09.
  - Consequences: `FOUNDATIONS_MAX_TOKENS` defaults to 16,000. `max_tokens` is a ceiling and not a cost control;
    cost is held down by effort `low`. `ClaudeClient` catches the `pydantic.ValidationError` that `parse()`
    raises and returns an invalid reply, so the service's single repair attempt applies. The usage of a reply
    lost this way is not available, and the log line counts it as 0 tokens.

## R-05 Refusals

- **Decision.** The service checks `stop_reason` before it reads content. A refusal becomes the typed error
  `model_refused`. Server-side fallback is switched on by a setting (`FOUNDATIONS_FALLBACKS=default`), and it is
  enabled only after task T004 has confirmed the SDK call shape.
- **Rationale.** The extraction input is security advisory text, and the docs name security as an area where
  benign requests can be declined. A refusal is an HTTP 200, so error handling and SDK retries do not catch it.
- **Alternatives.** Ignore refusals: the service would return an empty body as if it were a result. Client-side
  fallback middleware: a second request per refusal and more code than this spec needs.
- **Facts and sources.**
  - A refusal has `stop_reason` `refusal`, HTTP 200, and `stop_details` with a nullable `category` (for example
    `cyber`) and `explanation`. Work in security can be declined when benign. "A request with a schema can get a
    refusal with no fallback attempt." Source: <https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback>
    (fetched 2026-12-21).
  - Server-side fallback is a beta: `betas=["server-side-fallback-2026-07-01"]` with `fallbacks="default"` on
    `client.beta.messages.create`. Source: `claude-api` skill, `python/claude-api/README.md`, "Refusal Fallbacks".

## R-06 Timeouts, retries and error mapping

- **Decision.** One SDK client per process with `timeout=30.0` seconds and `max_retries=2`, both settings. The
  service writes no retry loop of its own.
- **Rationale.** FR-008 asks for a timeout and a bounded retry. The SDK already retries when a retry can help.
- **Facts and sources.** Source for all: `claude-api` skill, `python/claude-api/README.md` and
  `shared/error-codes.md`.
  - Default timeout is 10 minutes and default `max_retries` is 2. A timeout raises `anthropic.APITimeoutError`
    and is retried, so wall-clock time can reach `timeout × (max_retries + 1)`.
  - Typed errors: `BadRequestError` (400), `AuthenticationError` (401), `PermissionDeniedError` (403),
    `NotFoundError` (404), `RateLimitError` (429), `InternalServerError` (500 and above), `APIStatusError` (base
    for status errors), `APIConnectionError` (network).
  - Since SDK 1.0 the client is built on `httpx2`, and objects from the `httpx` package are rejected.
- **Consequences for the plan.** Worst-case latency of one model call is 90 seconds, and of one extraction
  request with a repair is 180 seconds. FastAPI's test client needs `httpx2` (R-15), which is in the `dev` group;
  the service passes no HTTP client object to the SDK.

## R-07 Credentials

- **Decision.** The service reads `ANTHROPIC_API_KEY` through `pydantic-settings` from the process environment
  only, holds it as a `SecretStr`, and passes it to the SDK client explicitly. `Settings` does not read a `.env`
  file itself. The gitignored `.env` is loaded by the command that starts the process:
  `uv run --env-file .env ...` in `make run`, `make live` and every live task. With no key the service starts
  and the extraction endpoint returns `not_configured`. Every exercise builds its SDK client from the same
  `Settings` and passes the key explicitly.
- **Rationale.** D-001 fixes one API key in a gitignored `.env`. `SecretStr` keeps the key out of `repr` and
  logs. Reading the environment only (revised 2026-12-22, F-04) means the offline test fixture can remove the
  credential by deleting two environment variables, and a real `.env` on the development machine cannot reach
  a test.
- **Alternatives.**
  - `Settings` with `env_file=".env"`: rejected, because the tests would load a live key from the file.
  - The zero-argument SDK client with an `ant auth login` profile. The `claude-api` skill gives this as its
    default for credentials on the user's own machine. It is not used here: D-001 chose an API key, FR-006
    needs the service to know whether it is configured without making a call, and the Anthropic `ant` CLI is
    not installed on this machine. The README therefore documents `ANTHROPIC_API_KEY` in `.env` only (F-07).
- **Facts and sources.**
  - The SDK resolves `ANTHROPIC_API_KEY` first, then `ANTHROPIC_AUTH_TOKEN`, then a profile. Source: `claude-api`
    skill, "Authentication".
  - `command -v ant` → `/usr/bin/ant`, and `/usr/bin/ant -version` → `Apache Ant(TM) version 1.10.12`. This is
    the Java build tool, not the Anthropic CLI.
  - `.gitignore` already ignores `.env` and `.env.*` and keeps `.env.example`. Source: `.gitignore` in this repo.
  - `uv run --help` lists `--env-file <ENV_FILE>` ("Load environment variables from a `.env` file").

## R-08 Token counting and the context window

- **Decision.** The token exercise calls `client.messages.count_tokens(model=..., messages=[...])` and reads
  `input_tokens`. The context-window exercise reads the limit from `client.models.retrieve(model).max_input_tokens`,
  builds an input above it, shows the failed call, then sends one chunk that fits.
- **Rationale.** Token counts are model-specific, so the exercise counts with the model it will call. Reading the
  limit from the Models API keeps the exercise correct when the model setting changes.
- **Alternatives.** `tiktoken`: it is another vendor's tokenizer and undercounts Claude tokens.
- **Facts and sources.**
  - `count_tokens` call shape, and "Do not use `tiktoken`": `claude-api` skill, `shared/token-counting.md`.
  - Model objects carry `max_input_tokens` (the context window) and `max_tokens`. Source: `claude-api` skill,
    "Other API Surfaces", Models API.
  - The request size limit is 32 MB. Source: `claude-api` skill, "Document & File Input".
  - "Token counting is **free to use** but subject to requests per minute rate limits". Source:
    <https://platform.claude.com/docs/en/build-with-claude/token-counting> (fetched 2026-12-22), "Pricing and
    rate limits". This settles AV-04.
  - "If the input alone already exceeds the model's context window, the API returns a 400
    `invalid_request_error` ("prompt is too long") on every model." Source:
    <https://platform.claude.com/docs/en/build-with-claude/context-windows> (fetched 2026-12-22), "Context
    window overflow behavior". This settles the status-code half of AV-03. Neither that page nor the pricing
    page says whether such a request is billed.
- **Consequences for the plan.** With a 1M-token window the over-limit input is several megabytes of generated
  text. The mitigated call sends a small chunk (2,000 tokens by default) so its cost stays low. The exercise
  sizes the over-limit input with `count_tokens`, which is free, and sends the smallest input that exceeds
  `max_input_tokens`, once per run (F-11). Whether `count_tokens` answers for an input above the window is
  AV-10; if it does not, the exercise counts a sample below the limit and sizes the input from the tokens per
  repeated block, plus a margin of 1%.

## R-09 Embeddings

- **Decision.** `fastembed` with the model `BAAI/bge-base-en-v1.5` (revised 2026-12-22, D-012, which
  supersedes D-006; the first choice was `BAAI/bge-small-en-v1.5`), installed through a separate `exercises`
  dependency group that holds `fastembed` only. Cosine similarity and the ranking are written in plain Python
  (the `math` module) over lists of floats, and `fastembed` is imported inside the function that builds the
  embedder (revised 2026-12-22, F-01). NumPy is not a direct dependency.
- **Rationale.** D-002 fixes a local open-source model. This model is MIT-licensed (0.21 GB, 768 dimensions),
  and fastembed runs it on ONNX Runtime. On the unchanged `data/sentences.json` the small model (0.067 GB, 384
  dimensions) ranked 7 of 10 known pairs first, below SC-009, and this one ranked 9 of 10 (measured by T027 on
  2026-12-22). The model was changed after the small model's scores were seen; the data was not changed. The separate group keeps the model download and the
  heavier install out of the offline test path (NFR-005, NFR-006). The ranking test runs in the offline suite
  with fixed vectors, so the ranking code must import nothing from the `exercises` group; the data is 10 queries
  against a few dozen 768-dimension vectors, which plain Python handles in milliseconds.
- **Alternatives.** NumPy for the similarity, in the `dev` group: works, but adds a direct dependency for a
  dozen lines of arithmetic. `sentence-transformers` 6.3.0: works, but pulls in PyTorch, which is a much larger install
  for one exercise. A hosted embedding API: rejected by D-002.
- **Facts and sources.**
  - `BAAI/bge-small-en-v1.5` is a supported fastembed text model, dimension 384, size 0.067 GB, licence MIT.
    Source: <https://qdrant.github.io/fastembed/examples/Supported_Models/> (fetched 2026-12-21).
  - `BAAI/bge-base-en-v1.5` is a supported fastembed text model, dimension 768, size 0.21 GB, licence MIT.
    Source: `TextEmbedding.list_supported_models()` of fastembed 0.10.0, run on 2026-12-22. Its files measured
    218,540,167 bytes on disk (`results/embeddings.json`).
  - Versions and licences of fastembed and numpy: R-01 table.
  - `uv run --help` lists `--group <GROUP>` ("Include dependencies from the specified dependency group") and
    `--exact` ("Perform an exact sync, removing extraneous packages") as an option, so the exercise is run with
    `uv run --group exercises ...` and does not depend on an earlier `uv sync` (F-13).

## R-10 Sample advisories and their licence

- **Decision.** Sample documents and the labelled set come from the GitHub Advisory Database. Each file keeps
  its advisory id, and `data/ATTRIBUTION.md` names the source and licence. Labels are taken from the advisory's
  structured fields and checked by hand.
- **Added 2026-12-22 (G-12).** The OSV record of each advisory is kept as `data/advisories/osv/<id>.json`, and
  the text file is rendered from it with one fixed template: the summary as a title, then a line each for
  severity, package and ecosystem, affected version ranges, first patched version and CVE ids, each present
  only when the record holds the value, then the `details` text. This is what a reader of the advisory page
  sees. A label is kept only when the text states the value; where it does not, the label is the schema's
  empty value (`unknown`, an empty list or `null`). Without this, a label could name a value that the text
  never states, and field accuracy would measure the data and not the prompt.
- **Rationale.** D-003 fixes public security advisories. This source is public, licensed for reuse, and its
  structured fields give the expected values to score against.
- **Alternatives.** NVD records: usable, but the descriptions are one short paragraph and carry less to extract.
  Vendor advisory pages: mixed licences.
- **Facts and sources.**
  - The repository is licensed under CC-BY 4.0, and each advisory is a file in the Open Source Vulnerability
    (OSV) format. Source: <https://github.com/github/advisory-database> (fetched 2026-12-21).

## R-11 Tests, lint and CI

- **Decision.** `pytest` for tests and `ruff` for lint and format checks. A new workflow
  `.github/workflows/ci.yml` runs both on every pull request. The existing `secrets.yml` workflow is unchanged.
- **Rationale.** A-003. The test suite uses a fake model client, so CI needs no credential (A-004, NFR-005).
- **Facts and sources.**
  - Versions: R-01 table.
  - The existing workflow uses `actions/checkout@v4`, `permissions: contents: read`, and triggers on push to
    `main` and on pull requests. Source: `.github/workflows/secrets.yml` in this repo.
- **Consequences for the plan.** The uv setup action is third-party, so it is pinned to a commit SHA. The SHA is
  resolved by task T003 and recorded in a comment in `ci.yml`, not guessed here.
- **Added 2026-12-22 (G-02).** The pytest settings in `pyproject.toml` hold `pythonpath = ["."]` and
  `testpaths = ["tests"]`. The `exercises/` folder is at the repo root and is not part of the installed
  `foundations` package, and `uv run pytest` does not put the repo root on `sys.path` (R-15).

## R-12 Cost check for NFR-004

- **Decision.** Keep `claude-opus-5-6` at effort `low`, and make every live script print its token use and cost
  and write them to its result file, so the ceiling is checked against real numbers. `max_tokens` is a ceiling
  per reply (R-04) and is not used to hold cost down.
- **Estimate (not a measurement).** One full live run is about 87 billed model calls: 5 extraction calls, 40
  prompt-comparison calls, 40 hallucination calls and 2 context-window calls, one of which is the over-limit
  request (R-08, AV-03). Token counting is free (R-08) and the embedding exercise calls no API. The prompt
  comparison scores the first reply of each variant and makes no repair call (R-13). At about 1,200 input and
  250 to 350 output tokens per call, thinking included, that is about 105k input and 22k to 30k output tokens.
  At USD 4 and USD 20 per million tokens the run costs about USD 0.86 to USD 1.02.
- **Risk.** The estimate straddles the USD 1.00 ceiling in NFR-004. See plan.md, Risks, R1. D-004 leaves the
  choice to the user once the total is measured.
- **How the total is measured.** Every live script, `live_extract` included, writes `usage.cost_usd` to
  `results/<exercise>.json`; the value is 0 for token counting and embeddings. The service returns its token
  use in response headers so `live_extract` can record it (R-13, F-03).
- **Sources.** Prices: R-03. Call counts: SC-003, SC-010 and SC-011 in spec.md.

## R-13 Model client interface and what the service reports

- **Decision (2026-12-22, F-02, F-03).** `ModelClient` has two methods. `extract(system, document, schema)` is
  the structured call: `ClaudeClient` uses `client.messages.parse` with `output_format`. `complete(system, user)`
  is the plain-text call: `ClaudeClient` uses `client.messages.create` with no output format. Both return a
  `ModelReply`. The service uses only `extract`. The hallucination exercise and prompt variant `v1` use
  `complete`. The service returns the token use of a request in the response headers `X-Input-Tokens`,
  `X-Output-Tokens` and `X-Model-Calls`.
- **Rationale.** The earlier interface had one schema-bound method, so the free-text exercise and the variant
  with no schema enforcement had no call path. Two methods keep the structured path strict. Token counts are
  not sensitive, and headers leave the response body equal to the published schema (FR-003).
- **Alternatives.** One method with an optional schema: a single code path would have to behave in two ways.
  Reading usage from the service log in `live_extract`: couples a script to another process's stdout.
- **Facts and sources.** `client.messages.create(model=..., max_tokens=..., output_config={"effort": "low"},
  messages=[...])` call shape: `claude-api` skill, `python/claude-api/README.md`. The reply text is read from
  the `text` content blocks after checking `stop_reason`.
- **Consequences for the plan.** The prompt comparison scores the first reply of each variant with no repair
  attempt, so the schema-valid rate measures the prompt and not the repair. Variant `v1` output is parsed as
  JSON and then passed to the same validators as `v2`.

## R-14 Scoring the hallucination exercise

- **Decision (2026-12-22, D-007, F-05).** Both prompts tell the model to reply exactly `NOT_IN_CONTEXT` when it
  cannot answer. The baseline prompt supplies the context and asks the question. The grounded prompt adds one
  instruction: answer only from the supplied context. A-006 in spec.md is unchanged.
- **Amendment (2026-12-22, D-013).** The live run gave 0 of 24 unsupported answers with both prompts. SC-010
  now asks that the grounded rate is not higher than the baseline's; it asked for a lower rate. The prompts and
  the question set are unchanged.
- **Rationale.** With the sentinel named in only one prompt, the baseline rate was about 100% by construction.
  With the same sentinel in both, the only difference between the prompts is the grounding instruction, so the
  two rates measure what grounding changes.
- **Alternatives.** A wider string rule that accepts decline phrases, and leaving the prompts as planned: both
  offered to the user on 2026-12-22 and not chosen.

## R-15 Facts checked by probe on 2026-12-22

- **Decision (G-01, G-02, G-05, G-13).** `RequestContextMiddleware` catches an unexpected exception itself and
  sends the 500 response; the app registers no handler for `Exception`. The pytest settings add the repo root
  to the import path. The route declares its responses, and a test compares the generated OpenAPI document
  with the contract. The `dev` group holds `httpx2`, not `httpx`.
- **Rationale.** Each is the smallest change that makes a statement of the plan true: one log line and one
  `X-Request-Id` for every outcome (FR-009), an offline suite that imports the exercises (FR-016, SC-001), and
  a contract that a command can check.
- **Alternatives.** A handler for `Exception` on the app: it runs outside the middleware, so its response has
  no request id header and no log line. Packaging `exercises/` into the wheel: it would ship scripts as
  library code. `python -m pytest` in place of `pytest`: works, but every command and CI would have to
  remember it.
- **Facts and sources.** All from a scratch project outside the repo with fastapi 0.168.4, starlette 1.11.2 and
  pytest 9.2.0, run on 2026-12-22. The output is quoted in
  `analysis/cross-artifact-analysis-2026-12-22-2.md`, "Probe results".
  - A handler registered with `@app.exception_handler(Exception)` returns its 500 body, but a middleware added
    with `add_middleware` does not see that response and cannot add a header to it. The default `TestClient`
    re-raises the exception; `TestClient(raise_server_exceptions=False)` returns the 500.
  - A value that a pure ASGI middleware puts in `scope["state"]` is read by the route as `request.state`.
  - `uv run pytest` fails to import a top-level `exercises` module with `ModuleNotFoundError`;
    `uv run python -m pytest` imports it.
  - `app.openapi()` lists no response headers and gives 422 the default `HTTPValidationError` schema unless
    the route declares its responses.
  - `starlette/testclient.py` imports `httpx2` first and falls back to `httpx` with
    `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`.
    This settles AV-05.
  - httpx2 and pyyaml versions and licences: R-01 table (PyPI JSON, fetched 2026-12-22). `pyyaml` is in the
    `dev` group so the contract test can read `contracts/openapi.yaml`.

## Assumptions to verify

Each is checked by a named task before code depends on it. The result of each check is written to
`specs/001-ai-engineer-path/verification.md`, not to this file, so this file stays as it was when the plan
phase closed (F-08).

- **AV-01** `client.messages.parse()` accepts `output_config={"effort": "low"}` together with
  `output_format=Model`. Not shown in the fetched docs. Checked by T004.
- **AV-02** `client.beta.messages.parse()` exists and accepts `betas` and `fallbacks="default"` with
  `output_format`. The docs show `fallbacks` only on `client.beta.messages.create`. Checked by T004. If it does
  not hold, the service leaves fallback off and maps the refusal to `model_refused`.
- **AV-03** A request above the context window is not billed. The status code is settled (HTTP 400, R-08). The
  response to a 400 carries no usage, so this cannot be read from the response; it stays an assumption unless
  the user checks the usage page of the Console after T025. T025 limits the exposure by sending the smallest
  over-limit input once.
- **AV-04** Settled on 2026-12-22: `count_tokens` is free of charge (R-08).
- **AV-05** Settled on 2026-12-22: FastAPI's `TestClient` needs `httpx2`; plain `httpx` still works but is
  deprecated (R-15).
- **AV-06** OSV advisory files carry `aliases` (CVE ids), `summary`, `details` and `affected[].ranges[].events`
  with `introduced` and `fixed`. The repository page did not list these. Checked when the first sample is added (T021).
- **AV-07** `uv sync` installs the `dev` dependency group by default. `uv sync --help` shows `--no-dev`, which
  implies it; confirmed when the install command first runs (T001).
- **AV-08** The per-call token figures in R-12. Replaced by measured figures in T037.
- **AV-09** On Claude Opus 5.6, `max_tokens` caps thinking plus response text, as documented for Claude Opus 5
  (R-04). Checked by T004 from the `usage` of the spike call. The default of 16,000 is safe either way.
- **AV-10** `client.messages.count_tokens` returns a count for an input above the model's context window. Not
  stated in the fetched docs. Checked by T025, which has a fallback that does not depend on it (R-08).
