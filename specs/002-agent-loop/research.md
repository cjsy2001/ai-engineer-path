# Research: Agent loop

> seq: 002 · agent-loop · 2026-12-23 · input: spec.md (clarified 2026-12-23)

Every fact below names its source. Three kinds of source are used:

- **Reference**: the Claude API reference bundled with Claude Code 2.1.357 (the `claude-api` skill, cached
  2026-12-10), files `shared/tool-use-concepts.md`, `python/claude-api/tool-use.md`,
  `python/claude-api/README.md` and `shared/error-codes.md`. They point at
  <https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview> and
  <https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons>. The live pages were not
  fetched in this session.
- **SDK**: introspection of the installed `anthropic` 2.24.0 in this repo's environment (command output,
  2026-12-23).
- **Probe**: a scratch script run with this repo's Python 3.12.12 and pydantic 2.14.4 on 2026-12-23.

Anything not covered by one of these is listed under "Assumptions to verify" and has a task that checks it.

## R-01 Which surface: a manual loop on the Messages API

- **Decision.** The loop calls `client.messages.create` and handles every reply itself.
- **Rationale.** FR-027 asks for a loop written in this repo with no framework. The Reference names the manual
  loop as the right choice for human approval, custom logging and conditional execution, which are FR-014 to
  FR-016 and FR-022.
- **Alternatives.** (a) The SDK's beta Tool Runner (`client.beta.messages.tool_runner`): it writes the loop
  for you, and in Python a take-over from the loop does not stop the tool function, so a permission check
  could only sit inside each tool. (b) Managed Agents: Anthropic hosts the loop, which is the Reference's
  default for agents; it removes the thing this spec exists to build. Both rejected.

## R-02 How the API expresses tools, calls and results

Source: Reference, and SDK for the field names.

- A **tool definition** is `{"name", "description", "input_schema"}`, where `input_schema` is a JSON Schema
  object. SDK `ToolParam` also accepts `strict`, `cache_control` and others; none is used here.
- A reply that asks for tools has `stop_reason == "tool_use"` and one or more content blocks of type
  `tool_use` with the fields `id`, `name` and `input` (SDK: `ToolUseBlock`). `input` is already a parsed
  object.
- **Tools run only when `stop_reason` is `tool_use`.** At any other stop reason a `tool_use` block in the
  content can be incomplete and must not run (Reference, "When output doesn't match the schema").
- The loop appends the assistant turn as the **whole** `response.content`, unchanged, then one `user` message
  holding one `tool_result` block per call: `{"type": "tool_result", "tool_use_id", "content", "is_error"}`
  (SDK: `ToolResultBlockParam`).
- **Several calls in one reply** are the default. All results go back in a **single** user message
  (Reference, "Multiple tool calls"). This is FR-005.
- A failed call is returned with `is_error: true` and a message; it is never dropped (Reference).
- `tool_choice` defaults to `auto`. On claude-opus-5-6 the forced forms `any` and `tool` return a 400, so the
  loop never sends `tool_choice` (Reference, "Tool Choice Options").
- **Decision: `strict` is not set on the tools.** With `strict: true` the API guarantees schema-valid
  arguments, so the loop's own validation (FR-008) would never be exercised by a live run, and replies can
  end with the extra stop reason `schema_enforcement_failed`. The loop validates every call itself in both
  cases. Alternative: strict tools plus local validation; rejected for this spec, noted for spec 005.

## R-03 Stop reasons and how each ends or continues a run

Source: SDK `StopReason` literal: `end_turn`, `max_tokens`, `stop_sequence`, `tool_use`, `pause_turn`,
`refusal`, `model_context_window_exceeded`, `schema_enforcement_failed`.

| API stop reason | Loop action | Run stop reason (FR-021) |
|---|---|---|
| `tool_use` | handle the calls, continue | (none yet) |
| `end_turn` | take the text blocks as the answer | `completed` |
| `refusal` | read no content, run no tool | `refused` |
| `max_tokens`, `model_context_window_exceeded`, `schema_enforcement_failed`, `pause_turn`, `stop_sequence`, any unknown value | run no tool | `model_error`, with the API value as detail |

- `pause_turn` belongs to server-side tools (Reference); this spec defines none, so it is treated as an error.
- Two edge cases. A reply with `stop_reason == "tool_use"` and no `tool_use` block ends as `model_error` with
  the detail `tool_use_without_calls`: there is nothing to answer, and an empty user message would be
  rejected. A reply with `end_turn` and no text block ends as `completed` with an empty answer, and the
  command prints "no answer".
- **Refusal (A-008).** The provider signals a refusal with `stop_reason == "refusal"` and HTTP 200
  (Reference). That is the only signal a program can check. A reply in which the model declines in plain text
  ends as `completed` with that text; the scenario checks (A-012) look at the answer, not at the stop reason
  alone. Spec A-008 was amended to this meaning under D-018.
- **Decision: no server-side fallback.** The Reference recommends opting in to `fallbacks` for
  claude-opus-5-6. Spec 001 verified the call shape (its verification.md, AV-02) and left it off. In a tool
  loop the conversation holds thinking blocks that no earlier model reads (R-04), so a fallback would run
  without them. The loop ends with `refused` instead. Revisit in spec 007.

## R-04 Thinking blocks and the append-only rule

Source: Reference (SKILL summary for Claude Opus 5.6, `shared/error-codes.md`).

- On claude-opus-5-6 thinking cannot be turned off; `output_config.effort` is the control and its API default
  is `medium`. `budget_tokens` and sampling parameters return a 400. The loop sends `output_config={"effort":
  ...}` and no `thinking` field.
- Thinking blocks come back in `response.content` and must be **passed back unchanged**. They are tied to the
  model, the account and the conversation. If the system prompt, the tool list or an earlier message changes
  after a thinking block was produced, the next request fails with a 400.
- **Consequence for the design.** The conversation is append-only: the system prompt and the tool list are
  fixed for a run (this is also FR-018), an assistant turn is stored as received, and a tool result is cut to
  size (FR-020) **before** it is first sent, never afterwards. Tool definitions are emitted in registration
  order so the list is byte-stable.
- **Decision: effort defaults to `low`**, as in spec 001 (D-004), read from `AGENT_EFFORT`. The Reference
  suggests starting at `medium` on this model; `low` is chosen for cost (R-11) and is an assumption to
  confirm at the first live run (AV-06).

## R-05 Model errors, and who retries

Source: SDK class tree (command output) and Reference `shared/error-codes.md`.

```
APIError
├── APIConnectionError
│   └── APITimeoutError
└── APIStatusError
    ├── RateLimitError (429)
    ├── InternalServerError (>= 500)
    │   ├── ServiceUnavailableError (503), DeadlineExceededError (504), OverloadedError (529)
    ├── BadRequestError (400), AuthenticationError (401), PermissionDeniedError (403),
    │   NotFoundError (404), ConflictError (409), UnprocessableEntityError (422)
```

SDK constants: `DEFAULT_MAX_RETRIES = 2`, `INITIAL_RETRY_DELAY = 0.5`, `MAX_RETRY_DELAY = 8.0`.

- **Decision: the loop owns the retry and the SDK's is switched off** (`max_retries=0` on the client the loop
  uses). FR-011 asks for a configured number of attempts and a growing delay, SC-009 must be testable with
  the scripted fake, and the trace must show the attempts (FR-022). With both layers on, one failing call
  could be sent `3 × 3` times.
- **Transient (A-006):** `APITimeoutError`, `APIConnectionError`, `RateLimitError`, `InternalServerError` and
  its subclasses. The real client maps them to `TransientModelError`. Every other `APIStatusError` maps to
  `PermanentModelError` and is not retried.
- **Delay:** `0.5 × 2^(attempt − 1)` seconds, capped at 8, the SDK's own figures. No jitter, so tests are
  exact. The `retry-after` header is not read; noted as a limit, not built.
- The Reference advises against a retry loop around the SDK because it doubles the requests. That is the
  reason the SDK's retry is set to 0 here and not left on.
- **Alternative:** keep the SDK retry as spec 001 does (its R-06) and add none. Rejected: the retry would be
  invisible to the fake, the trace and the tests.

## R-06 Tool input schema and validation

Source: Probe.

- **Decision: a tool's input schema is a Pydantic model** with `extra="forbid"`. The registry sends
  `Model.model_json_schema()` as `input_schema` and validates a call with
  `Model.model_validate(input, strict=True)`. No new dependency.
- Probe results: the generated schema has `"type": "object"`, `"additionalProperties": false` and a
  `required` list. A missing field gives error type `missing`, a wrong type `string_type` or `int_type`, an
  extra field `extra_forbidden`, each with the field path. In the default (lax) mode the string `"12"` is
  accepted for an `int`; with `strict=True` it is refused. FR-008 asks that a wrongly typed parameter is
  refused, so strict mode is used.
- Input models use `str`, `int`, `bool` and lists of these only, to keep strict mode predictable.
- "Not a valid schema" at registration (FR-002) means one of eight cases: the input model is not a
  `BaseModel` subclass; it does not forbid extra fields; its JSON Schema is not of type `object` (for example
  a `RootModel` over a list); the description is empty; the name does not match `^[a-z][a-z0-9_]{0,63}$`; a
  side-effecting tool is flagged retryable; a name in `path_params` is not a field of the input model; or
  `path_params` is set and `path_root` is not. The last two keep a misspelt path argument from skipping the
  policy's path check (R-08).
- **Alternative:** hand-written JSON Schema checked with the `jsonschema` package. Rejected: a new
  dependency, and two descriptions of each tool to keep in step.

## R-07 Handler timeout

Source: Probe, and <https://docs.python.org/3.12/library/threading.html#thread-objects>.

- **Decision:** each handler call runs in a daemon thread; the loop waits `join(timeout)` and reports
  `timed_out` when the thread is still alive.
- Probe: with `concurrent.futures`, `future.result(timeout=0.05)` raised `TimeoutError` after 0.05 s, the
  worker was still running and `cancel()` returned False. **Python cannot stop a running thread.** A pool
  thread would also be joined at interpreter exit, so a hung handler would hang the process; a daemon thread
  is not joined.
- **Consequence.** A timed-out handler may still finish. For a side-effecting tool the error result says so
  ("timed out; the action may still have taken effect"), and the call is never retried (FR-012). A timeout is
  not retried for read-only tools either, because the first attempt is still running.
- **Alternative:** run handlers in a subprocess that can be killed. Rejected as out of proportion for
  file-reading tools; noted for spec 007.

## R-08 Path confinement

Source: Probe.

- **Decision:** `confine(root, relative)` computes `(root.resolve() / relative).resolve()` and refuses the
  path unless `is_relative_to(root.resolve())`. It is called by the permission check for every argument a
  tool declares as a path, and again inside the handler before the file is opened.
- Probe results inside a temporary root: `ok.txt` and `sub/../ok.txt` accepted; `../secret.txt`,
  `/etc/passwd` and a symbolic link pointing outside the root refused; `missing/new.txt` accepted (a new file
  inside the root).
- **Limit.** The check and the open are two steps, so a link swapped in between is not caught. On a
  single-user development machine this is accepted and stated in the note; it is a subject for spec 007.

## R-09 Permission policy and approval

- **Decision.** A policy is an ordered tuple of rules, first match wins, no match means deny (FR-014). A rule
  matches a tool name or a side-effect class and gives allow, deny or ask. Path confinement (R-08) is
  evaluated first and is not a rule a policy can leave out.
- The default policy is built from the registry: allow for each read-only tool, ask for each side-effecting
  tool (FR-017, NFR-004).
- An ask goes to an approver (D-015): a pre-approved set of tool names given on the command line, then a
  terminal prompt when standard input is a terminal, whose default answer is deny; otherwise deny.
- The prompt shows arguments that the model wrote, so they are untrusted text on the approver's terminal.
  They are printed as `json.dumps(arguments, ensure_ascii=True)` cut to 500 characters. JSON escapes every
  control character (U+0000 to U+001F) and `ensure_ascii` escapes everything above ASCII, so an argument
  cannot move the cursor or redraw the line the approver reads
  (<https://docs.python.org/3.12/library/json.html#json.dumps>).
- Policy, rules and registry are immutable once the run starts (FR-018): frozen dataclasses and a registry
  that refuses `register` after `freeze()`.
- **Alternative:** a policy file in YAML. Rejected: nothing in this spec needs it, and it adds a parser on
  the trust boundary.

## R-10 Package, interface and reuse of spec 001

- **Decision (A-001, A-003).** New package `src/agentloop/` in the same project; `pyproject.toml` lists it
  beside `src/foundations`. It defines its own `AgentModel` interface with one method, `respond(system,
  messages, tools)`, a real `ClaudeAgentModel` and a `ScriptedModel` fake. Nothing under `src/foundations/`
  changes (NFR-010), and `agentloop` does not import `foundations`.
- Settings follow spec 001's pattern (its R-07): environment only, prefix `AGENT_`, no `env_file`, the key
  as `ANTHROPIC_API_KEY`.
- The scenario script lives in `exercises/` and reuses `exercises/_common.py` for the price table, the cost
  and the result file. Tests import it through the existing `pythonpath = ["."]`.
- Tests go in `tests/agentloop/` with file names that are unique across `tests/`, because the folder has no
  `__init__.py` and pytest's default import mode needs unique base names. The root `tests/conftest.py`
  already removes the credential and blocks sockets for every test.
- **Alternative:** extend `foundations.llm.ModelClient` with a third method. Rejected: it would change spec
  001's interface and its fake.

## R-11 Limits and the cost estimate (not measured)

Prices: claude-opus-5-6 at USD 4 per million input tokens and USD 20 per million output tokens
(<https://platform.claude.com/docs/en/about-claude/pricing>, read 2026-12-21, spec 001 research R-03; the
Reference table of 2026-12-10 agrees).

Sizes: the 24 advisory texts total 29,550 bytes (`wc -c data/advisories/*.txt`), about 1,230 bytes each.

Estimate for one scenario task, **not measured**:

| Item | Figure | Basis |
|---|---|---|
| Model calls per task | 4 | list or search, read, read or compare, answer |
| Input tokens per call | 2,500 on average | system prompt and five tool definitions (about 1,000), plus a conversation that grows by one advisory (about 400) per step |
| Output tokens per call | 400 | thinking at effort `low` plus a tool call or a short answer |
| Cost per task | USD 0.072 | `4 × (2,500 × 4 + 400 × 20) / 1,000,000` |
| Cost of 8 tasks | USD 0.58 | under the USD 1.00 ceiling of NFR-005 |

Working defaults (A-005):

| Setting | Default | Basis |
|---|---|---|
| `AGENT_MAX_STEPS` | 10 | spec A-005 |
| `AGENT_MAX_CONSECUTIVE_ERRORS` | 3 | spec A-005 |
| `AGENT_MODEL_ATTEMPTS` | 3 | spec A-005 |
| `AGENT_TOOL_ATTEMPTS` | 2 | spec A-005 |
| `AGENT_TOOL_TIMEOUT_SECONDS` | 10 | spec A-005 |
| `AGENT_TOKEN_BUDGET` | 60,000 (input plus output, summed over the run) | about five times the estimate of 11,600 per task; caps one run near USD 0.30 |
| `AGENT_TIME_LIMIT_SECONDS` | 120 | estimate only |
| `AGENT_MAX_RESULT_CHARS` | 8,000 | larger than any sample file: the largest advisory text is 2,858 bytes and the largest OSV record 4,297 (`wc -c data/advisories/*.txt data/advisories/osv/*`). No sample file is cut in a normal run; the cut is exercised by a test with a small limit |
| `AGENT_MODEL_TIMEOUT_SECONDS` | 60 | per model call |
| `AGENT_MAX_TOKENS` | 16,000 | the Reference's default for non-streaming requests |
| `AGENT_SCENARIO_COST_CEILING_USD` | 1.00 | the ceiling of NFR-005; the scenario script stops the set when the running cost reaches it (R-14) |

The estimate table, the token budget, the time limit and effort `low` are assumptions to confirm at the first
live runs (AV-05, AV-06, AV-07). The other settings are plain defaults: no success criterion depends on them
and no task confirms them.

Other numeric criteria:

- **NFR-007 (suite under 60 s).** Measured basis: spec 001's suite ran 449 tests in 3.94 s (spec 001
  verification.md, final review, 2026-12-22). This spec adds offline tests with no real sleep except one
  0.05 s handler timeout.
- **SC-001 (at least 40 tests for this spec).** A floor under this spec's control (A-010); the test files
  listed in plan.md hold more than 40 cases.

## R-12 What counts as a step, and what happens at a limit

- **A step is one model call.** SC-003 (two tool turns and an answer are three model calls) and SC-005
  (limit N means exactly N model calls) fix this.
- A limit is reached when the count is equal to or above the setting (`>=`), as FR-007 states. When more than
  one limit is reached at the same check, the reason is the first of steps, tokens, time.
- Limits are checked **before each model call** (steps, tokens, time) and **after each model reply, before
  its tools run** (tokens, time, and steps: when the reply of the last allowed step asks for tools). When a
  limit ends the run, the tool calls of that last reply are **not executed**: their results could never be
  sent, and a side effect nobody reads is the worse outcome. The trace records them as `not_run`.
- The consecutive-error count (FR-013, A-007) is per tool call, in order, and resets on a successful result.
  When it reaches the limit inside a turn, the remaining calls of that turn are `not_run` and the run ends
  with `repeated_failure`.

## R-13 Trace (A-015)

- **Decision.** The trace is a list of records in memory, and optionally a JSON Lines file under
  `.agent/traces/<run_id>.jsonl` (gitignored). The `Trace` object mints the `run_id` when it is created, so
  the command can create and name the file before the run starts. `trace` is a required argument of
  `run_agent`: the caller always holds the trace, and `RunResult.run_id` is the trace's id. A tool-call record holds the tool name, the arguments (cut to
  `AGENT_MAX_RESULT_CHARS`), the decision and rule, the outcome, attempts, latency, and the size of the
  result and whether it was cut. **Result text is not recorded.** The credential never enters a conversation
  or a record; SC-014 asserts its absence.
- Rationale: arguments are what a reviewer needs to judge a permission decision; result text can be large
  and is file content.

## R-14 Scenario checks (A-012)

- A scenario row holds the task, the tools pre-approved for it, and a list of checks. Check kinds:
  `stop_reason_in`, `answer_contains_all`, `answer_contains_any`, `tool_called`, `file_exists`,
  `file_absent`. A scenario succeeds when every check holds.
- `tool_called` holds when at least one call to the named tool **reached its handler**: a `tool_call` record
  of the run's trace with that tool and the outcome `ok`, `failed` or `timed_out`. A call that was asked for
  and denied does not count. The script reads it from the trace it passed to `run_agent`.
- **Cost stop.** One run that reaches its token budget costs at least USD 0.24 (60,000 input tokens), so
  eight such runs would pass the ceiling of NFR-005. Before each scenario the script compares the running
  cost with `AGENT_SCENARIO_COST_CEILING_USD`; when it is reached, the remaining scenarios are written as
  rows with `not_run: true` and `success: false`, and the file is still written. The overshoot is at most
  one run.
- The system prompt tells the model to reply `NOT_IN_DATA` when the tools do not hold the answer, so the
  "unknown fact" scenarios can be checked by string, as spec 001 did with `NOT_IN_CONTEXT` (D-007).
- Each scenario runs with its own empty notes directory, so one task's file cannot satisfy another's check.

## R-15 Dependencies and CI

- No new dependency. `uv.lock` does not change in content; `pyproject.toml` gains the second package path.
- `.github/workflows/ci.yml` already runs `ruff check .`, `ruff format --check .` and `pytest` over the whole
  repo on every pull request, so FR-029 needs no workflow change. A test asserts that no agent framework is
  named in `pyproject.toml` or `uv.lock` (SC-018).

## Assumptions to verify

Results go to `specs/002-agent-loop/verification.md`, not to this file.

| Id | Assumption | Verified by |
|---|---|---|
| AV-01 | `messages.create` on claude-opus-5-6 accepts `tools` together with `output_config={"effort": "low"}`, and replies with `stop_reason == "tool_use"` and `tool_use` blocks carrying `id`, `name`, `input` | live spike task |
| AV-02 | Passing `response.content` back unchanged (thinking blocks included) with a `tool_result` user message is accepted, with the system prompt and tools unchanged | live spike task |
| AV-03 | A `tool_result` with `is_error: true` is accepted and the model continues | live spike task |
| AV-04 | A tool name matching `^[a-z][a-z0-9_]{0,63}$` is accepted by the API | live spike task |
| AV-05 | Token budget 60,000 and time limit 120 s leave room for a normal task (A-005) | live spike task records tokens and seconds per call; first single-task run confirms |
| AV-06 | Effort `low` is enough for the scenario tasks | first scenario run |
| AV-07 | A full scenario run costs under USD 1.00 (A-009) and at least 6 of 8 scenarios succeed (A-011) | first scenario run |
| AV-08 | `usage.input_tokens + usage.output_tokens` of each reply is the figure to sum for the budget when no caching is used (`cache_*` fields are 0) | live spike task |
