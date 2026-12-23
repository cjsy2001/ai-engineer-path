"""The one interface through which the service and the exercises call a model."""

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


@dataclass(frozen=True)
class Usage:
    """Token use of one model call."""

    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


@dataclass(frozen=True)
class ModelReply:
    """What one model call returned.

    `parsed` is the structured object of an `extract` call, or None when the model gave none.
    `text` is the raw text of a `complete` call. A reply is not trusted until it is validated.
    """

    stop_reason: str
    parsed: Any | None = None
    text: str | None = None
    usage: Usage = field(default_factory=Usage)


@runtime_checkable
class ModelClient(Protocol):
    def extract(self, system: str, document: str, schema: type[BaseModel]) -> ModelReply:
        """Structured call: ask for an object that matches `schema`. The service uses only this."""
        ...

    def complete(self, system: str, user: str) -> ModelReply:
        """Plain-text call with no output format."""
        ...
