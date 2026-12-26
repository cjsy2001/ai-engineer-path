"""The one interface the loop has to a model, and the values that cross it.

The loop knows nothing about a provider SDK: it sends a system prompt, the conversation and the
tool definitions, and gets a `ModelTurn` back. See specs/002-agent-loop/data-model.md.
"""

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class ToolCall:
    """One tool call the model asked for. Untrusted: any name, and any JSON value as input."""

    id: str
    name: str
    input: Any


@dataclass(frozen=True)
class TurnUsage:
    """Tokens of one reply. `input_tokens` includes any cache fields the provider reports."""

    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ModelTurn:
    """One reply of the model.

    `content` is the reply's content blocks as the provider returned them. The loop does not
    read it: it appends it to the conversation unchanged, thinking blocks included.
    """

    stop_reason: str
    content: Any
    tool_calls: tuple[ToolCall, ...] = ()
    text: str = ""
    usage: TurnUsage = TurnUsage()


@runtime_checkable
class AgentModel(Protocol):
    def respond(self, system: str, messages: list[dict], tools: list[dict]) -> ModelTurn:
        """Send one request. Raises `TransientModelError` or `PermanentModelError`."""
        ...
