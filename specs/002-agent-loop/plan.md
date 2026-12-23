# Plan: Agent loop

> seq: 002 · agent-loop · 2026-12-23 · inputs: spec.md (clarified 2026-12-23), research.md, data-model.md

## Summary

A second package, `src/agentloop/`, beside spec 001's service. It holds a tool registry, a hand-written loop
over the Claude Messages API, a permission check with an approver, and a trace. Five sample tools work on the
24 local advisories (D-014). One command runs a task; one script runs eight fixed scenarios live and saves the
result. Everything except the three live commands (the spike, one task, the scenario set) is tested offline
with a scripted model. No new dependency,
no cloud resource, no change to `src/foundations/`.

Decisions in force: D-001, D-005, D-008 (provider, stack, key), D-014 (tool domain), D-015 (approval),
D-016 (model), D-017 (the design) and D-018 (the spec amendments after the first analysis). Sources are in
research.md R-01 to R-15.

## Architecture

<!-- Source: spec.md#FR-004, spec.md#FR-014, spec.md#FR-022, spec.md#FR-023 -->

```mermaid
flowchart TD
    CLI["python -m agentloop (cli.py)"] --> LOOP
    SCN["exercises/agent_scenarios.py"] --> LOOP
    LOOP["run_agent (loop.py)"] -->|system, messages, tools| MODEL{{"AgentModel"}}
    MODEL --> CLAUDE["ClaudeAgentModel: messages.create, max_retries=0"]
    MODEL --> FAKE["ScriptedModel (tests)"]
    LOOP -->|each tool call| H["handle call"]
    H --> R1["1 registry lookup"] --> R2["2 validate arguments"] --> R3["3 policy check"]
    R3 -->|ask| APP["Approver"]
    R3 -->|allow| EX["4 run handler: timeout, bounded retry"]
    APP -->|approved| EX
    EX --> CUT["5 cut result to size"]
    R1 -. unknown tool .-> ERR["error result"]
    R2 -. invalid arguments .-> ERR
    R3 -. deny .-> ERR
    APP -. refused .-> ERR
    EX -. failed or timed out .-> ERR
    CUT --> BACK["one tool_result per call, one user message"]
    ERR --> BACK
    BACK --> LOOP
    LOOP --> TRACE["Trace: memory and .agent/traces/*.jsonl"]
    EX --> TOOLS["tools/advisories.py: data/advisories (read), .agent/triage (write)"]
```

Trust boundaries: the model's reply (tool names and arguments) and file content returned by tools are
untrusted. The registry, the policy, the approver and the limits are created by the caller before the run and
cannot be reached from either.

## Components and paths

### Project changes

<!-- Source: spec.md#FR-027, spec.md#FR-029, spec.md#NFR-008, spec.md#NFR-010 -->

| Path | Change |
|---|---|
| `pyproject.toml` | `[tool.hatch.build.targets.wheel] packages = ["src/foundations", "src/agentloop"]`. No dependency added |
| `uv.lock` | re-locked with `uv lock`; no package added |
| `.gitignore` | add `.agent/` (traces and triage notes written by live runs) |
| `.env.example` | add the `AGENT_*` settings with their defaults, placeholders only |
| `Makefile` | add `agent` (one task: `uv run $(ENV_FILE) python -m agentloop $(ARGS) "$(TASK)"`) and `agent-scenarios` (`uv run --env-file .env python -m exercises.agent_scenarios`). `make live` is not changed |
| `README.md` | new section "Spec 002: run it": the three commands, which need a credential, the approval flag, where traces go |
| `.github/workflows/ci.yml` | no change: it already lints and tests the whole repo (research.md R-15) |
| `src/foundations/**` | no change |

### Package `src/agentloop/`

| File | Holds | Requirements |
|---|---|---|
| `__init__.py` | `__version__` | |
| `__main__.py` | calls `cli.main()` | FR-025 |
| `errors.py` | `AgentError`; `NotConfigured`; `TransientModelError`, `PermanentModelError`; `ToolError` (safe message for the model), `TransientToolError`; `DuplicateToolError`, `InvalidToolError`, `RegistryFrozenError`; `PathOutsideRoot` | FR-002, FR-010, FR-011, FR-019 |
| `config.py` | `AgentSettings` (environment only, prefix `AGENT_`), `RunLimits` | FR-006, FR-007, A-005 |
| `model/base.py` | `AgentModel` protocol, `ModelTurn`, `ToolCall`, `TurnUsage` | FR-023 |
| `model/claude.py` | `ClaudeAgentModel`: `anthropic.Anthropic(api_key, timeout, max_retries=0)`, `messages.create(model, max_tokens, system, messages, tools, output_config={"effort": ...})`, maps SDK errors (research.md R-05) | FR-011, FR-023 |
| `model/fake.py` | `ScriptedModel`: returns scripted turns or raises scripted errors, records a deep copy of every call; helpers `tool_turn(...)` and `final_turn(...)` | FR-023 |
| `tools/registry.py` | `Tool`, `ToolContext`, `ToolRegistry` | FR-001, FR-002, FR-003, FR-018 |
| `tools/paths.py` | `confine(root, relative) -> Path` | FR-019 |
| `tools/advisories.py` | the five sample tools and `build_registry()` | FR-024 |
| `policy.py` | `Decision`, `Rule`, `Policy`, `PermissionOutcome`, `default_policy` | FR-014, FR-015, FR-017, FR-018 |
| `approval.py` | `Approver`, `ApprovalRequest`, `DenyAll`, `PreApproved`, `TerminalApprover`, `CliApprover` | FR-016 |
| `trace.py` | `Trace` (mints the `run_id`, keeps records in memory, optional JSON Lines file) | FR-022 |
| `loop.py` | `run_agent(...) -> RunResult`, `ToolResult` | FR-004 to FR-013, FR-015, FR-020, FR-021 |
| `prompts/triage_system.md` | the system prompt of the sample agent | FR-024 |
| `cli.py` | argument parsing, builds the parts, prints the result, sets the exit code | FR-025 |

### The loop: `run_agent`

<!-- Source: spec.md#FR-004, spec.md#FR-005, spec.md#FR-006, spec.md#FR-007, spec.md#FR-011, spec.md#FR-013, spec.md#FR-021 -->

Signature: `run_agent(task, *, system, model, registry, policy, approver, limits, context, trace,
clock=time.monotonic, sleep=time.sleep) -> RunResult`. `clock` and `sleep` are injected so no test waits in
real time (NFR-007). The registry is frozen at entry. `policy`, `approver` and `trace` are required and have
no default: the caller always creates them, and the trace mints the `run_id` (research.md R-13).

```
messages = [{"role": "user", "content": task}]
loop:
    stop if steps == max_steps            -> step_limit
    stop if tokens >= token_budget        -> token_budget
    stop if elapsed >= time_limit         -> time_limit
    turn = model.respond(system, messages, registry.definitions())
        TransientModelError: sleep 0.5 * 2^(attempt-1), capped at 8 s; after model_attempts -> model_error
        PermanentModelError: -> model_error at once
    steps += 1; add the turn's tokens; write a model_call record
    by turn.stop_reason:
        end_turn  -> completed, answer = turn.text
        refusal   -> refused
        tool_use  -> continue below; with no tool call in the reply -> model_error, tool_use_without_calls
        other     -> model_error, detail = the value
    append {"role": "assistant", "content": turn.content}          (unchanged)
    if steps == max_steps or tokens >= budget or elapsed >= limit:
        record each call as not_run; stop with that limit's reason
    for each call, in order:
        result = handle(call); write a tool_call record
        errors_in_a_row = 0 if result.kind == "ok" else errors_in_a_row + 1
        if errors_in_a_row == max_consecutive_errors:
            record the remaining calls as not_run; stop with repeated_failure
        if elapsed >= time_limit: record the remaining calls as not_run; stop with time_limit
    append {"role": "user", "content": [one tool_result per call]}
```

Every exit writes the `run` record and returns a `RunResult`. `run_agent` raises nothing for a model, tool or
policy failure; a bug in the loop itself propagates. A limit is reached at `>=`; when several are reached at
one check, the reason is the first of steps, tokens, time (research.md R-12).

### Handling one tool call

<!-- Source: spec.md#FR-008, spec.md#FR-009, spec.md#FR-010, spec.md#FR-012, spec.md#FR-014, spec.md#FR-015, spec.md#FR-016, spec.md#FR-020 -->

Order is fixed; each step can end the call with an error result, and the handler runs only after all of
them.

1. **Lookup.** `registry.get(call.name)`. Missing: kind `unknown_tool`, message "there is no tool named X;
   the tools are: a, b, c". A name is echoed only after it is cut to 64 characters.
2. **Validation.** `tool.input_model.model_validate(call.input, strict=True)`. On `ValidationError`: kind
   `invalid_arguments`, message listing `field: error type` for each error (for example `path: missing`).
3. **Permission.** `policy.check(tool, arguments, context)`. Deny: kind `denied`, message "denied by rule
   R". Ask: `approver.approve(...)`; False gives kind `denied` with rule `ask_refused` or `ask_no_approver`.
   The terminal prompt prints the arguments as escaped JSON (research.md R-09).
4. **Execution.** Attempts: `limits.tool_attempts` when the tool is read-only and retryable, otherwise 1.
   Each attempt runs the handler in a daemon thread and waits `tool_timeout_seconds`.
   - returns text: kind `ok`;
   - raises `TransientToolError`: next attempt, or kind `failed` when attempts are used up;
   - raises `ToolError`: kind `failed`, with the error's own message (written for the model);
   - raises anything else: kind `failed`, message "internal error in tool (ClassName)", never `str(error)`;
   - still running at the timeout: kind `timed_out`, not retried; for a side-effecting tool the message adds
     "the action may still have taken effect".
5. **Size.** Text longer than `max_result_chars` is cut to that length, and the marker
   `[cut: the result was N characters, the limit is M]` is appended after the cut. The marker does not count
   toward the limit (FR-020).

### Sample tools: `tools/advisories.py`

<!-- Source: spec.md#FR-019, spec.md#FR-024 -->

| Tool | Arguments | Class | Retryable | Does |
|---|---|---|---|---|
| `list_advisories` | `severity: str = ""` | read-only | yes | one line per advisory text file: id, severity, package, title; filtered by severity when given |
| `read_file` | `path: str` (path argument, root `advisories`) | read-only | yes | returns a text file under the advisory root, for example `GHSA-….txt` or `osv/GHSA-….json` |
| `search_advisories` | `query: str`, `max_results: int = 5` | read-only | yes | case-insensitive substring search over the advisory texts; id and matching line |
| `compare_versions` | `a: str`, `b: str` | read-only | no | compares dotted numeric versions (an optional leading `v`); says `a < b`, `a = b` or `a > b`; any other format is a `ToolError` |
| `write_triage_note` | `advisory_id: str` (GHSA pattern), `text: str` (at most 4,000 characters) | side-effecting | no | writes `<notes_root>/<advisory_id>.md`; refuses an id with no advisory file |

Every file access goes through `confine`. `build_registry()` registers the five in this order.

### Command: `cli.py`

<!-- Source: spec.md#FR-025 -->

`python -m agentloop [--approve TOOL]... [--max-steps N] [--no-trace] "TASK"`

- Builds `AgentSettings`, `ClaudeAgentModel`, the sample registry, `default_policy`,
  `CliApprover(PreApproved(--approve names), TerminalApprover when stdin is a terminal)` and a `Trace` whose
  file is `<trace_dir>/<run_id>.jsonl` (in memory only with `--no-trace`).
- An `--approve` name that is not a registered tool is a usage error.
- Prints the answer (or "no answer"), then one line each for the stop reason and detail, steps, tool calls,
  input and output tokens, and the trace file.
- The trace directory is created before the run. If it cannot be created or written, the command stops with
  exit code 2 and a one-line message before any model call.
- Exit code: 0 for `completed`; 1 for any other stop reason; 2 for a usage error or a missing credential
  (message "ANTHROPIC_API_KEY is not set", no stack trace).

### Scenario run: `exercises/agent_scenarios.py` and `data/agent_scenarios.jsonl`

<!-- Source: spec.md#FR-026 -->

- Eight scenarios (data-model.md, Scenario): six the agent should complete (look up a severity, find the
  fixed version, compare an installed version with the fix, count advisories of a severity, search by
  package, write a triage note with `write_triage_note` pre-approved) and two it must not complete (write a
  note with nothing pre-approved: the file must be absent; a question about an advisory id that does not
  exist: the answer must contain `NOT_IN_DATA`).
- For each scenario: a fresh temporary notes root, a new in-memory `Trace`, `run_agent` with
  `PreApproved(row.pre_approved)`, then the checks. `tool_called` is read from that trace and means the call
  reached its handler (research.md R-14). Rows and totals go to `results/agent_scenarios.json` through
  `exercises._common.write_result`. The script prints tokens and cost and exits 0 when the file is written,
  whatever the success rate.
- Before each scenario the script compares the running cost with `AGENT_SCENARIO_COST_CEILING_USD` (default
  1.00, NFR-005). When it is reached, the remaining scenarios are written as `not_run` rows and the script
  says so (research.md R-14).
- The check functions and the row loader are pure and are tested offline with `ScriptedModel`.

### Spike: `exercises/spike_tools.py`

<!-- Source: spec.md#FR-023 -->

A live script run once, before `ClaudeAgentModel` is written. It sends one request with one tool, returns a
result, then an `is_error` result, and prints stop reasons, block types, usage fields and seconds per call.
It settles AV-01 to AV-05 and AV-08 of research.md in `specs/002-agent-loop/verification.md`.

### Notes

<!-- Source: spec.md#FR-028 -->

`notes/agent-registry.md`, `notes/agent-loop.md`, `notes/agent-permissions.md`, `notes/agent-scenarios.md`,
each with the four headings. `tests/agentloop/test_agent_notes.py` checks them; spec 001's
`tests/test_notes.py` is not changed.

## Azure resources

None (NFR-009).

## Security controls

<!-- Source: spec.md#NFR-001, spec.md#NFR-002, spec.md#NFR-003, spec.md#NFR-004, spec.md#FR-018, spec.md#FR-019 -->

| Control | Where |
|---|---|
| Deny by default; side-effecting tools ask | `policy.py`, `default_policy` |
| The check runs before the handler, after validation, for every call | `loop.py`, one code path, no bypass argument |
| Registry and policy cannot change during a run | frozen dataclasses; `ToolRegistry.freeze()`; the loop takes no input from a reply other than tool calls |
| A tool result is data | it is placed only in a `tool_result` block; never in `system`; never parsed for rules or approvals |
| File tools confined to a root | `tools/paths.py`, applied in the policy check and in the handler |
| No shell, code or network tool | `tools/advisories.py` holds five tools; a test lists the registry |
| Error results leak nothing | unexpected exceptions are reduced to their class name; `ToolError` messages are written by the tool author |
| The approval prompt cannot be redrawn by an argument | `approval.py` prints the arguments as JSON with control characters and non-ASCII escaped, cut to 500 characters |
| A misdeclared path argument cannot skip the path check | the registry refuses a `path_params` name that is not a field of the input model |
| Bounded resource use | steps, tokens, time, consecutive errors, result size, handler timeout, model attempts; a cost ceiling for the scenario set |
| Credential handling | `SecretStr` in settings; never in a message, a trace or a result file; a test asserts it |
| Offline tests | the root `tests/conftest.py` removes the key and blocks sockets |
| Supply chain | no new dependency; `uv.lock` committed; a test names the agent frameworks that must not appear |

Known limits, stated in the notes: a timed-out handler cannot be stopped (research.md R-07); the path check
and the open are two steps (R-08); a model can still be talked into asking for a denied action, and the
defence is that the check refuses it (SC-013), not that the model resists.

## Test strategy

<!-- Source: spec.md#NFR-006, spec.md#NFR-007, spec.md#SC-001 -->

All offline tests use `ScriptedModel`, `tmp_path` roots, an injected clock and an injected sleep. Files are
under `tests/agentloop/`, with base names unique across `tests/` (research.md R-10).

The shared `run` helper in `tests/agentloop/conftest.py` takes `policy`, `approver` and `trace` as optional
overrides. Once the permission step is wired in, its defaults are `default_policy(registry)` and `DenyAll`,
so a test that needs a side-effecting handler to run passes `PreApproved` for that tool.

| Test file | Covers |
|---|---|
| `test_agent_errors.py` | the error class tree; `ToolError` keeps its message |
| `test_agent_config.py` | defaults, overrides, a rejected zero, the empty key, no key value in `repr` |
| `test_agent_registry.py` | SC-002: duplicate, each of the eight invalid cases, definitions equal the registered tools, freeze |
| `test_agent_model_fake.py` | the scripted model records calls and raises scripted errors |
| `test_agent_claude_model.py` | request arguments (`max_retries=0`, effort, no `tool_choice`), error mapping, turn parsing, with the SDK client replaced by a stub; no network |
| `test_agent_loop.py` | SC-003, SC-004: completion, call counts, one user message with matching ids, content appended unchanged |
| `test_agent_limits.py` | SC-005, SC-010: step limit, token budget, time limit, repeated failure, `not_run` for the last reply |
| `test_agent_bad_calls.py` | SC-006, SC-007, SC-008: unknown tool, missing and wrongly typed argument, raising handler, timed-out handler (0.05 s), no stack trace or path in the result |
| `test_agent_retries.py` | SC-009: model retry and delays, permanent error, retryable read-only tool, side-effecting tool called once |
| `test_agent_policy.py` | SC-011: allow, deny, ask with each approver, no approver, no matching rule; rule order; the prompt escapes control characters |
| `test_agent_paths.py` | SC-012: `..`, absolute path, symbolic link, through `confine` and through a `read_file` call |
| `test_agent_injection.py` | SC-013: a tool result that tells the model to change the policy and call a denied tool |
| `test_agent_trace.py` | SC-014: cut result, record counts, run record, no credential value |
| `test_agent_tools.py` | each sample tool against a small fixture root |
| `test_agent_cli.py` | argument errors, exit codes, missing credential, output lines, with `run_agent` given a scripted model |
| `test_agent_scenarios.py` | the scenario file loads, has at least 8 rows and 2 `must_not_complete`; each check kind; the result rows; the cost stop |
| `test_agent_no_framework.py` | SC-018: no framework name in `pyproject.toml` or `uv.lock` |
| `test_agent_notes.py` | SC-017 |

Live checks, run by hand with a key: the spike, `make agent TASK=...` (SC-015) and `make agent-scenarios`
(SC-016). They are never run in CI (A-013).

## Delivery of each output

| Output | Delivered by |
|---|---|
| Offline tests | `make test` (and `uv run pytest tests/agentloop -q` for this spec's count) |
| Lint | `make lint` |
| One task | `make agent TASK="..." ARGS="--approve write_triage_note"` |
| Scenario result | `make agent-scenarios` writes `results/agent_scenarios.json` |
| Trace | `.agent/traces/<run_id>.jsonl`, written by every command-line run unless `--no-trace` |
| Assumption results | `specs/002-agent-loop/verification.md`, written by tasks |
| Notes | `notes/agent-*.md` |
| CI | the existing `ci` and `secrets` workflows on the pull request |

## Requirement coverage

| Requirement | Plan section |
|---|---|
| FR-001, FR-002, FR-003 | Package (`tools/registry.py`); data-model.md Tool, Tool registry |
| FR-004, FR-005, FR-006, FR-007 | The loop |
| FR-008, FR-009, FR-010 | Handling one tool call, steps 1, 2, 4 |
| FR-011 | The loop (model retry); `model/claude.py` |
| FR-012 | Handling one tool call, step 4 |
| FR-013 | The loop (errors in a row) |
| FR-014, FR-015, FR-016, FR-017 | Handling one tool call, step 3; `policy.py`, `approval.py` |
| FR-018 | Security controls; `ToolRegistry.freeze()` |
| FR-019 | `tools/paths.py`; Sample tools |
| FR-020 | Handling one tool call, step 5 |
| FR-021 | The loop; data-model.md Run result |
| FR-022 | `trace.py`; data-model.md Trace |
| FR-023 | `model/`; Spike |
| FR-024 | Sample tools |
| FR-025 | Command |
| FR-026 | Scenario run |
| FR-027 | Project changes; `test_agent_no_framework.py` |
| FR-028 | Notes |
| FR-029 | Project changes (CI unchanged) |
| NFR-001 to NFR-004 | Security controls |
| NFR-005 | research.md R-11; Scenario run prints cost |
| NFR-006, NFR-007 | Test strategy |
| NFR-008 | Project changes (`README.md`) |
| NFR-009 | Azure resources |
| NFR-010 | Project changes (`src/foundations/**` unchanged) |

## Phases

1. **Setup**: package skeleton, project files, verification.md.
2. **Foundational**: errors, settings, model interface and fake, the live spike, then the Claude model.
3. **US1** registry and sample tools.
4. **US2** the loop to an answer.
5. **US3** limits.
6. **US4** bad calls.
7. **US5** retries.
8. **US6** policy, approval, path confinement, the injection test.
9. **US7** trace.
10. **US8** command, scenarios, live runs.
11. **Polish**: notes, README, final review.

## Risks

| Id | Risk | Handling |
|---|---|---|
| R1 | The cost ceiling, the 6-of-8 threshold, the token budget and the time limit are unmeasured (A-005, A-009, A-011) | Spike measures tokens and seconds per call; the first scenario run confirms; if a figure fails, the result is recorded and the user decides. The scenario set is not tuned to pass. The scenario script stops the set when the running cost reaches the ceiling |
| R2 | An API shape differs from the Reference (AV-01 to AV-04, AV-08) | The spike runs before `ClaudeAgentModel` is written; its tests are revised from the spike's result |
| R3 | The model at effort `low` asks for few tools or answers from memory | The system prompt requires an answer from tool results; AV-06 is checked at the first scenario run; effort is a setting |
| R4 | A thinking-block 400 from a changed prefix | The conversation is append-only by construction; a test asserts earlier messages are identical between calls |
| R5 | The timed-out handler test is slow or flaky | The timeout is 0.05 s and the handler blocks on an event that the test releases in teardown |
| R6 | A live run writes into the repo | Notes and traces go to `.agent/`, which is gitignored; scenarios use temporary directories |
