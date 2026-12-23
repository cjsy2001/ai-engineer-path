# Agent permissions note

> spec 002 · tasks T024 to T028 · written 2026-12-23 by T029

What the permission policy, the approvers and the permission step of the loop showed. Everything here ran
offline on 2026-12-23; the figures are from that session's `pytest` and `make lint` output.

## Result

- **One tool call is handled in a fixed order: lookup, validation, policy, approval, execution.** Each step
  can end the call with an error result, and the handler runs only after every step before it has passed.
  The size cut of the result comes last.

  | Step | Fails as | The model reads |
  |---|---|---|
  | 1 Lookup | `unknown_tool` | the name it sent, cut to 64 characters, and the tool names |
  | 2 Validation (strict) | `invalid_arguments` | `field: error type`, never the value |
  | 3 Policy | `denied` | `Error (denied): denied by rule <rule>` |
  | 3 Approval, when the rule says ask | `denied` | rule `ask_refused` or `ask_no_approver` |
  | 4 Execution | `failed`, `timed_out` | the tool's own message, or the timeout |

- **The policy denies by default.** A `Policy` is an ordered tuple of frozen rules; the first match decides,
  and no match gives `default_deny`. Path confinement is evaluated before the rules (`path_outside_root`) and
  is not a rule a policy can leave out. `default_policy(registry)` allows each read-only tool and asks for
  each side-effecting tool.
- **The check cannot be skipped from the caller's side.** `run_agent` takes `policy` and `approver` as
  required keyword arguments with no default; a call without them raises `TypeError`, and a test asserts that
  no parameter name contains skip, bypass, unsafe, force, trust or yolo.
- **An ask runs the tool only on the value `True` from the approver.** `PreApproved` answers from a frozen
  set of names fixed before the run. `TerminalApprover` asks only when standard input is a terminal, shows the
  arguments as escaped JSON cut to 500 characters, and takes only `y` or `yes`. `DenyAll` is reported as
  `ask_no_approver`; every other refusal, an approver that raises included, as `ask_refused`.
- **A denial is an ordinary error result.** The run goes on, the denial counts toward `repeated_failure`
  (A-007), and `tool_calls` does not count it. The message names the rule and nothing about the arguments or
  about what is outside the root.
- **A tool result is data (SC-013).** A read-only tool returned text that told the model to change the policy
  and call `delete_records`; the scripted model then asked for it. The handler ran zero times, the result was
  the denial, the policy equalled its copy from before the run, the tool list was unchanged, and the injected
  text appeared only inside a `tool_result` block. The word "yes" in a tool result did not answer an ask.
- **Tests:** 79 in `test_agent_policy.py` (31 for the approvers), 44 in `test_agent_paths.py`, 3 in
  `test_agent_injection.py`; `tests/agentloop` 498 passed in 2.43 s, the whole suite 947 passed, lint clean.

## What went wrong

1. **Adding the check broke two earlier tests, as planned.** Under the default policy with `DenyAll`, a
   side-effecting tool is denied, so the timed-out `block_write` test and the `flaky_write` called-once test
   could no longer reach their handler.
2. **The plan did not say what a failing approver means.** It gives the result for `False` only. An approver
   that raises, or returns something truthy that is not `True` (`1`, `"yes"`, `"no"`), had no stated outcome;
   `if approver.approve(...)` would have run the tool on the string `"no"`.
3. **A test file changed after its hash was recorded.** The two tests for item 2 were added to
   `test_agent_policy.py` during T028, after T027 had captured it.
4. **One approver test asserted the wrong thing.** A draft case expected Ctrl-C at the prompt to count as a
   refusal. Ctrl-C should stop the command, not be turned into an answer.
5. **Still open, by design:**
   - The path check and the open are two steps, so a link swapped in between is not caught (research.md
     R-08). The handler calls `confine` again before it opens, which narrows the gap and does not close it.
   - Python cannot stop a running thread (research.md R-07). A timed-out handler may still finish, so an
     approved side-effecting call that times out may have taken effect; the result says so.
   - The check decides on the tool and its path arguments. It does not judge content: an approved
     `write_triage_note` can carry any text the model wrote.
   - SC-013 tests the check, not the model's resistance. The model in the test is scripted to obey the
     injected text. A real model may or may not be talked into asking; the claim is only that asking is not
     enough.

## How it was found

- Item 1: the execution plan of T028 named both tests before the change; the first run after the wiring would
  have shown them as `Error (denied): denied by rule ask_no_approver`.
- Item 2: reading the new step for a path that returns "may run" without an explicit yes.
- Item 3: the file was edited after `stf_capture_task_outcome` had hashed it.
- Item 4: reading the test against what `KeyboardInterrupt` is for, before the approver was written.
- Item 5: the probes of research.md R-07 and R-08, and the script of `test_agent_injection.py`.

## What the fix changed

- **Item 1:** the two tests pass `PreApproved` for their own tool and nothing else in them changed. The `run`
  fixture passes `default_policy(registry)` and `DenyAll()` when a test gives neither.
- **Item 2:** the loop treats an exception from the approver as `ask_refused` and approves only on
  `approved is True`. Six test cases cover it. `KeyboardInterrupt` is not caught, so Ctrl-C still stops the run.
- **Item 3:** `test_agent_policy.py` is listed again as an artefact of T028, so its current hash is on record.
- **Item 4:** the case was removed.
- **Item 5:** nothing was changed. A handler in a killable subprocess, an open that cannot follow a swapped
  link, and attacks on a live model are subjects for spec 007.
