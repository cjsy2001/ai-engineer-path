"""The tool registry: the single source of the tool list, fixed before a run starts.

A tool is registered once, checked at registration (research.md R-06) and never changed: `Tool`
is frozen and the registry refuses `register` after `freeze()`. What the model is told comes
from here only, in registration order, so the tool list of a run is byte-stable (R-04).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from agentloop.errors import DuplicateToolError, InvalidToolError, RegistryFrozenError

TOOL_NAME_PATTERN = r"[a-z][a-z0-9_]{0,63}"


@dataclass(frozen=True)
class ToolContext:
    """The roots a tool may touch. Created by the caller; a tool call cannot change it."""

    advisory_root: Path = Path("data/advisories")
    notes_root: Path = Path(".agent/triage")


@dataclass(frozen=True)
class Tool:
    """One tool: what the model is told about it, and how the loop handles a call to it.

    `side_effect`, `retryable`, `path_params` and `path_root` are for the loop and the policy
    and are never sent to the model. `path_params` names the arguments that are paths relative
    to the root `path_root`; the policy confines each of them before the handler runs.
    """

    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[BaseModel, ToolContext], str]
    side_effect: Literal["read_only", "side_effecting"] = "read_only"
    retryable: bool = False
    path_params: tuple[str, ...] = ()
    path_root: Literal["advisories", "notes"] | None = None


class ToolRegistry:
    """Tools by name, in registration order."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._frozen = False

    @property
    def frozen(self) -> bool:
        return self._frozen

    def freeze(self) -> None:
        """Refuse every later `register`. The loop calls this when a run starts (FR-018)."""
        self._frozen = True

    def register(self, tool: Tool) -> None:
        """Add a tool, or raise: frozen registry, then an invalid tool, then a duplicate name."""
        if self._frozen:
            raise RegistryFrozenError("the registry is frozen; register tools before the run")
        _check(tool)
        if tool.name in self._tools:
            raise DuplicateToolError(f"a tool named {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    def definitions(self) -> list[dict]:
        """What the model is told: name, description and input schema per tool, nothing else."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_model.model_json_schema(),
            }
            for tool in self._tools.values()
        ]


def _check(tool: Tool) -> None:
    """The eight registration checks of research.md R-06. Raises `InvalidToolError`."""
    name = tool.name
    if not isinstance(name, str) or re.fullmatch(TOOL_NAME_PATTERN, name) is None:
        raise InvalidToolError(f"tool name {str(name)[:64]!r} does not match {TOOL_NAME_PATTERN}")
    if not isinstance(tool.description, str) or not tool.description.strip():
        raise InvalidToolError(f"tool {name!r}: the description is empty")

    model = tool.input_model
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        raise InvalidToolError(f"tool {name!r}: input_model is not a BaseModel subclass")
    try:
        schema = model.model_json_schema()
    except Exception as error:  # noqa: BLE001 - any failure to build a schema is one refusal
        raise InvalidToolError(
            f"tool {name!r}: input_model has no JSON Schema ({type(error).__name__})"
        ) from error
    if schema.get("type") != "object":
        raise InvalidToolError(f"tool {name!r}: the input schema is not of type object")
    if model.model_config.get("extra") != "forbid":
        raise InvalidToolError(f'tool {name!r}: input_model must set extra="forbid"')

    if tool.side_effect == "side_effecting" and tool.retryable:
        raise InvalidToolError(f"tool {name!r}: a side-effecting tool cannot be retryable")

    # A path argument the policy cannot find would skip the path check without a word.
    unknown = [param for param in tool.path_params if param not in model.model_fields]
    if unknown:
        raise InvalidToolError(
            f"tool {name!r}: path_params {unknown} are not fields of the input model"
        )
    if tool.path_params and tool.path_root is None:
        raise InvalidToolError(f"tool {name!r}: path_params is set and path_root is not")
