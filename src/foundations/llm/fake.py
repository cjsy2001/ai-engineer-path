"""A scripted model client, so every test runs with no network and no credential."""

from collections.abc import Iterable
from dataclasses import dataclass

from pydantic import BaseModel

from foundations.llm.base import ModelReply


@dataclass(frozen=True)
class Call:
    """The arguments of one call, kept so a test can assert what the model was sent."""

    method: str
    system: str
    content: str
    schema: type[BaseModel] | None = None


class FakeClient:
    """Returns the scripted replies in order, whichever method is called.

    A scripted exception is raised in place of a reply. Every call is counted and recorded,
    the failing ones included.
    """

    def __init__(self, script: Iterable[ModelReply | BaseException]) -> None:
        self._script = list(script)
        self.calls: list[Call] = []

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def extract(self, system: str, document: str, schema: type[BaseModel]) -> ModelReply:
        return self._next(Call("extract", system, document, schema))

    def complete(self, system: str, user: str) -> ModelReply:
        return self._next(Call("complete", system, user))

    def _next(self, call: Call) -> ModelReply:
        self.calls.append(call)
        if not self._script:
            raise AssertionError(f"FakeClient script is exhausted at call {len(self.calls)}")
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item
