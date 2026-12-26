"""The error types of the loop: one class per failure it tells apart (FR-010, FR-011)."""

import pytest

from agentloop import errors
from agentloop.errors import (
    AgentError,
    DuplicateToolError,
    InvalidToolError,
    NotConfigured,
    PathOutsideRoot,
    PermanentModelError,
    RegistryFrozenError,
    ToolError,
    TransientModelError,
    TransientToolError,
)

ALL = (
    NotConfigured,
    TransientModelError,
    PermanentModelError,
    ToolError,
    TransientToolError,
    DuplicateToolError,
    InvalidToolError,
    RegistryFrozenError,
    PathOutsideRoot,
)


def test_agent_error_is_an_exception_and_not_a_builtin_subtype():
    assert issubclass(AgentError, Exception)
    assert AgentError.__mro__[1] is Exception


@pytest.mark.parametrize("error_class", ALL)
def test_every_error_is_an_agent_error(error_class):
    assert issubclass(error_class, AgentError)


def test_the_module_exports_exactly_the_planned_classes():
    defined = {
        name
        for name, value in vars(errors).items()
        if isinstance(value, type) and issubclass(value, Exception)
    }

    assert defined == {"AgentError"} | {error_class.__name__ for error_class in ALL}


def test_a_transient_tool_error_is_a_tool_error():
    # Its message is also written for the model: it is sent when the attempts are used up.
    assert issubclass(TransientToolError, ToolError)


def test_model_errors_are_two_separate_branches():
    assert not issubclass(TransientModelError, PermanentModelError)
    assert not issubclass(PermanentModelError, TransientModelError)
    assert not issubclass(TransientModelError, ToolError)
    assert not issubclass(PermanentModelError, ToolError)


@pytest.mark.parametrize(
    "error_class",
    [DuplicateToolError, InvalidToolError, RegistryFrozenError, PathOutsideRoot, NotConfigured],
)
def test_registry_path_and_configuration_errors_are_not_tool_or_model_errors(error_class):
    # Neither `except ToolError` in a handler nor the loop's model retry may catch these.
    assert not issubclass(error_class, ToolError)
    assert not issubclass(error_class, TransientModelError | PermanentModelError)


@pytest.mark.parametrize("error_class", [ToolError, TransientToolError])
def test_a_tool_error_keeps_the_message_written_for_the_model(error_class):
    error = error_class("there is no advisory GHSA-xxxx-xxxx-xxxx; call list_advisories")

    assert error.message == "there is no advisory GHSA-xxxx-xxxx-xxxx; call list_advisories"
    assert str(error) == error.message


def test_a_tool_error_needs_a_message():
    with pytest.raises(TypeError):
        ToolError()
