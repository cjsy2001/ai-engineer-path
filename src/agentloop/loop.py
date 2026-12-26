"""The agent loop: send, run the tool calls, return one result per call, repeat until an answer.

`run_agent` is the whole loop, written by hand on the `AgentModel` interface. The conversation
is append-only: the system prompt and the tool list are fixed for the run, an assistant turn is
stored as received, and nothing already sent is ever changed (research.md R-04).

The model's reply is untrusted. Tool calls run only when the stop reason is `tool_use`
(research.md R-02), and every call gets exactly one result, in order, in a single user message.
"""

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ValidationError

from agentloop.approval import ApprovalRequest, Approver, DenyAll
from agentloop.config import RunLimits
from agentloop.errors import (
    PermanentModelError,
    ToolError,
    TransientModelError,
    TransientToolError,
)
from agentloop.model.base import AgentModel, ToolCall
from agentloop.policy import Decision, Policy
from agentloop.tools.registry import Tool, ToolContext, ToolRegistry
from agentloop.trace import Trace

ToolResultKind = Literal[
    "ok", "unknown_tool", "invalid_arguments", "denied", "failed", "timed_out", "not_run"
]
StopReason = Literal[
    "completed",
    "step_limit",
    "token_budget",
    "time_limit",
    "repeated_failure",
    "model_error",
    "refused",
]

MAX_NAME_CHARS = 64
MAX_VALIDATION_ERRORS = 10
# The delay before model attempt n + 1 is base * 2^(n - 1), capped: the SDK's own figures.
RETRY_BASE_SECONDS = 0.5
RETRY_CAP_SECONDS = 8.0
# The rule names of an ask that nobody approved. They are not rules of a policy.
ASK_REFUSED = "ask_refused"
ASK_NO_APPROVER = "ask_no_approver"


@dataclass(frozen=True)
class ToolResult:
    """The result of one tool call, as it is sent to the model. `not_run` is never sent."""

    tool_use_id: str
    kind: ToolResultKind
    content: str
    is_error: bool
    cut: bool = False

    def block(self) -> dict:
        """The `tool_result` content block for the API."""
        return {
            "type": "tool_result",
            "tool_use_id": self.tool_use_id,
            "content": self.content,
            "is_error": self.is_error,
        }


@dataclass(frozen=True)
class RunResult:
    """What a run returns, whatever ended it (FR-021)."""

    # The id of the trace that was passed to `run_agent`.
    run_id: str
    # Set only for `completed`; an empty string when the reply held no text.
    answer: str | None
    stop_reason: StopReason
    # For `model_error`: the API stop reason, the error class, or `tool_use_without_calls`.
    detail: str | None
    # Model calls made; failed attempts are not counted.
    steps: int
    input_tokens: int
    output_tokens: int
    # Calls that reached a handler.
    tool_calls: int


@dataclass(frozen=True)
class _Handled:
    """What handling one call produced: the result, and what the trace records about it."""

    result: ToolResult
    # The registered name, or the model's text made printable when there is no such tool.
    tool: str
    # Size of the result before the cut.
    result_chars: int
    # Null when the call never reached the policy.
    decision: str | None = None
    rule: str | None = None
    # Handler attempts made; 0 when the call never reached its handler.
    attempts: int = 0
    latency_ms: int = 0

    @property
    def reached_handler(self) -> bool:
        return self.attempts > 0


def _ms(seconds: float) -> int:
    return int(round(seconds * 1000))


def _cut(text: str, limit: int) -> tuple[str, bool]:
    """Cut text to `limit` characters and append the marker, which does not count (FR-020)."""
    if len(text) <= limit:
        return text, False
    marker = f"[cut: the result was {len(text)} characters, the limit is {limit}]"
    return f"{text[:limit]}\n{marker}", True


def _result(
    call: ToolCall, kind: ToolResultKind, text: str, limits: RunLimits
) -> tuple[ToolResult, int]:
    """The result of one call and its size before the cut.

    An error is `Error (<kind>): <message>`; either is cut to size. The cut happens here, before
    the text is first sent, and never afterwards (research.md R-04).
    """
    full = text if kind == "ok" else f"Error ({kind}): {text}"
    content, cut = _cut(full, limits.max_result_chars)
    return ToolResult(call.id, kind, content, is_error=kind != "ok", cut=cut), len(full)


def _printable(text: object, limit: int = MAX_NAME_CHARS) -> str:
    """Text written by the model, made safe to echo: cut to size, nothing unprintable."""
    return "".join(char if char.isprintable() else "?" for char in str(text)[:limit])


def _recorded_arguments(arguments: object, limits: RunLimits) -> str:
    """The arguments of a call as the trace holds them: escaped JSON text, cut to size.

    They are the model's text, recorded before validation, so they can be any JSON value.
    """
    try:
        text = json.dumps(arguments, ensure_ascii=True, default=str)
    except (TypeError, ValueError):
        text = "(not JSON)"
    return text[: limits.max_result_chars]


def _validation_message(error: ValidationError) -> str:
    """`field: error type` for each error. The invalid value itself is never echoed."""
    errors = error.errors(include_url=False, include_context=False, include_input=False)
    parts = [
        f"{'.'.join(_printable(item) for item in entry['loc']) or '(arguments)'}: {entry['type']}"
        for entry in errors[:MAX_VALIDATION_ERRORS]
    ]
    if len(errors) > MAX_VALIDATION_ERRORS:
        parts.append(f"and {len(errors) - MAX_VALIDATION_ERRORS} more")
    return "; ".join(parts)


def _attempt(tool: Tool, arguments: BaseModel, context: ToolContext, limits: RunLimits):
    """Run the handler once under the timeout. Returns `(kind, text, transient)`.

    The handler runs in a daemon thread and the loop waits `tool_timeout_seconds` for it. Python
    cannot stop a running thread (research.md R-07): a timed-out handler may still finish, which
    is why the message of a side-effecting tool says so. A daemon thread is not joined at exit,
    so a hung handler cannot hang the process.
    """
    box: dict[str, object] = {}

    def target() -> None:
        try:
            box["value"] = tool.handler(arguments, context)
        except Exception as error:  # noqa: BLE001 - every handler failure becomes a result
            box["error"] = error

    thread = threading.Thread(target=target, name=f"tool-{tool.name}", daemon=True)
    thread.start()
    thread.join(limits.tool_timeout_seconds)
    if thread.is_alive():
        message = f"the tool did not finish in {limits.tool_timeout_seconds:g} s"
        if tool.side_effect == "side_effecting":
            message += "; the action may still have taken effect"
        # Not transient: the first attempt is still running, so it is never retried.
        return "timed_out", message, False

    error = box.get("error")
    if isinstance(error, ToolError):
        # Written by the tool author for the model.
        return "failed", error.message, isinstance(error, TransientToolError)
    if error is not None:
        # Never str(error): it can hold a host path or a stack trace.
        return "failed", f"internal error in tool ({type(error).__name__})", False
    value = box.get("value")
    if not isinstance(value, str):
        message = f"internal error in tool (returned {type(value).__name__}, not text)"
        return "failed", message, False
    return "ok", value, False


def _execute(tool: Tool, arguments: BaseModel, context: ToolContext, limits: RunLimits):
    """Run the handler with a bounded retry. Returns `(kind, text, attempts)`.

    Only a read-only tool flagged retryable is retried, and only when it raised
    `TransientToolError`. A side-effecting tool is called exactly once whatever it raises: a
    second call could repeat the effect (FR-012).
    """
    retried = tool.side_effect == "read_only" and tool.retryable
    allowed = limits.tool_attempts if retried else 1
    attempts = 0
    while True:
        attempts += 1
        kind, text, transient = _attempt(tool, arguments, context, limits)
        if not transient or attempts >= allowed:
            return kind, text, attempts


def _permit(
    tool: Tool, arguments: BaseModel, context: ToolContext, policy: Policy, approver: Approver
) -> tuple[Decision, str, bool]:
    """Decide one validated call: the policy's decision, the rule that settled it, and whether
    the call may run.

    Only two paths say it may run: an allow rule, and an ask rule that the approver answered
    with True. Anything else, an approver that raises included, is a denial.
    """
    outcome = policy.check(tool, arguments, context)
    if outcome.decision is Decision.ALLOW:
        return outcome.decision, outcome.rule, True
    if outcome.decision is not Decision.ASK:
        return Decision.DENY, outcome.rule, False
    if isinstance(approver, DenyAll):
        return outcome.decision, ASK_NO_APPROVER, False
    try:
        approved = approver.approve(ApprovalRequest(tool.name, arguments.model_dump()))
    except Exception:  # noqa: BLE001 - an approver that fails has not approved
        return outcome.decision, ASK_REFUSED, False
    # `is True`: a truthy value that is not the answer yes does not approve.
    if approved is True:
        return outcome.decision, outcome.rule, True
    return outcome.decision, ASK_REFUSED, False


def _handle(
    call: ToolCall,
    registry: ToolRegistry,
    context: ToolContext,
    limits: RunLimits,
    policy: Policy,
    approver: Approver,
    clock: Callable[[], float],
) -> _Handled:
    """Handle one tool call. The order is fixed, each step can end the call with an error
    result, and the handler runs only after every step before it has passed."""

    def done(kind: ToolResultKind, text: str, tool_name: str, **recorded) -> _Handled:
        result, chars = _result(call, kind, text, limits)
        return _Handled(result, tool=tool_name, result_chars=chars, **recorded)

    # 1. Lookup. The name is the model's text: it is echoed only after it is cut to size.
    tool = registry.get(call.name) if isinstance(call.name, str) else None
    if tool is None:
        name = str(call.name)[:MAX_NAME_CHARS]
        known = ", ".join(registry.names())
        message = f"there is no tool named {name!r}; the tools are: {known}"
        return done("unknown_tool", message, _printable(call.name))

    # 2. Validation. Strict, so a string is not accepted for a number (research.md R-06).
    try:
        arguments = tool.input_model.model_validate(call.input, strict=True)
    except ValidationError as error:
        return done("invalid_arguments", _validation_message(error), tool.name)

    # 3. Permission. Decided on the validated arguments, before the handler; there is no
    # argument and no branch that skips it (FR-014). The message names the rule and nothing
    # about the arguments.
    decision, rule, allowed = _permit(tool, arguments, context, policy, approver)
    if not allowed:
        message = f"denied by rule {rule}"
        return done("denied", message, tool.name, decision=decision.value, rule=rule)

    # 4. Execution, then 5. the size of the result.
    started = clock()
    kind, text, attempts = _execute(tool, arguments, context, limits)
    return done(
        kind,
        text,
        tool.name,
        decision=decision.value,
        rule=rule,
        attempts=attempts,
        latency_ms=_ms(clock() - started),
    )


def run_agent(
    task: str,
    *,
    system: str,
    model: AgentModel,
    registry: ToolRegistry,
    limits: RunLimits,
    context: ToolContext,
    policy: Policy,
    approver: Approver,
    trace: Trace,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> RunResult:
    """Run one task to a `RunResult`. A model, tool or policy failure is a result, not a raise."""
    registry.freeze()
    # Built once: the tool list is part of the request prefix and must not change during a run.
    tools = registry.definitions()
    messages: list[dict] = [{"role": "user", "content": task}]
    steps = input_tokens = output_tokens = tool_calls = errors_in_a_row = 0
    started = clock()

    def finish(
        stop_reason: StopReason, *, answer: str | None = None, detail: str | None = None
    ) -> RunResult:
        """Every way out of the run: write the `run` record, last, and build the result."""
        trace.write(
            "run",
            stop_reason=stop_reason,
            detail=detail,
            steps=steps,
            tool_calls=tool_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            elapsed_ms=_ms(clock() - started),
            model=str(getattr(model, "name", type(model).__name__)),
        )
        return RunResult(
            run_id=trace.run_id,
            answer=answer,
            stop_reason=stop_reason,
            detail=detail,
            steps=steps,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            tool_calls=tool_calls,
        )

    def record_model_call(attempts: int, since: float, turn=None, error=None) -> None:
        trace.write(
            "model_call",
            # A failed call is not a step; its record carries the step it would have been.
            step=steps if error is None else steps + 1,
            attempts=attempts,
            stop_reason=None if turn is None else turn.stop_reason,
            error=None if error is None else str(error),
            input_tokens=0 if turn is None else turn.usage.input_tokens,
            output_tokens=0 if turn is None else turn.usage.output_tokens,
            latency_ms=_ms(clock() - since),
        )

    def record_tool_call(call: ToolCall, handled: _Handled | None) -> None:
        """One record per call. `handled` is None for a call that was not run."""
        trace.write(
            "tool_call",
            step=steps,
            tool_use_id=str(call.id),
            tool=_printable(call.name) if handled is None else handled.tool,
            arguments=_recorded_arguments(call.input, limits),
            decision=None if handled is None else handled.decision,
            rule=None if handled is None else handled.rule,
            outcome="not_run" if handled is None else handled.result.kind,
            attempts=0 if handled is None else handled.attempts,
            latency_ms=0 if handled is None else handled.latency_ms,
            result_chars=0 if handled is None else handled.result_chars,
            cut=False if handled is None else handled.result.cut,
        )

    def out_of_time() -> bool:
        return clock() - started >= limits.time_limit_seconds

    def limit_reached() -> StopReason | None:
        """The limit that ends the run now, if any. A limit is reached at equal or above; when
        several are, the reason is the first of steps, tokens, time (research.md R-12)."""
        if steps >= limits.max_steps:
            return "step_limit"
        if input_tokens + output_tokens >= limits.token_budget:
            return "token_budget"
        if out_of_time():
            return "time_limit"
        return None

    while True:
        # Checked before each model call.
        if (reason := limit_reached()) is not None:
            return finish(reason)

        # The loop owns the retry (the SDK's is off), so the attempts are bounded once and a
        # failed attempt is not a step (research.md R-05).
        attempt = 0
        asked = clock()
        while True:
            attempt += 1
            try:
                turn = model.respond(system, messages, tools)
                break
            except PermanentModelError as error:
                record_model_call(attempt, asked, error=error)
                return finish("model_error", detail=str(error))
            except TransientModelError as error:
                if attempt >= limits.model_attempts:
                    record_model_call(attempt, asked, error=error)
                    return finish("model_error", detail=str(error))
                sleep(min(RETRY_BASE_SECONDS * 2 ** (attempt - 1), RETRY_CAP_SECONDS))
        steps += 1
        input_tokens += turn.usage.input_tokens
        output_tokens += turn.usage.output_tokens
        record_model_call(attempt, asked, turn=turn)

        if turn.stop_reason == "end_turn":
            return finish("completed", answer=turn.text)
        if turn.stop_reason == "refusal":
            return finish("refused")
        if turn.stop_reason != "tool_use":
            # A tool_use block under any other stop reason can be incomplete and must not run.
            return finish("model_error", detail=turn.stop_reason)
        if not turn.tool_calls:
            # Nothing to answer, and an empty user message would be rejected.
            return finish("model_error", detail="tool_use_without_calls")

        messages.append({"role": "assistant", "content": turn.content})

        # Checked again after the reply, before its tools run. When a limit ends the run here,
        # the calls of this reply are not run: their results could never be sent, and a side
        # effect that nobody reads is the worse outcome.
        if (reason := limit_reached()) is not None:
            for call in turn.tool_calls:
                record_tool_call(call, None)
            return finish(reason)

        results: list[ToolResult] = []
        for position, call in enumerate(turn.tool_calls):
            handled = _handle(call, registry, context, limits, policy, approver, clock)
            tool_calls += handled.reached_handler
            results.append(handled.result)
            record_tool_call(call, handled)

            # Error results in a row, counted per call across replies; a success resets it.
            errors_in_a_row = 0 if handled.result.kind == "ok" else errors_in_a_row + 1
            reason = None
            if errors_in_a_row >= limits.max_consecutive_errors:
                reason = "repeated_failure"
            elif out_of_time():
                reason = "time_limit"
            if reason is not None:
                # The calls after this one are never run; the trace says so.
                for left in turn.tool_calls[position + 1 :]:
                    record_tool_call(left, None)
                return finish(reason)
        messages.append({"role": "user", "content": [result.block() for result in results]})
