"""The permission policy: deny by default, fixed before the run (FR-014, FR-017, FR-018).

A policy is an ordered tuple of rules. The first rule that matches a call decides it; when none
matches, the call is denied. Path confinement is evaluated before the rules and is not a rule a
policy can leave out (research.md R-09). No code path returns allow without a matching allow
rule. Rules and policies are frozen: nothing in a model reply or a tool result can reach them.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel

from agentloop.errors import PathOutsideRoot
from agentloop.tools.paths import confine
from agentloop.tools.registry import Tool, ToolContext, ToolRegistry

DEFAULT_DENY = "default_deny"
PATH_OUTSIDE_ROOT = "path_outside_root"


class Decision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"


@dataclass(frozen=True)
class Rule:
    """One rule. It matches when every field it sets equals the call's tool name or the
    tool's side-effect class; a rule that sets neither matches every call."""

    name: str
    decision: Decision
    tool: str | None = None
    side_effect: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.decision, Decision):
            raise TypeError(f"rule {self.name!r}: decision must be a Decision")

    def matches(self, tool: Tool) -> bool:
        if self.tool is not None and self.tool != tool.name:
            return False
        return self.side_effect is None or self.side_effect == tool.side_effect


@dataclass(frozen=True)
class PermissionOutcome:
    """The decision for one call and the name of the rule that gave it."""

    decision: Decision
    rule: str


@dataclass(frozen=True)
class Policy:
    rules: tuple[Rule, ...]

    def __post_init__(self) -> None:
        # A copy, as a tuple: the caller's list cannot change the policy afterwards.
        object.__setattr__(self, "rules", tuple(self.rules))

    def check(self, tool: Tool, arguments: BaseModel, context: ToolContext) -> PermissionOutcome:
        """Decide one validated call. Nothing is opened and no handler runs here."""
        if not _paths_inside_root(tool, arguments, context):
            return PermissionOutcome(Decision.DENY, PATH_OUTSIDE_ROOT)
        for rule in self.rules:
            if rule.matches(tool):
                return PermissionOutcome(rule.decision, rule.name)
        return PermissionOutcome(Decision.DENY, DEFAULT_DENY)


def _root(tool: Tool, context: ToolContext) -> Path | None:
    if tool.path_root == "advisories":
        return context.advisory_root
    if tool.path_root == "notes":
        return context.notes_root
    return None


def _paths_inside_root(tool: Tool, arguments: BaseModel, context: ToolContext) -> bool:
    """True when every argument the tool declares as a path stays inside the tool's root.

    The registry has already refused a `path_params` name that is not a field and a tool with
    path arguments and no root, so a declared path can only be skipped here by being absent.
    Anything that cannot be confined counts as outside.
    """
    if not tool.path_params:
        return True
    root = _root(tool, context)
    if root is None:
        return False
    for name in tool.path_params:
        value = getattr(arguments, name, None)
        if value is None:
            continue
        if not isinstance(value, str | Path):
            return False
        try:
            confine(root, value)
        except PathOutsideRoot:
            return False
    return True


def default_policy(registry: ToolRegistry) -> Policy:
    """Allow each read-only tool, ask for each side-effecting tool, deny everything else."""
    tools: Iterable[Tool] = (registry.get(name) for name in registry.names())
    return Policy(
        tuple(
            Rule(f"allow_{tool.name}", Decision.ALLOW, tool=tool.name)
            if tool.side_effect == "read_only"
            else Rule(f"ask_{tool.name}", Decision.ASK, tool=tool.name)
            for tool in tools
        )
    )
