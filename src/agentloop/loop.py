"""The agent loop: send, run the tool calls, return one result per call, repeat until an answer.

`run_agent` is the whole loop, written by hand on the `AgentModel` interface. The conversation
is append-only: the system prompt and the tool list are fixed for the run, an assistant turn is
stored as received, and nothing already sent is ever changed (research.md R-04).

The model's reply is untrusted. Tool calls run only when the stop reason is `tool_use`
(research.md R-02), and every call gets exactly one result, in order, in a single user message.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from agentloop.config import RunLimits
from agentloop.model.base import AgentModel, ToolCall
from agentloop.tools.registry import ToolContext, ToolRegistry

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
    """What handling one call produced: the result, and whether its handler was started."""

    result: ToolResult
    reached_handler: bool = False


def _error(call: ToolCall, kind: ToolResultKind, message: str) -> ToolResult:
    return ToolResult(call.id, kind, f"Error ({kind}): {message}", is_error=True)


def _handle(call: ToolCall, registry: ToolRegistry, context: ToolContext) -> _Handled:
    """Handle one tool call. The handler runs only after every step before it has passed."""
    # 1. Lookup. The name is the model's text: it is echoed only after it is cut to size.
    tool = registry.get(call.name) if isinstance(call.name, str) else None
    if tool is None:
        name = str(call.name)[:MAX_NAME_CHARS]
        known = ", ".join(registry.names())
        return _Handled(
            _error(call, "unknown_tool", f"there is no tool named {name!r}; the tools are: {known}")
        )

    # 4. Execution.
    arguments = tool.input_model.model_validate(call.input, strict=True)
    text = tool.handler(arguments, context)
    return _Handled(ToolResult(call.id, "ok", text, is_error=False), reached_handler=True)


def run_agent(
    task: str,
    *,
    system: str,
    model: AgentModel,
    registry: ToolRegistry,
    limits: RunLimits,
    context: ToolContext,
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
        return RunResult(
            answer=answer,
            stop_reason=stop_reason,
            detail=detail,
            steps=steps,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            tool_calls=tool_calls,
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

        turn = model.respond(system, messages, tools)
        steps += 1
        input_tokens += turn.usage.input_tokens
        output_tokens += turn.usage.output_tokens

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
            return finish(reason)

        results: list[ToolResult] = []
        for call in turn.tool_calls:
            handled = _handle(call, registry, context)
            tool_calls += handled.reached_handler
            results.append(handled.result)

            # Error results in a row, counted per call across replies; a success resets it.
            errors_in_a_row = 0 if handled.result.kind == "ok" else errors_in_a_row + 1
            if errors_in_a_row >= limits.max_consecutive_errors:
                return finish("repeated_failure")
            if out_of_time():
                return finish("time_limit")
        messages.append({"role": "user", "content": [result.block() for result in results]})
