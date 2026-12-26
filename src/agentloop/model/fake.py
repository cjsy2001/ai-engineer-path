"""A scripted model, so every test of the loop runs with no network and no credential."""

import copy
from collections.abc import Iterable
from dataclasses import dataclass

from agentloop.model.base import ModelTurn, ToolCall, TurnUsage


@dataclass(frozen=True)
class ModelCall:
    """What one call was sent, copied at the time of the call."""

    system: str
    messages: list[dict]
    tools: list[dict]


class ScriptedModel:
    """Returns the scripted turns in order; a scripted exception is raised in place of a turn.

    Every call is recorded, the failing ones included, as a deep copy: the loop keeps appending
    to the same message list, and a test must see what each call was sent at that moment. A call
    past the end of the script raises `AssertionError`, which is not a model error, so the loop
    does not catch it and the test fails.
    """

    # What the run record of a trace names as the model.
    name = "scripted"

    def __init__(self, script: Iterable[ModelTurn | BaseException]) -> None:
        self._script = list(script)
        self.calls: list[ModelCall] = []

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def respond(self, system: str, messages: list[dict], tools: list[dict]) -> ModelTurn:
        self.calls.append(ModelCall(system, copy.deepcopy(messages), copy.deepcopy(tools)))
        if not self._script:
            raise AssertionError(f"ScriptedModel script is exhausted at call {len(self.calls)}")
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _text_blocks(text: str) -> list[dict]:
    return [{"type": "text", "text": text}] if text else []


def tool_turn(
    *calls: ToolCall, text: str = "", input_tokens: int = 100, output_tokens: int = 20
) -> ModelTurn:
    """A reply that asks for the given tool calls, in order, shaped as the API returns it."""
    blocks = _text_blocks(text) + [
        {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}
        for call in calls
    ]
    return ModelTurn(
        stop_reason="tool_use",
        content=blocks,
        tool_calls=tuple(calls),
        text=text,
        usage=TurnUsage(input_tokens, output_tokens),
    )


def final_turn(
    text: str, *, stop_reason: str = "end_turn", input_tokens: int = 100, output_tokens: int = 20
) -> ModelTurn:
    """A reply with no tool call: an answer, or another stop reason such as `refusal`."""
    return ModelTurn(
        stop_reason=stop_reason,
        content=_text_blocks(text),
        text=text,
        usage=TurnUsage(input_tokens, output_tokens),
    )
