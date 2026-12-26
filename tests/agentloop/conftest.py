"""Shared fixtures of the loop tests: a small registry, default limits, tmp_path roots and `run`.

Every test of the loop calls `run_agent` through the `run` fixture, so a change of its signature
touches this file only. `agentloop.loop` is imported inside the fixture: the test files that do
not use the loop must still be collected before the loop exists.
"""

import pytest
from pydantic import BaseModel, ConfigDict

from agentloop.approval import DenyAll
from agentloop.config import RunLimits
from agentloop.policy import default_policy
from agentloop.tools.registry import Tool, ToolContext, ToolRegistry
from agentloop.trace import Trace

SYSTEM = "You are a test agent. Use the tools."
TASK = "Do the task."


class EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


@pytest.fixture
def handled():
    """One entry per handler call, in order: (tool name, validated arguments as a dict)."""
    return []


@pytest.fixture
def registry(handled):
    """A registry with one read-only tool, `echo`, whose handler records each call."""

    def echo(arguments, context):
        handled.append(("echo", arguments.model_dump()))
        return f"echo: {arguments.text}"

    registry = ToolRegistry()
    registry.register(
        Tool(
            name="echo",
            description="Return the text with a prefix. Call it to repeat a value.",
            input_model=EchoInput,
            handler=echo,
        )
    )
    return registry


@pytest.fixture
def limits():
    return RunLimits()


@pytest.fixture
def context(tmp_path):
    return ToolContext(advisory_root=tmp_path / "advisories", notes_root=tmp_path / "notes")


@pytest.fixture
def run(registry, limits, context):
    """Call `run_agent` with the fixtures above; any argument can be overridden by keyword.

    With no `policy` the run gets the default policy of the registry, and with no `approver` it
    gets `DenyAll`: a read-only tool runs and a side-effecting tool is denied. With no `trace`
    it gets a new in-memory `Trace()`.
    """

    def call(model, task=TASK, **overrides):
        from agentloop.loop import run_agent

        arguments = {
            "system": SYSTEM,
            "model": model,
            "registry": registry,
            "limits": limits,
            "context": context,
            "policy": default_policy(registry),
            "approver": DenyAll(),
            "trace": Trace(),
        }
        return run_agent(task, **(arguments | overrides))

    return call
