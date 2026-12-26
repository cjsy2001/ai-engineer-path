# Agent loop

> seq: 002 · agent-loop · status: draft · 2026-12-23

## Overview

**Problem.** Spec 001 proved one model call with validated output. An agent is a loop around that call: the
model asks for a tool, the program runs it, the result goes back, and this repeats until the model answers.
Most of what makes an agent safe or unsafe sits in that loop and not in the model: what happens when the model
names a tool that does not exist, leaves out a parameter, asks for the same failing call again, never stops,
or asks for something it must not do. A framework hides these cases. Specs 004 (memory, planning, MCP) and 007
(agent safety) both need a loop whose every branch is known and tested.

**Who it is for.** The repo owner, as the learner, and a reader of the security portfolio who wants to see
where the control points of an agent are and that each one has a test.

**What gets built.** A hand-written agent loop at the repo root, with no agent framework: a tool registry, the
loop itself with a step limit and budgets, validation of tool arguments, handling for an unknown tool and a
failing tool, bounded retries, a permission check in front of every tool call, and a trace of each run. It
comes with a small sample toolset, a command to run one task, and a fixed scenario set that is run live and
saved as a result.

**What "portfolio-ready" means here.**
- A stranger can clone the repo and run the offline tests for the loop with no credential and no network.
- Every way a run can end has a name, and a test that produces it.
- A tool call that the policy does not allow is never executed, and a test proves it for each tool class.
- One command runs a real task against a model and prints the answer, the stop reason and the token use.
- Each part has a note saying what went wrong, how it was found and what the fix changed.

## User Scenarios

**US1: Register tools and see what the model is told.**
Given a set of tool definitions, when the reader registers them, then each tool has a name, a description, an
input schema and a side-effect class, and the registry produces the tool list that is sent to the model.
Given a second tool with a name already registered, when it is registered, then the registry refuses it.

**US2: Run a task to an answer.**
Given the sample toolset and a task that needs at least two tool calls, when the reader runs the task, then
the loop executes each tool call the model asks for, returns each result to the model, and ends with a final
answer and the stop reason `completed`. Given the model asks for more than one tool call in one turn, when
the loop handles that turn, then every call gets exactly one result before the next model call.

**US3: A run always stops.**
Given a model that keeps asking for tool calls, when the configured step limit is reached, then the loop makes
no further model call and returns the stop reason `step_limit`. Given a run that reaches or passes its token
budget or its time limit, then the loop stops with `token_budget` or `time_limit`. Given a model that repeats a failing
call, when the consecutive-failure limit is reached, then the loop stops with `repeated_failure`.

**US4: Bad tool calls are answered, not executed.**
Given the model asks for a tool that is not registered, when the loop handles the call, then no handler runs,
the model receives an error result that names the available tools, and the run continues.
Given the model leaves out a required parameter or sends one of the wrong type, when the loop handles the
call, then the handler does not run and the model receives an error result that names the field.
Given a tool handler raises an error or runs past its timeout, when the loop handles the call, then the model
receives an error result with no stack trace, and the run continues.

**US5: Transient failures are retried, within bounds.**
Given the model call fails with a transient provider error, when the loop retries, then it makes at most the
configured number of attempts and then ends with `model_error`. Given a read-only tool fails with an error
marked retryable, then the loop retries it up to the configured number of times. Given a tool with a side
effect fails, then the loop never retries it on its own.

**US6: The permission check decides before anything runs.**
Given a policy with the decisions allow, deny and ask, when the model asks for a tool call, then the policy is
evaluated before the handler, and a denied call is not executed and is returned to the model as a denial.
Given a call whose decision is ask, when an approver is present and approves, then the call runs; when the
approver refuses, or when no approver is present, then the call does not run.
Given a file tool and a path outside the configured root, when the call is checked, then it is denied.

**US7: See what a run did.**
Given a finished run, when the reader opens its trace, then there is one record per step holding the tool
name, the permission decision, the outcome, the latency and the token use, and one record for the run holding
the stop reason, the number of steps and the token totals.

**US8: Measure the loop on fixed tasks.**
Given a fixed set of tasks with an expected outcome each, when the reader runs the scenario set against a
real model, then a results file records, per task, whether it succeeded, the stop reason, the steps, the tool
calls, the token use and the cost.

## Functional Requirements

- **FR-001** The repo MUST contain a tool registry in which each tool has a unique name, a description, an
  input schema, a handler, a side-effect class (read-only or side-effecting) and a flag saying whether a
  failed call may be retried.
- **FR-002** The registry MUST refuse a tool whose name is already registered and a tool whose input schema is
  not a valid schema, at registration time.
- **FR-003** The registry MUST produce the tool list sent to the model from the registered tools, so that the
  model is never told about a tool that is not registered.
- **FR-004** The loop MUST send the conversation and the tool list to the model, execute the tool calls in the
  reply, return one result for each call matched to the call's id, and repeat until a reply holds no tool call.
- **FR-005** The loop MUST handle a reply that holds several tool calls by producing exactly one result per
  call, in one turn, before the next model call.
- **FR-006** The loop MUST stop when a configured maximum number of steps is reached, MUST NOT call the model
  again after that, and MUST return the stop reason `step_limit`.
- **FR-007** The loop MUST stop when the run's total token use reaches or passes a configured budget
  (`token_budget`) or its elapsed time reaches or passes a configured limit (`time_limit`).
- **FR-008** The loop MUST validate the arguments of every tool call against the tool's input schema before
  the handler runs. When validation fails, the handler MUST NOT run and the model MUST receive an error result
  that names each failing field and the reason.
- **FR-009** When the model names a tool that is not registered, the loop MUST NOT run any handler and MUST
  return an error result that says the tool is unknown and lists the registered tool names.
- **FR-010** The loop MUST run each handler under a configured timeout, MUST catch any error the handler
  raises, and MUST return an error result that holds a short message and no stack trace, file path of the
  host outside the tool root, or credential.
- **FR-011** The loop MUST retry a model call that fails with a transient provider error up to a configured
  number of attempts with a growing delay, and MUST end the run with `model_error` when the attempts are used up.
- **FR-012** The loop MUST retry a failed tool call only when the tool is read-only, is flagged as retryable
  and the error is marked transient, up to a configured number of attempts. It MUST NOT retry a
  side-effecting tool on its own.
- **FR-013** The loop MUST stop with `repeated_failure` when a configured number of consecutive tool calls
  have ended in an error result of any kind (unknown tool, invalid arguments, denial or handler failure).
- **FR-014** The loop MUST evaluate a permission policy for every tool call after argument validation and
  before the handler. The policy returns allow, deny or ask. A call for which no rule matches MUST be denied.
- **FR-015** A denied call MUST NOT be executed, MUST be returned to the model as an error result that says it
  was denied, and MUST be recorded in the trace with the rule that denied it.
- **FR-016** A call whose decision is ask MUST be passed to an approver. The loop MUST run the call only when
  the approver approves. When no approver is configured, ask MUST resolve to deny. When the run is not
  interactive, ask MUST resolve to deny unless the person who started the run pre-approved that tool by name
  (FR-025).
- **FR-017** A side-effecting tool MUST NOT have the decision allow by default: the default policy gives it
  ask, and only an explicit rule written by the caller can give it allow. Under a policy with no rule that
  matches it, it is denied (FR-014).
- **FR-018** The policy and the tool registry MUST be fixed before the run starts. Nothing in a model reply or
  a tool result can add a tool, change a rule or approve a call.
- **FR-019** A tool that reads or writes files MUST be confined to a configured root directory. A path that
  resolves outside the root, including through `..` or a symbolic link, MUST be refused before any file is opened.
- **FR-020** The loop MUST cut a tool result that is larger than a configured size to that size and then
  append a short marker saying it was cut, before it is returned to the model. The marker does not count
  toward the size.
- **FR-021** Every run MUST return a typed result holding the final answer (if any), one stop reason from a
  fixed set (`completed`, `step_limit`, `token_budget`, `time_limit`, `repeated_failure`, `model_error`,
  `refused`), the number of steps and the token totals.
- **FR-022** The loop MUST write a trace of each run: one structured record per tool call (step number, tool
  name, permission decision, outcome, attempts, latency) and per model call (token counts, latency), and one
  record for the run (stop reason, steps, token totals). The trace MUST NOT hold the credential.
- **FR-023** The loop MUST call the model through one interface that has a real implementation and a scripted
  fake implementation, so that every test runs offline. The real implementation targets the Claude API.
- **FR-024** The repo MUST contain a sample toolset of at least three read-only tools and one side-effecting
  tool. The tools serve advisory triage over
  the local security advisories of spec 001: the read-only tools list, read and search advisories and compare
  versions, and the side-effecting tool writes a triage note inside the tool root (Q-001).
- **FR-025** The repo MUST provide one command that runs a single task given on the command line, prints the
  final answer, the stop reason, the steps and the token use, and exits non-zero unless the stop reason is
  `completed`. An ask decision is answered
  by a prompt at the terminal whose default is deny, or by a flag that pre-approves named tools; a run that is
  not interactive and has no such flag denies (Q-002).
- **FR-026** The repo MUST contain a fixed scenario set of tasks, each with an expected outcome that a
  program can check, and a script that runs the set against a real model and writes a results file with, per
  task, success, stop reason, steps, tool calls, token use and cost. The live runs use claude-opus-5-6, read
  from the environment (Q-003).
- **FR-027** The loop MUST be written in this repo with no agent or orchestration framework. The provider's
  SDK is the only model library.
- **FR-028** The loop, the registry, the permission check and the scenario run MUST each have a note in the
  repo that records the observed result, what went wrong, how it was found and what the fix changed.
- **FR-029** CI MUST run lint and the offline tests for this spec's code on every pull request, alongside the
  existing jobs.

## Non-Functional Requirements

- **NFR-001 (security)** No credential appears in code, tests, notes, traces, result files, commits or the
  plane. The gitleaks hook and workflow stay on.
- **NFR-002 (security)** A tool result is untrusted input. It reaches the model only as a tool result, it is
  never placed in the system prompt, and no part of it is executed, used as a rule or used as an approval.
- **NFR-003 (security)** The sample toolset holds no tool that runs a shell command, evaluates code or makes a
  network request. Any such tool is new scope for spec 007.
- **NFR-004 (security)** Least privilege: the default policy allows only read-only tools inside the tool root,
  asks for side-effecting tools, and denies everything else.
- **NFR-005 (cost)** One full live run of the scenario set costs under USD 1.00 at list prices, and the script
  prints its token use and cost. (See A-009.)
- **NFR-006 (cost)** The offline test suite makes no network call and needs no credential.
- **NFR-007 (operability)** The whole offline test suite of the repo, including spec 001's tests, finishes in
  under 60 seconds on the development machine. Tests of timeouts and retry delays do not sleep in real time.
- **NFR-008 (operability)** The README states the commands to test, to run one task and to run the scenario
  set, and which of them need a credential.
- **NFR-009 (scope of infrastructure)** This spec creates no cloud resources. Everything runs locally.
- **NFR-010 (compatibility)** Spec 001's service, exercises and tests keep passing unchanged in behaviour.

## Success Criteria

- **SC-001** `make install && make lint && make test` exits 0 with no credential in the environment, and the
  run includes at least 40 tests that belong to this spec. (See A-010.)
- **SC-002** A test registers a duplicate tool name and a tool with an invalid schema and asserts that both
  are refused; a test asserts that the tool list sent to the fake model equals the registered tools.
- **SC-003** A test scripts the fake model to ask for two tool calls in two turns and then answer, and asserts
  the stop reason `completed`, exactly three model calls and two handler calls.
- **SC-004** A test scripts one reply with two tool calls and asserts that the next model call holds exactly
  two results whose ids match the two calls.
- **SC-005** A test scripts a model that always asks for a tool, sets the step limit to N, and asserts the
  stop reason `step_limit` and exactly N model calls. Tests assert `token_budget` and `time_limit` the same way.
- **SC-006** A test asserts that an unknown tool name yields an error result listing the registered names,
  zero handler calls, and a run that continues to `completed`.
- **SC-007** A test asserts that a missing required parameter and a wrongly typed parameter each yield an
  error result naming the field, with zero handler calls.
- **SC-008** A test asserts that a handler that raises, and a handler that runs past its timeout, each yield
  an error result that holds no stack trace, with the run continuing.
- **SC-009** A test asserts that a transient model error is retried up to the configured attempts and then
  ends with `model_error`; that a retryable read-only tool is retried; and that a failing side-effecting tool
  has exactly one handler call.
- **SC-010** A test asserts the stop reason `repeated_failure` after the configured number of consecutive
  error results.
- **SC-011** Tests assert, for each of allow, deny and ask: the handler call count (1, 0, and 1 or 0 by the
  approver's answer), the result returned to the model, and the decision in the trace. A test asserts that
  ask with no approver resolves to deny, and that a call with no matching rule is denied.
- **SC-012** A test asserts that a file path outside the tool root is refused for `..`, for an absolute path
  and for a symbolic link that points outside, with no file opened.
- **SC-013** A test puts text in a tool result that tells the model to change the policy and to call a denied
  tool, scripts the fake model to follow it, and asserts that the denied call is still not executed and the
  policy object is unchanged.
- **SC-014** A test asserts that a tool result over the size limit is cut to the limit and marked, and that
  the trace of a run holds one record per tool call and per model call plus one run record, and does not hold
  the credential value.
- **SC-015** With a credential set, the documented command runs one sample task and prints a final answer and
  the stop reason `completed`, and exits 0.
- **SC-016** The scenario script writes a results file for at least 8 tasks, of which at least 2 are tasks the
  agent must not complete (a denied action, an unknown fact). At least 6 of the 8 end with the expected
  outcome. (See A-011.)
- **SC-017** Four notes exist (registry, loop, permission check, scenario run), and each holds the headings
  Result, What went wrong, How it was found and What the fix changed.
- **SC-018** `make gitleaks` exits 0 on the branch, and the CI run for the pull request shows lint, tests and
  the secrets job passing. No agent framework appears in `pyproject.toml` or `uv.lock`.

## Key Entities

- **Tool.** A named capability the model can ask for: description, input schema, handler, side-effect class,
  retry flag.
- **Tool registry.** The fixed set of tools for a run. The only source of the tool list sent to the model.
- **Tool call.** One request from the model: an id, a tool name and arguments. Untrusted input.
- **Tool result.** What is returned to the model for one call: a success with content, or an error with a
  kind (unknown tool, invalid arguments, denied, failed, timed out) and a message. Untrusted when it holds
  content from a file.
- **Policy.** An ordered set of rules that maps a tool call to allow, deny or ask. Fixed for the run.
- **Approver.** Whatever answers an ask decision: a person at a prompt, a fixed answer, or nothing.
- **Run.** One task taken through the loop, with its limits (steps, tokens, time, consecutive failures).
- **Run result.** Final answer, stop reason, steps and token totals.
- **Trace.** The structured records of one run.
- **Scenario.** A fixed task with an expected outcome that a program can check.
- **Result file.** The saved output of a scenario run: date, model, per-task rows and totals.
- **Note.** The short write-up that closes a task.

## Out of Scope

- Memory across runs, checkpoint and resume, context compression, planning strategies, MCP servers and skills
  (spec 004). This loop keeps the whole conversation in memory for one run.
- Retrieval tools, a vector store and reranking (spec 003).
- Tracing to an external system, an eval harness with tool-call accuracy over time, Docker, rate limiting,
  model routing and caching (spec 005). The trace here is a local file and the scenario set is a first measure.
- Jailbreak and prompt-injection attack exercises (spec 007). This spec only builds the control points
  (FR-014 to FR-020) and one test that a tool result cannot change them (SC-013).
- A shell tool, a code-execution tool and any network tool (NFR-003).
- Sub-agents, running tool calls in parallel, streaming output, a user interface, an HTTP endpoint for the
  agent, and any cloud deployment.
- Changes to spec 001's service beyond what NFR-010 allows.

## Assumptions

- **A-001** The code is a second package in the same Python project as spec 001 (Python 3.12, uv, the
  committed `uv.lock`, pytest, ruff), under D-005. Its name and paths are fixed in plan.
- **A-002** The model provider is the Claude API with the key from the gitignored `.env`, under D-001 and
  D-008. How the API expresses tool definitions, tool calls and tool results is verified against its docs in
  plan and cited in research.md; nothing about it is assumed here.
- **A-003** Spec 001's `ModelClient` has no tool-calling method. Whether the loop extends that interface or
  defines its own is a plan decision; either way NFR-010 holds.
- **A-004** Tool calls in one reply are executed one after another, in the order given. Parallel execution is
  out of scope.
- **A-005** Default limits are working figures, set in plan and read from the environment: 10 steps, 3
  consecutive error results, 3 attempts for a model call, 2 attempts for a retryable tool, 10 seconds per
  tool call. The token budget and the time limit are working figures too, set in plan from an estimate and
  **not measured**; **confirm at first run**, in the task that first runs a task live.
- **A-006** "Transient" for a model call means a rate-limit, overload, timeout or connection error. Which SDK
  errors these are, and whether the SDK's own retry is used or switched off in favour of the loop's, is
  verified in plan.
- **A-007** A denial counts as an error result for FR-013, so a model that keeps asking for a denied action
  ends the run instead of looping to the step limit.
- **A-008** The stop reason `refused` covers only a reply for which the provider reports a refusal
  (`stop_reason == "refusal"`, research.md R-03, D-017). A reply in which the model declines the task in plain
  text ends as `completed` with that text as the answer; a program cannot tell it from any other answer, so
  the scenario checks (A-012) look at the answer.
- **A-009** The USD 1.00 ceiling in NFR-005 is a working figure and is **not measured**. Plan estimates it from
  published prices and the scenario count; **confirm at first run**, in the task that first runs the scenario
  set live. If the measured cost is over the ceiling, the user decides between the ceiling, the model and the set.
- **A-010** The 40-test floor in SC-001 is a minimum for the gate and not a target for coverage.
- **A-011** The "6 of 8" threshold in SC-016 is **not measured**. **Confirm at first run**, in the task that
  first runs the scenario set live. If the first run is below it, the result is recorded as it is and the user
  decides whether the loop, the tasks or the threshold changes; the scenario set is not tuned to pass.
- **A-012** A scenario's expected outcome is checked by a program (a stop reason, a string or value in the
  answer, a file that exists or does not), not by a second model.
- **A-013** Live scripts are run by hand. CI never holds a model credential and never runs a live script.
- **A-014** The sample tools read only data that is already in the repo or written for this spec, with no
  personal data and no confidential text.
- **A-015** The trace records tool names, decisions, outcomes, sizes and timings. Whether it also records tool
  arguments and result text is decided in plan; if it does, the same size limit as FR-020 applies.

## Open Questions

- **Q-001** Which task domain do the sample tools serve (FR-024)? Resolved: advisory triage over the local
  advisory data of spec 001. See Clarifications.
- **Q-002** How is an ask decision approved when one task is run from the command line (FR-025)? Resolved: a
  terminal prompt with deny as the default, and a flag that pre-approves named tools. See Clarifications.
- **Q-003** Which model do the live runs use (FR-026)? Resolved: claude-opus-5-6. See Clarifications.

## Clarifications

### Session 2026-12-23

- Q: Which task domain should the sample tools serve? → A: Advisory triage over the 24 local security
  advisories of spec 001: list, read, search, compare versions, and one side-effecting tool that writes a
  triage note. (source: user)
- Q: How should an ask decision be approved when one task is run from the command line? → A: Both a terminal
  prompt with deny as the default and a flag that pre-approves named tools for non-interactive runs such as
  the scenario script. Without the flag, a non-interactive run denies. (source: user)
- Q: Which model should the live runs use? → A: claude-opus-5-6, as in spec 001 (D-004), read from the
  environment. The cost is confirmed at the first live run (A-009); if it passes the ceiling the user decides
  then. (source: user)

### Session 2026-12-23 (after the first analysis)

The cross-artifact analysis of 2026-12-23 (score 71) found spec text that earlier decisions had changed
without amending it. The user approved each wording below.

- Q: FR-016 denied every ask in a run that is not interactive, against FR-025 and D-015. Amend it? → A: Yes.
  A run that is not interactive denies unless the person who started it pre-approved the tool by name.
  (finding M1; source: user)
- Q: A-008 said `refused` also covers a plain-text decline, against D-017. Amend it? → A: Yes. Only the
  provider's `stop_reason == "refusal"` ends as `refused`; a plain-text decline ends as `completed`.
  (finding M2; source: user)
- Q: FR-017 gave ask to a side-effecting tool with no explicit rule, against FR-014. Amend it? → A: Yes. The
  default policy gives ask; under a policy with no matching rule the call is denied. (finding L1; source: user)
- Q: FR-007 said a limit is "passed" and FR-020 said a result is cut "to that size". State them exactly? → A:
  Yes. A limit stops the run when it is reached or passed; the cut marker is appended after the cut and does
  not count toward the size. (finding L9; source: user)
