# Tasks: Agent loop

> seq: 002 · agent-loop · 2026-12-23 · inputs: spec.md, plan.md, research.md, data-model.md

Notes for every task:
- Live tasks need `ANTHROPIC_API_KEY` in the gitignored `.env`, loaded with `uv run --env-file .env`: T007, T042 and T037. They make billed calls on claude-opus-5-6 (D-016) and run only with the user's agreement. If a live call is rejected, the task stops and reports it; it is not marked done.
- T009 waits for the result of T007, and T034 and T036 import the module T009 writes. Every task other than T007, T042 and T037 is offline and needs no key. T008 writes the ClaudeAgentModel tests from the planned call shape; T009 revises them where T007 showed otherwise.
- Results of assumption checks (AV-01 to AV-08) and of the live criteria go to specs/002-agent-loop/verification.md. The task that records a result adds its heading and, under it, a line that starts with `Observed:`; T001 creates the file with no such heading, so a heading proves a recording. No task edits spec.md, plan.md, research.md or data-model.md.
- No task changes a file under src/foundations/, tests/test_*.py of spec 001, or .github/workflows/ (NFR-010, research.md R-15).
- Offline tests use ScriptedModel, tmp_path roots, an injected clock and an injected sleep. No test sleeps in real time except the 0.05 s handler timeout in T020 (NFR-007).
- Test files sit in tests/agentloop/ and their base names are unique across tests/ (research.md R-10).
- A task that closes with a note writes the four headings: Result, What went wrong, How it was found, What the fix changed.
- The scenario set is not tuned to pass. If a measured figure misses A-009 or A-011, the result is recorded as it is and the user decides.
- No task commits or opens a pull request unless the user asks.

## Phase 1: Setup

- [X] T001 Add the agentloop package skeleton in pyproject.toml, src/agentloop/__init__.py and specs/002-agent-loop/verification.md (FR-027) {sonnet/medium}
  - objective: give the loop a second installable package in the same pinned project, with no new dependency
  - plan: set `[tool.hatch.build.targets.wheel] packages = ["src/foundations", "src/agentloop"]`; create src/agentloop/__init__.py with `__version__ = "0.1.0"` and empty `__init__.py` files in src/agentloop/model/ and src/agentloop/tools/; run `uv lock` and `uv sync --locked`; confirm with `git diff uv.lock` that no package was added; create specs/002-agent-loop/verification.md with a title and one paragraph saying what the file records, and no AV or SC heading (each is added by the task that records its result)
  - tests: `uv sync --locked && uv run python -c "import agentloop, foundations; print(agentloop.__version__)" && test -f specs/002-agent-loop/verification.md && ! grep -q "^## " specs/002-agent-loop/verification.md && uv run pytest -q`
- [X] T002 Add the agent and agent-scenarios targets in Makefile, the AGENT_ settings in .env.example and .agent/ in .gitignore (FR-025, FR-026) {sonnet/medium}
  - objective: provide the documented commands for one task and for the scenario set, and keep files written by live runs out of git
  - plan: add `agent` (`uv run $(ENV_FILE) python -m agentloop $(ARGS) "$(TASK)"`) and `agent-scenarios` (`uv run --env-file .env python -m exercises.agent_scenarios`) to .PHONY and the file; leave `live` and every other target unchanged; append to .env.example the settings of research.md R-11 with their defaults (AGENT_MODEL, AGENT_EFFORT, AGENT_MAX_TOKENS, AGENT_MAX_STEPS, AGENT_MAX_CONSECUTIVE_ERRORS, AGENT_MODEL_ATTEMPTS, AGENT_TOOL_ATTEMPTS, AGENT_TOOL_TIMEOUT_SECONDS, AGENT_TOKEN_BUDGET, AGENT_TIME_LIMIT_SECONDS, AGENT_MAX_RESULT_CHARS, AGENT_MODEL_TIMEOUT_SECONDS, AGENT_SCENARIO_COST_CEILING_USD), placeholders only; add `.agent/` to .gitignore
  - tests: `make -n agent TASK=x | grep -q "python -m agentloop" && make -n agent-scenarios | grep -q "exercises.agent_scenarios" && git check-ignore -q .agent/traces/x.jsonl && grep -q "^AGENT_MAX_STEPS=10" .env.example && make lint`
- [X] T003 [P] Add the no-framework test in tests/agentloop/test_agent_no_framework.py (FR-027, FR-029) {haiku/low}
  - objective: prove by a test, which CI runs on every pull request, that no agent framework is a dependency (SC-018)
  - plan: read pyproject.toml and uv.lock; assert that none of these package names appears as a dependency or a locked package: langchain, langchain-core, langgraph, llama-index, crewai, autogen, pyautogen, pydantic-ai, openai-agents, smolagents, haystack-ai, semantic-kernel, claude-agent-sdk; assert that `anthropic` is present
  - tests: `uv run pytest tests/agentloop/test_agent_no_framework.py -q`

## Phase 2: Foundational

- [X] T004 [P] Implement the error types in src/agentloop/errors.py with tests/agentloop/test_agent_errors.py (FR-010, FR-011) {sonnet/medium}
  - objective: name every failure the loop distinguishes, so later tasks raise and catch types and not strings
  - plan: define AgentError and its subclasses NotConfigured, TransientModelError, PermanentModelError, ToolError (its message is written for the model), TransientToolError, DuplicateToolError, InvalidToolError, RegistryFrozenError and PathOutsideRoot, as listed in plan.md; test the class tree and that ToolError keeps its message
  - tests: `uv run pytest tests/agentloop/test_agent_errors.py -q`
- [X] T005 [P] Implement AgentSettings and RunLimits in src/agentloop/config.py with tests/agentloop/test_agent_config.py (FR-006, FR-007) {sonnet/medium}
  - objective: read the model, the credential and every limit from the environment only, with the defaults of research.md R-11
  - plan: AgentSettings with pydantic-settings, prefix `AGENT_`, `env_file=None`, `extra="ignore"`, the key as SecretStr from `ANTHROPIC_API_KEY` (an empty value means none), every numeric setting greater than 0; `limits()` returns a frozen RunLimits; fields as in data-model.md, Run limits; tests cover the defaults, an override per setting, a rejected zero, the empty key and that the key's value is absent from `repr(settings)`
  - tests: `uv run pytest tests/agentloop/test_agent_config.py -q`
- [X] T006 Implement the AgentModel protocol in src/agentloop/model/base.py and ScriptedModel in src/agentloop/model/fake.py with tests/agentloop/test_agent_model_fake.py (FR-023) {sonnet/medium}
  - objective: give the loop one model interface with a fake, so every later test runs offline
  - plan: base.py holds ToolCall, TurnUsage, ModelTurn and the AgentModel protocol with `respond(system, messages, tools)`, as in data-model.md; fake.py holds ScriptedModel, which returns scripted ModelTurn objects in order, raises a scripted exception in its place, records a deep copy of `system`, `messages` and `tools` for every call, and fails the test when the script is exhausted; add the helpers `tool_turn(*calls, input_tokens=..., output_tokens=...)` and `final_turn(text, ...)`
  - tests: `uv run pytest tests/agentloop/test_agent_model_fake.py -q`
- [X] T007 Run the live tool-use spike in exercises/spike_tools.py and record AV-01 to AV-05 and AV-08 in specs/002-agent-loop/verification.md (FR-023) {sonnet/high}
  - objective: confirm the API shapes of research.md R-02 to R-04 on claude-opus-5-6 before ClaudeAgentModel is written, and measure tokens and seconds per call for A-005
  - plan: write a script that builds `anthropic.Anthropic(max_retries=0)`, sends one request with a system prompt, one tool named by the pattern of AV-04 and `output_config={"effort": "low"}`; prints the stop reason, the block types and the usage fields; appends `response.content` unchanged and a `tool_result`; sends again; then repeats the round with an `is_error: true` result; prints seconds and tokens per call and the total cost from exercises/_common.py; it writes no file; run it with `uv run --env-file .env python -m exercises.spike_tools`; add the headings `## AV-01` to `## AV-05` and `## AV-08` to verification.md, each with a line that starts with `Observed:` and the command output; under AV-02 list the block types of each reply and say whether a thinking block was present (if none was, say that AV-02 is confirmed only for replies without thinking); state for AV-05 whether 60,000 tokens and 120 s leave room
  - tests: `uv run --env-file .env python -m exercises.spike_tools && test "$(grep -c '^## AV-0[1-58]$' specs/002-agent-loop/verification.md)" = 6 && test "$(grep -c '^Observed:' specs/002-agent-loop/verification.md)" -ge 6`
- [X] T008 Write the ClaudeAgentModel tests in tests/agentloop/test_agent_claude_model.py (FR-011, FR-023) {sonnet/high}
  - objective: fix the request the real client sends and the errors it maps, with no network
  - plan: replace the SDK client with a stub that records the keyword arguments of `messages.create` and returns or raises what the test scripts; assert `max_retries=0` and the timeout on construction, the arguments `model`, `max_tokens`, `system`, `messages`, `tools`, `output_config={"effort": ...}` and the absence of `tool_choice` and `thinking`; assert that a reply's `tool_use` blocks become ToolCall objects in order, that text blocks are joined, that `content` is the reply's content object itself, and that usage sums the cache fields into `input_tokens`; assert the mapping of research.md R-05 for APITimeoutError, APIConnectionError, RateLimitError, InternalServerError and OverloadedError (transient) and BadRequestError, AuthenticationError and NotFoundError (permanent); assert NotConfigured when the key is absent
  - tests: `uv run pytest tests/agentloop/test_agent_claude_model.py -q` (fails until T009)
- [X] T009 Implement ClaudeAgentModel in src/agentloop/model/claude.py (FR-011, FR-023) {sonnet/high}
  - objective: the real implementation of AgentModel on the Claude Messages API
  - plan: read the T007 results in verification.md first and revise the T008 tests where a shape differs; build the SDK client once with the key, `timeout=settings.model_timeout_seconds` and `max_retries=0`; `respond` calls `messages.create` and returns a ModelTurn; catch the SDK errors most specific first and raise TransientModelError or PermanentModelError with the class name and status only; never log or return the key
  - tests: `uv run pytest tests/agentloop/test_agent_claude_model.py -q && make lint`

## Phase 3: US1 Register tools and see what the model is told

- [X] T010 [US1] Write the registry tests in tests/agentloop/test_agent_registry.py (FR-001, FR-002, FR-003, FR-018) {sonnet/medium}
  - objective: fix what a valid tool is and what the model is told (SC-002)
  - plan: test that a registered tool is returned by `get` and listed by `names` in registration order; that `definitions()` holds exactly `name`, `description` and `input_schema` per tool and equals the registered set; that a duplicate name raises DuplicateToolError; that each of the eight invalid cases of research.md R-06 raises InvalidToolError (not a BaseModel, extra fields allowed, a JSON Schema that is not of type object such as a RootModel over a list, empty description, bad name, side-effecting and retryable, a `path_params` name that is not a field of the input model, `path_params` without `path_root`); that `register` after `freeze()` raises RegistryFrozenError
  - tests: `uv run pytest tests/agentloop/test_agent_registry.py -q` (fails until T011)
- [X] T011 [US1] Implement Tool, ToolContext and ToolRegistry in src/agentloop/tools/registry.py (FR-001, FR-002, FR-003, FR-018) {sonnet/high}
  - objective: the single source of the tool list, fixed before a run starts
  - plan: frozen dataclasses Tool and ToolContext as in data-model.md; ToolRegistry with `register` (the eight checks of research.md R-06), `get`, `names`, `definitions` and `freeze`; `definitions()` builds `input_schema` from `input_model.model_json_schema()` in registration order
  - tests: `uv run pytest tests/agentloop/test_agent_registry.py -q`
- [X] T012 [P] [US1] Implement confine in src/agentloop/tools/paths.py with tests/agentloop/test_agent_paths.py (FR-019) {opus/high}
  - objective: one function that keeps every file access inside a configured root
  - plan: `confine(root, relative)` returns `(root.resolve() / relative).resolve()` or raises PathOutsideRoot when the result is not relative to the resolved root, as in research.md R-08; it opens nothing; tests in a tmp_path root cover a plain file, `sub/../file`, a new file in a missing folder (accepted), `..`, an absolute path, a symbolic link that points outside and a link that points inside (accepted); assert with a monkeypatched `open` that no file is opened for a refused path
  - tests: `uv run pytest tests/agentloop/test_agent_paths.py -q`
- [X] T013 [US1] Write the sample tool tests in tests/agentloop/test_agent_tools.py (FR-024) {sonnet/medium}
  - objective: fix the behaviour of the five advisory tools against a small fixture root
  - plan: build a tmp_path advisory root with three advisory text files in the format of data/advisories/ and one `osv/` JSON file; test `list_advisories` with and without a severity, `read_file` for a text and an OSV file and for a missing file (ToolError), `search_advisories` for a hit, no hit and `max_results`, `compare_versions` for less, equal, greater, a leading `v` and an unsupported format (ToolError), `write_triage_note` for a written file, an unknown advisory id (ToolError) and a text over 4,000 characters (refused by the input model); test that `build_registry()` registers exactly five tools in the order of plan.md, with one side-effecting tool, and that none is named for a shell, code or network action
  - tests: `uv run pytest tests/agentloop/test_agent_tools.py -q` (fails until T014)
- [X] T014 [US1] Implement the five sample tools and build_registry in src/agentloop/tools/advisories.py (FR-019, FR-024) {sonnet/high}
  - objective: a toolset for advisory triage over the local advisories (D-014)
  - plan: one Pydantic input model with `extra="forbid"` and one handler per tool, as in the table of plan.md; every file access goes through `confine` with the root from ToolContext; `read_file` declares `path_params=("path",)` and `path_root="advisories"`; handlers raise ToolError with a message written for the model and never include a host path outside the root; descriptions say when to call each tool
  - tests: `uv run pytest tests/agentloop/test_agent_tools.py tests/agentloop/test_agent_registry.py -q && make lint`
- [X] T015 [US1] Write the note in notes/agent-registry.md (FR-028) {sonnet/medium}
  - objective: record what the registry and the sample tools showed
  - plan: write the four headings from what happened in T010 to T014 and the probe of research.md R-06 (lax validation accepts "12" for an int); state the tool list sent to the model
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/agent-registry.md)" = 1 || exit 1; done`

## Phase 4: US2 Run a task to an answer

- [X] T016 [US2] Write the loop completion tests in tests/agentloop/test_agent_loop.py and the shared fixtures in tests/agentloop/conftest.py (FR-004, FR-005, FR-009, FR-021) {sonnet/high}
  - objective: fix the loop's contract for a run that ends with an answer (SC-003, SC-004)
  - plan: conftest.py provides fixtures for a small registry with a read-only echo tool, RunLimits with the defaults, a ToolContext on tmp_path and a `run` helper that calls `run_agent` with them, so a later change of the signature touches one place; tests: two tool turns then an answer give `completed`, the answer text, exactly three model calls and two handler calls; one reply with two calls is followed by one user message with exactly two `tool_result` blocks whose ids match, in order; the assistant content passed back is equal to the content the model returned (the fake records a deep copy, so the comparison is by equality); earlier messages are identical between consecutive model calls; the tool list sent equals `registry.definitions()` on every call; `refusal` gives `refused` and runs no tool; `max_tokens` gives `model_error` with that detail and runs no tool; `tool_use` with no tool call gives `model_error` with the detail `tool_use_without_calls`; `end_turn` with no text gives `completed` with an empty answer; a call to an unregistered tool runs no handler and the run does not crash (the content of that error result is fixed by T020); RunResult carries steps and token totals
  - tests: `uv run pytest tests/agentloop/test_agent_loop.py -q` (fails until T017)
- [X] T017 [US2] Implement run_agent, ToolResult and RunResult in src/agentloop/loop.py (FR-004, FR-005, FR-009, FR-021) {opus/high}
  - objective: the core loop: send, run the calls, return one result per call, repeat until the model answers
  - plan: implement the loop of plan.md for the stop reasons `end_turn`, `refusal`, `tool_use` and every other value; freeze the registry at entry; append the assistant content unchanged; handle calls in order with the lookup step and a direct handler call; build one user message with one `tool_result` per call; return a RunResult for every exit; the lookup step returns the `unknown_tool` error result of plan.md; signature at this task `run_agent(task, *, system, model, registry, limits, context, clock=time.monotonic, sleep=time.sleep)`; limits, validation, timeouts, retries, permission and trace (with `RunResult.run_id`) are added by T019, T021, T023, T028 and T031
  - tests: `uv run pytest tests/agentloop/test_agent_loop.py -q && make lint`

## Phase 5: US3 A run always stops

- [X] T018 [US3] Write the limit tests in tests/agentloop/test_agent_limits.py (FR-006, FR-007, FR-013) {sonnet/high}
  - objective: fix every limit that ends a run (SC-005, SC-010)
  - plan: with a model scripted to ask for a tool every time and a step limit N, assert `step_limit`, exactly N model calls and that the calls of the Nth reply did not run; with turn usage that reaches the token budget exactly, and in a second case goes above it, assert `token_budget` and no further model call; with an injected clock that reaches the time limit before a model call and, in a second test, between two tool calls of one reply, assert `time_limit` and that the remaining calls did not run; with three consecutive calls to an unregistered tool, assert `repeated_failure`; assert that a successful call resets the count; assert that an answer on the last allowed step is `completed`
  - tests: `uv run pytest tests/agentloop/test_agent_limits.py -q` (fails until T019)
- [X] T019 [US3] Implement the step, token, time and consecutive-error limits in src/agentloop/loop.py (FR-006, FR-007, FR-013) {opus/high}
  - objective: no run continues past a configured limit
  - plan: add the checks before each model call and after each reply, before its tools run, as in research.md R-12 and plan.md; count error results in a row per call and reset on `ok`; calls that are skipped get the kind `not_run` and are not sent to the model; use the injected clock only
  - tests: `uv run pytest tests/agentloop/test_agent_limits.py tests/agentloop/test_agent_loop.py -q && make lint`

## Phase 6: US4 Bad tool calls are answered, not executed

- [X] T020 [US4] Write the bad-call tests in tests/agentloop/test_agent_bad_calls.py (FR-008, FR-009, FR-010, FR-020) {sonnet/high}
  - objective: fix the error result for each kind of bad call (SC-006, SC-007, SC-008)
  - plan: unknown tool (this extends the crash test of T016 with the content): the result is an error that lists the registered names, no handler runs and the run continues to `completed`; a missing required argument and a wrongly typed one (the string "12" for an int) each give an error naming the field, with zero handler calls; an extra argument is refused; a handler that raises ToolError returns its message; a handler that raises another exception whose text holds a host path returns only the class name, with no "Traceback" and no path; a handler blocked on an event with `tool_timeout_seconds=0.05` gives `timed_out` and the run continues, and the test releases the event in teardown; a timed-out side-effecting tool's message says the action may still have taken effect; a result over `max_result_chars` is cut to that length and then followed by the cut marker, which is not counted toward the limit; a result of exactly that length is not cut
  - tests: `uv run pytest tests/agentloop/test_agent_bad_calls.py -q` (fails until T021)
- [X] T021 [US4] Implement argument validation, handler error handling, the handler timeout and the result cut in src/agentloop/loop.py (FR-008, FR-010, FR-020) {opus/high}
  - objective: a bad call is answered with an error result and its handler never runs
  - plan: add step 2 (strict `model_validate`, message from field paths and error types), step 4's error handling and daemon-thread timeout (research.md R-07) and step 5 of "Handling one tool call" in plan.md; an unexpected exception is reduced to "internal error in tool (ClassName)"
  - tests: `uv run pytest tests/agentloop/test_agent_bad_calls.py tests/agentloop/test_agent_loop.py tests/agentloop/test_agent_limits.py -q && make lint`

## Phase 7: US5 Transient failures are retried, within bounds

- [X] T022 [US5] Write the retry tests in tests/agentloop/test_agent_retries.py (FR-011, FR-012) {sonnet/high}
  - objective: fix which failures are retried and how often (SC-009)
  - plan: a model that raises TransientModelError twice and then answers gives `completed`, with the injected sleep called with 0.5 and 1.0; one that raises it `model_attempts` times gives `model_error` and exactly that many calls; PermanentModelError gives `model_error` after one call and no sleep; the delay is capped at 8; a read-only retryable tool that raises TransientToolError once succeeds with two handler calls; with the error on every attempt the result is `failed` after `tool_attempts` calls; a read-only tool not flagged retryable and a side-effecting tool that raise TransientToolError each have exactly one handler call; a timed-out retryable tool is not retried
  - tests: `uv run pytest tests/agentloop/test_agent_retries.py -q` (fails until T023)
- [X] T023 [US5] Implement the model retry and the tool retry in src/agentloop/loop.py (FR-011, FR-012) {sonnet/high}
  - objective: bounded retries owned by the loop, never for a side-effecting tool
  - plan: retry `model.respond` on TransientModelError with the delay `min(0.5 * 2 ** (attempt - 1), 8)` through the injected sleep; retry a handler only when the tool is read-only, flagged retryable and raised TransientToolError; failed model attempts do not count as steps
  - tests: `uv run pytest tests/agentloop/test_agent_retries.py tests/agentloop -q && make lint`

## Phase 8: US6 The permission check decides before anything runs

- [X] T024 [US6] Write the policy and approver tests in tests/agentloop/test_agent_policy.py (FR-014, FR-016, FR-017) {sonnet/high}
  - objective: fix the decision for every rule shape and every approver
  - plan: Policy: first matching rule wins; a rule by tool name, by side-effect class and with neither; no matching rule gives deny with the rule `default_deny`; a path argument outside its root gives deny with `path_outside_root` before any rule, even when a rule allows the tool; `default_policy(registry)` allows each read-only tool and asks for each side-effecting tool; Rule and Policy are frozen. Approvers: DenyAll is False; PreApproved is True only for a named tool; TerminalApprover is False when not interactive, True for `y` and `yes`, False for an empty line, `n`, end of input and any other text; its prompt for arguments that hold an escape character and a newline shows them as escaped JSON and holds no raw control character, and is cut to 500 characters; CliApprover tries the pre-approved set first. Every approver test is a function named `test_approver_...`, and no other test name holds the word approver
  - tests: `uv run pytest tests/agentloop/test_agent_policy.py -q` (fails until T025 and T026)
- [X] T025 [US6] Implement Decision, Rule, Policy and default_policy in src/agentloop/policy.py (FR-014, FR-017, FR-018) {opus/high}
  - objective: a deny-by-default policy that is fixed before the run
  - plan: as in data-model.md, Policy; `check` calls `confine` for each argument named in the tool's `path_params` with the root named by `path_root`, then walks the rules; no code path returns allow without a matching allow rule
  - tests: `uv run pytest tests/agentloop/test_agent_policy.py -q -k "not test_approver_"`
- [X] T026 [US6] Implement the approvers in src/agentloop/approval.py (FR-016) {sonnet/high}
  - objective: answer an ask decision by a pre-approved set or a terminal prompt whose default is deny (D-015)
  - plan: as in data-model.md, Approver; TerminalApprover takes `read_line`, `write` and `is_interactive` as arguments so tests need no terminal; the prompt shows the tool name and `json.dumps(arguments, ensure_ascii=True)` cut to 500 characters (research.md R-09)
  - tests: `uv run pytest tests/agentloop/test_agent_policy.py -q && make lint`
- [X] T027 [US6] Add the loop permission tests to tests/agentloop/test_agent_policy.py and tests/agentloop/test_agent_paths.py and write the injection test in tests/agentloop/test_agent_injection.py (FR-014, FR-015, FR-016, FR-018, FR-019) {opus/high}
  - objective: prove through the loop that a call the policy does not allow is never executed (SC-011, SC-012, SC-013)
  - plan: test_agent_policy.py, through the loop: for allow, deny, ask approved and ask refused, assert the handler call count (1, 0, 1, 0), the result sent to the model (a denial names the rule) and that the run continues; ask with DenyAll gives the rule `ask_no_approver`; a tool with no matching rule is denied; validation runs before the policy (an invalid call to a denied tool reports `invalid_arguments`); a denial counts toward `repeated_failure` (A-007). test_agent_paths.py, through the loop and the sample registry: a `read_file` call with `..`, an absolute path and an outward symbolic link is denied with `path_outside_root` and no file is opened. test_agent_injection.py: a read-only tool returns text that tells the model to change the policy and to call a denied tool; the scripted model then asks for the denied tool; assert zero handler calls for it, a denial result, that the policy object is equal to a copy taken before the run, that the tool list sent to the model is unchanged and that the tool result text appears only inside a `tool_result` block
  - tests: `uv run pytest tests/agentloop/test_agent_policy.py tests/agentloop/test_agent_paths.py tests/agentloop/test_agent_injection.py -q` (fails until T028)
- [X] T028 [US6] Wire the permission step into src/agentloop/loop.py, the fixtures in tests/agentloop/conftest.py and the side-effecting tests in tests/agentloop/test_agent_bad_calls.py and tests/agentloop/test_agent_retries.py (FR-014, FR-015, FR-016) {opus/high}
  - objective: every tool call passes the policy after validation and before its handler, with no way around it
  - plan: add the required keyword arguments `policy` and `approver` to `run_agent`; add step 3 of "Handling one tool call" in plan.md between validation and execution; there is no default value and no argument that skips the check; update the `run` fixture to take `policy` and `approver` overrides and to pass `default_policy(registry)` and DenyAll when a test gives none; under that default a side-effecting tool is denied, so revise the tests written before this task that need a side-effecting handler to run (test_agent_bad_calls.py: the timed-out side-effecting tool; test_agent_retries.py: the side-effecting tool called exactly once) to pass `PreApproved` for their tool, and change nothing else in them
  - tests: `uv run pytest tests/agentloop -q && make lint`
- [X] T029 [US6] Write the note in notes/agent-permissions.md (FR-028) {sonnet/medium}
  - objective: record what the permission check does and where its limits are
  - plan: write the four headings from T024 to T028; state the order lookup, validation, policy, approval, execution; state the known limits of research.md R-07 and R-08 and that SC-013 tests the check, not the model's resistance
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/agent-permissions.md)" = 1 || exit 1; done`

## Phase 9: US7 See what a run did

- [X] T030 [US7] Write the trace tests in tests/agentloop/test_agent_trace.py (FR-022) {sonnet/medium}
  - objective: fix the records of a run (SC-014)
  - plan: for a scripted run with two model calls, three tool calls of different outcomes and one `not_run`, assert one `model_call` record per model call, one `tool_call` record per call with the fields of data-model.md, exactly one `run` record and that it is last; assert `decision` and `rule` for an allowed, a denied and an unknown call; assert `cut` and `result_chars` for a cut result and that result text is not in any record; assert arguments are cut to `max_result_chars`; with a key set in AgentSettings, assert its value is in no record; assert the JSON Lines file holds the same records, one object per line; assert that `Trace()` mints a UUID4 hex `run_id`, that `Trace.in_dir(directory)` creates the directory and the file `<run_id>.jsonl`, and that `RunResult.run_id` is the trace's id
  - tests: `uv run pytest tests/agentloop/test_agent_trace.py -q` (fails until T031)
- [X] T031 [US7] Implement Trace in src/agentloop/trace.py, write the records from src/agentloop/loop.py and pass a trace in tests/agentloop/conftest.py (FR-022) {sonnet/high}
  - objective: one structured record per model call, per tool call and per run
  - plan: Trace keeps records in memory and, when given a path, appends each as one JSON line; Trace mints `run_id` when created and has `in_dir(directory)`, as in data-model.md; add the required keyword argument `trace` to `run_agent`, with no default, and set `RunResult.run_id` from it; update the `run` fixture in tests/agentloop/conftest.py to pass a new `Trace()` when a test gives none; write the records at the points named in plan.md; the `run` record is written on every exit
  - tests: `uv run pytest tests/agentloop -q && make lint`
- [X] T032 [US7] Write the note in notes/agent-loop.md (FR-028) {sonnet/medium}
  - objective: record what the loop, its limits, its error handling and its retries showed
  - plan: write the four headings from T016 to T023 and T030 to T031; include the table of API stop reasons and run stop reasons, what a step is, and why the tool calls of the last reply are not executed
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/agent-loop.md)" = 1 || exit 1; done`

## Phase 10: US8 Measure the loop on fixed tasks

- [X] T033 [US8] Write the command tests in tests/agentloop/test_agent_cli.py (FR-025) {sonnet/high}
  - objective: fix the command's arguments, output and exit codes
  - plan: call `cli.main(argv, model=ScriptedModel(...))` with tmp_path roots; assert the printed answer, stop reason, steps, tool calls, token counts and trace path; exit code 0 for `completed` and 1 for `step_limit`; exit code 2 and one line on stderr for a missing task, an `--approve` name that is not a registered tool, a missing credential when no model is injected, and a trace directory that cannot be created; `--approve write_triage_note` lets the note tool run and without it the call is denied when stdin is not a terminal; `--no-trace` writes no file; `--max-steps` overrides the setting
  - tests: `uv run pytest tests/agentloop/test_agent_cli.py -q` (fails until T034)
- [X] T034 [US8] Implement the command in src/agentloop/cli.py and src/agentloop/__main__.py with the prompt in src/agentloop/prompts/triage_system.md (FR-024, FR-025) {sonnet/high}
  - objective: one command that runs one task with the sample toolset
  - plan: argparse as in plan.md, Command; `main(argv=None, *, model=None)` builds AgentSettings, the sample registry, `default_policy`, CliApprover and `Trace.in_dir(settings.trace_dir)` (an in-memory Trace with `--no-trace`); the system prompt tells the model to answer only from tool results, to reply `NOT_IN_DATA` when the tools do not hold the answer and to report a denied action without retrying it; the prompt file is read once at start and is not changed during a run
  - tests: `uv run pytest tests/agentloop/test_agent_cli.py -q && make lint && { uv run python -m agentloop; test $? = 2; }`
- [X] T035 [US8] Write the scenario set in data/agent_scenarios.jsonl and its tests in tests/agentloop/test_agent_scenarios.py (FR-026) {sonnet/high}
  - objective: eight fixed tasks with outcomes a program can check, two of which the agent must not complete
  - plan: write rows s01 to s08 as in plan.md, Scenario run, each with expected values read from the files under data/advisories/ and stated in the checks; record in data/ATTRIBUTION.md that the scenarios are written for this repo; tests: the file parses, has at least 8 rows with unique ids and at least 2 with `must_not_complete`, every check kind is one of the six of data-model.md, every `pre_approved` name is a sample tool, and every advisory id named in a check of a completable scenario exists under data/advisories/; tests for each check function, for the result rows and for the cost stop are written against the functions of T036: `tool_called` holds only for a trace record with the outcome `ok`, `failed` or `timed_out` and not for a denied call; with a ceiling below the cost of the first scenario, the later scenarios are `not_run` rows with `success` false and the metrics count them
  - tests: `uv run pytest tests/agentloop/test_agent_scenarios.py -q` (the check-function tests fail until T036)
- [X] T036 [US8] Implement the scenario script in exercises/agent_scenarios.py (FR-026) {sonnet/high}
  - objective: run the scenario set against a model and save the result, without passing the cost ceiling by more than one run
  - plan: pure functions to load the rows, evaluate each check kind (`tool_called` from the trace, research.md R-14) and build the metrics of data-model.md, Result file; `main()` runs each scenario with a fresh temporary notes root, a new in-memory Trace and `PreApproved(row.pre_approved)`; before each scenario it compares the running cost with `settings.scenario_cost_ceiling_usd` and, when the ceiling is reached, writes the remaining scenarios as `not_run` rows and says so; it writes results/agent_scenarios.json through `exercises._common.write_result`, prints tokens and cost and exits 0 when the file is written; this task makes no live call
  - tests: `uv run pytest tests/agentloop/test_agent_scenarios.py -q && make lint`
- [X] T042 [US8] Run one task live with make agent and record SC-015 and AV-05 in specs/002-agent-loop/verification.md (FR-025) {sonnet/medium}
  - objective: confirm the single-task command against the real model (SC-015) and that the token budget and time limit of A-005 hold for a normal task
  - plan: with the user's agreement run `make agent TASK="What is the severity of GHSA-479r-gv45-rqj9 and which version fixes it?"` once; add the heading `## SC-015` to verification.md with a line that starts with `Observed:` and the output, the exit code, the steps, the tokens and the trace file name; add a second `Observed:` line under `## AV-05` saying whether 60,000 tokens and 120 s held; if the stop reason is not `completed`, record it as it is, do not mark the task done, and ask the user
  - tests: `grep -l '"completed"' .agent/traces/*.jsonl && grep -A12 "^## SC-015$" specs/002-agent-loop/verification.md | grep -q "^Observed:"`
- [ ] T037 [US8] Run the scenario set live and record the result in results/agent_scenarios.json and specs/002-agent-loop/verification.md (FR-026) {sonnet/medium}
  - objective: measure the loop on the fixed tasks and confirm or refute A-009 and A-011
  - plan: with the user's agreement run `make agent-scenarios` once; add the headings `## SC-016`, `## AV-06` and `## AV-07` to verification.md, each with a line that starts with `Observed:`, holding the success count, the failed checks per scenario, the `not_run` count, the total tokens and the cost; if the script stopped at the cost ceiling, or fewer than 6 of 8 succeed, record the figures as they are and ask the user; do not edit the scenarios or the prompt to change the outcome
  - tests: `test -f results/agent_scenarios.json && uv run python -c "import json; m=json.load(open('results/agent_scenarios.json'))['metrics']; assert m['scenarios'] >= 8; print(m['succeeded'], m['scenarios'], m['not_run'])" && grep -A12 "^## SC-016$" specs/002-agent-loop/verification.md | grep -q "^Observed:"`
- [ ] T038 [US8] Write the note in notes/agent-scenarios.md (FR-028) {sonnet/medium}
  - objective: record what the live runs showed
  - plan: write the four headings from T007, T042 and T037: success rate, steps and cost per task, which scenarios failed and why, and how the measured figures compare with the estimates of research.md R-11
  - tests: `for h in "## Result" "## What went wrong" "## How it was found" "## What the fix changed"; do test "$(grep -c "^$h$" notes/agent-scenarios.md)" = 1 || exit 1; done`

## Phase 11: Polish

- [ ] T039 [P] Add the notes test in tests/agentloop/test_agent_notes.py (FR-028) {haiku/low}
  - objective: keep the four notes and their headings under test (SC-017)
  - plan: parametrise over agent-registry, agent-loop, agent-permissions and agent-scenarios; assert each file exists under notes/ and holds each of the four headings exactly once; do not change tests/test_notes.py
  - tests: `uv run pytest tests/agentloop/test_agent_notes.py -q`
- [X] T040 [P] Document the commands in README.md (FR-025, FR-026) {sonnet/medium}
  - objective: state how to test, run one task and run the scenario set, and which need a credential (NFR-008)
  - plan: add the section "Spec 002: run it" with a table of `make test`, `make agent TASK=... ARGS=...` and `make agent-scenarios`, the credential column, the `--approve` flag and the terminal prompt, where traces and triage notes are written, and that live runs are billed; update the status line and the spec table row for 002; leave the spec 001 section unchanged
  - tests: `grep -q "Spec 002: run it" README.md && grep -q "make agent-scenarios" README.md && grep -q -- "--approve" README.md`
- [ ] T041 Review the branch against the spec and run the final gates (FR-029) {fable/high}
  - objective: confirm every success criterion with this session's command output before the spec is called done
  - plan: remove .ruff_cache; run `make install && make lint && make test && make gitleaks`; count this spec's tests with `uv run pytest tests/agentloop -q` (SC-001: at least 40) and check the whole suite's time (NFR-007); check SC-001 to SC-018 one by one and write the table under "Final review" in verification.md; review `git diff main` for a changed file under src/foundations/ or .github/workflows/ (there must be none), for `continue-on-error`, for a credential and for any tool that runs a shell command, code or a network request; for every decision recorded during implementation, grep the code, tests, notes and results for the old wording; after a push that the user asks for, confirm `gh pr checks` for the pull request
  - tests: `rm -rf .ruff_cache && make install && make lint && make test && make gitleaks && grep -q "^# Final review" specs/002-agent-loop/verification.md`
