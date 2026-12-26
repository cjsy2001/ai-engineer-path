# Agent loop note

> spec 002 · tasks T016 to T023 and T030 to T031 · written 2026-12-23 by T032

What the loop, its limits, its handling of bad calls, its retries and its trace showed. Everything here ran
offline against the scripted model on 2026-12-23; the figures are from that session's `pytest` and
`make lint` output.

## Result

- **The loop is one function, `run_agent`, written on the `AgentModel` interface.** It sends the
  conversation, runs the tool calls of the reply, returns one result per call in a single user message, and
  repeats until the model answers or a limit ends the run. The conversation is append-only: the system prompt
  and the tool list are fixed for the run and an assistant turn is stored as received.
- **A step is one model call.** A failed attempt is not a step. Two tool turns and an answer are three steps;
  a step limit of N means exactly N model calls.
- **How a reply ends or continues a run:**

  | API stop reason | Loop action | Run stop reason |
  |---|---|---|
  | `tool_use` | handle the calls, continue | (none yet) |
  | `tool_use` with no call in the reply | run nothing | `model_error`, detail `tool_use_without_calls` |
  | `end_turn` | the text is the answer (empty text is an empty answer) | `completed` |
  | `refusal` | read no content, run no tool | `refused` |
  | any other value (`max_tokens`, `pause_turn`, ...) | run no tool | `model_error`, detail the API value |

- **What else ends a run:**

  | Run stop reason | When |
  |---|---|
  | `step_limit` | steps `>=` `max_steps` |
  | `token_budget` | input plus output tokens `>=` `token_budget` |
  | `time_limit` | elapsed time `>=` `time_limit_seconds`, checked also after each tool call |
  | `repeated_failure` | `max_consecutive_errors` error results in a row, counted per call across replies |
  | `model_error` | a permanent model error, or a transient one after `model_attempts` attempts |

  Limits are checked before each model call and again after each reply, before its tools run. When several
  are reached at one check the reason is the first of steps, tokens, time.
- **The tool calls of the last reply are not executed.** When a limit is reached after a reply, the results
  of its calls could never be sent to the model, and a side effect that nobody reads is the worse outcome.
  The same holds for the calls after the one that ended the run with `repeated_failure` or `time_limit`.
  The trace records each of them as `not_run`.
- **A bad call is answered, not executed and not raised.** An unknown tool, invalid arguments, a handler
  that raises and a handler past its timeout each give an error result (`Error (<kind>): <message>`) and the
  run goes on. A handler's own `ToolError` text goes to the model; any other exception is reported by class
  name only, so no host path or stack trace reaches the model. A result over `max_result_chars` is cut and
  marked once, before it is first sent.
- **Retries are bounded and owned by the loop.** The model call is tried `model_attempts` times on a
  transient error with a delay of `0.5 × 2^(attempt − 1)` s capped at 8 s; a permanent error ends the run at
  once. A tool is retried only when it is read-only, flagged retryable and raised `TransientToolError`. A
  side-effecting tool and a timed-out tool are called exactly once.
- **The trace holds one record per model call, per tool call and per run.** Every record has `run_id`, `seq`
  and `type`; the `run` record is written on every way out and is last. A tool-call record holds the
  arguments as JSON text cut to `max_result_chars`, the decision and rule, the outcome, attempts, latency,
  the size of the result before the cut and whether it was cut. It never holds the result text, and no
  record holds the credential.
- **Tests:** 25 for the loop, 22 for limits, 31 for bad calls, 20 for retries, 42 for the trace;
  `tests/agentloop` 541 passed in 3.17 s and the whole suite 990 passed in 6.46 s after T031.

## What went wrong

1. **A limits test did not test what its name said.** Its script ended before the time limit was reached, so
   it passed for another reason. The same file imported a name it did not use.
2. **The whole suite took 44 to 48 s twice**, against a budget of seconds (NFR-007).
3. **The data model left four things about a trace record open**, and each needed a choice before the tests
   could be written:
   - `arguments (cut)`: the input of a call is any JSON value, and a value cannot be cut to a length.
   - `result_chars`: the size before the cut, or of what was sent.
   - `decision` and `rule` for an ask: the plan names `ask_refused` and `ask_no_approver` as rules, and says
     nothing for an approved ask.
   - `model` in the run record: the `AgentModel` interface has one method and no name.
4. **A trace test file changed after its hash was recorded.** One assertion was written loosely
   (`a is b or a == b`) and one test built its own registry in the middle of the test body.
5. **A failed model call had no place in the counts.** `steps` does not count it, and the trace still owes
   one record per model call.

## How it was found

- Item 1: reading the test against its script while the limits were implemented; `make lint` for the import.
- Item 2: the time line of `pytest`. `uptime` showed a load average of 22 on the machine; later runs of the
  same suite took 5 to 10 s.
- Item 3: writing the expected record of each case by hand before `trace.py` existed.
- Item 4: reading the test file again after the implementation passed.
- Item 5: the test for a model call that fails three times: what `step` should its record carry?

## What the fix changed

- **Item 1:** the test was removed and the unused import with it; the time limit is covered by tests whose
  injected clock passes the limit.
- **Item 2:** nothing in the code. The figure is recorded as machine load, and the suite's time is checked
  again in the final review.
- **Item 3:** the choices are fixed by tests. Arguments are recorded as escaped JSON text, cut to
  `max_result_chars`. `result_chars` is the size before the cut. An ask records the decision `ask` with the
  asking rule when approved, and `ask_refused` or `ask_no_approver` when not, the same rule the model reads
  in the denial. The model classes carry a `name` (`scripted`, or the configured model id) and the loop reads
  it, without a change to the interface.
- **Item 4:** the test file is listed again as an artefact of T031, so its current hash is on record.
- **Item 5:** a failed model call writes a `model_call` record with `error` set, no `stop_reason`, no tokens
  and the step it would have been; `steps` in the run record and in the result stays as it was.
