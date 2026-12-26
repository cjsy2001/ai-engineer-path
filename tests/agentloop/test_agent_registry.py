"""The tool registry: what a valid tool is and what the model is told (SC-002).

(FR-001, FR-002, FR-003, FR-018; the eight invalid cases are those of research.md R-06.)
"""

import dataclasses
import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, RootModel

from agentloop.errors import DuplicateToolError, InvalidToolError, RegistryFrozenError
from agentloop.tools.registry import Tool, ToolContext, ToolRegistry


class EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


class ReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    max_lines: int = 50


class LaxInput(BaseModel):
    text: str


class IgnoringInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str


class ListInput(RootModel[list[str]]):
    pass


def echo(arguments, context):
    return arguments.text


def make_tool(**changes) -> Tool:
    fields = {
        "name": "echo",
        "description": "Return the text unchanged. Call it to repeat a value.",
        "input_model": EchoInput,
        "handler": echo,
    }
    return Tool(**(fields | changes))


def read_tool(**changes) -> Tool:
    fields = {
        "name": "read_file",
        "description": "Read one file under the advisory root.",
        "input_model": ReadInput,
        "path_params": ("path",),
        "path_root": "advisories",
    }
    return make_tool(**(fields | changes))


# --- a valid tool ---


def test_a_registered_tool_is_returned_by_get():
    registry = ToolRegistry()
    tool = make_tool()

    registry.register(tool)

    assert registry.get("echo") is tool


def test_get_returns_none_for_a_name_that_is_not_registered():
    registry = ToolRegistry()
    registry.register(make_tool())

    assert registry.get("delete_everything") is None
    assert registry.get("") is None


def test_names_are_listed_in_registration_order():
    registry = ToolRegistry()
    for name in ("zeta", "alpha", "mid"):
        registry.register(make_tool(name=name))

    assert registry.names() == ("zeta", "alpha", "mid")


def test_a_tool_defaults_to_read_only_not_retryable_and_no_path_arguments():
    tool = make_tool()

    assert tool.side_effect == "read_only"
    assert tool.retryable is False
    assert tool.path_params == ()
    assert tool.path_root is None


@pytest.mark.parametrize(
    "changes",
    [
        {"retryable": True},
        {"side_effect": "side_effecting"},
        {"name": "a"},
        {"name": "a" * 64},
        {"name": "read_file_v2"},
    ],
)
def test_these_tools_are_valid(changes):
    registry = ToolRegistry()

    registry.register(make_tool(**changes))

    assert len(registry.names()) == 1


def test_a_tool_with_a_declared_path_argument_is_valid():
    registry = ToolRegistry()

    registry.register(read_tool())

    assert registry.get("read_file").path_params == ("path",)


def test_a_tool_cannot_be_changed_after_it_is_built():
    tool = make_tool()

    with pytest.raises(dataclasses.FrozenInstanceError):
        tool.side_effect = "read_only"


def test_the_tool_context_holds_the_two_roots_and_is_frozen():
    context = ToolContext()

    assert context.advisory_root == Path("data/advisories")
    assert context.notes_root == Path(".agent/triage")
    with pytest.raises(dataclasses.FrozenInstanceError):
        context.notes_root = Path("/")


# --- what the model is told (FR-003) ---


def test_definitions_hold_exactly_name_description_and_input_schema():
    registry = ToolRegistry()
    registry.register(make_tool())

    assert registry.definitions() == [
        {
            "name": "echo",
            "description": "Return the text unchanged. Call it to repeat a value.",
            "input_schema": EchoInput.model_json_schema(),
        }
    ]


def test_the_input_schema_is_an_object_that_forbids_extra_fields_and_lists_required_ones():
    registry = ToolRegistry()
    registry.register(read_tool())

    schema = registry.definitions()[0]["input_schema"]

    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["path"]
    assert set(schema["properties"]) == {"path", "max_lines"}


def test_definitions_equal_the_registered_set_in_registration_order():
    registry = ToolRegistry()
    registry.register(read_tool())
    registry.register(make_tool())
    registry.register(make_tool(name="write_note", side_effect="side_effecting"))

    definitions = registry.definitions()

    assert [definition["name"] for definition in definitions] == list(registry.names())
    assert [definition["name"] for definition in definitions] == ["read_file", "echo", "write_note"]


def test_definitions_do_not_tell_the_model_how_a_tool_is_handled():
    registry = ToolRegistry()
    registry.register(read_tool(side_effect="read_only", retryable=True))

    assert set(registry.definitions()[0]) == {"name", "description", "input_schema"}


def test_definitions_are_the_same_bytes_on_every_call():
    # The tool list is part of the request prefix and must not change during a run (R-04).
    registry = ToolRegistry()
    registry.register(read_tool())
    registry.register(make_tool())

    first = json.dumps(registry.definitions())
    second = json.dumps(registry.definitions())

    assert first == second


def test_changing_a_returned_definition_does_not_change_the_registry():
    registry = ToolRegistry()
    registry.register(make_tool())
    definitions = registry.definitions()

    definitions[0]["description"] = "changed"
    definitions[0]["input_schema"]["properties"].clear()
    definitions.clear()

    assert registry.definitions()[0]["description"].startswith("Return the text")
    assert "text" in registry.definitions()[0]["input_schema"]["properties"]


def test_an_empty_registry_has_no_names_and_no_definitions():
    registry = ToolRegistry()

    assert registry.names() == ()
    assert registry.definitions() == []


# --- refused registrations (FR-002) ---


def test_a_duplicate_name_is_refused_and_the_first_tool_stays():
    registry = ToolRegistry()
    first = make_tool()
    registry.register(first)

    with pytest.raises(DuplicateToolError, match="echo"):
        registry.register(make_tool(description="Another tool with the same name."))

    assert registry.get("echo") is first
    assert registry.names() == ("echo",)


INVALID = [
    pytest.param({"input_model": dict}, "BaseModel", id="1-not-a-basemodel-class"),
    pytest.param({"input_model": EchoInput(text="x")}, "BaseModel", id="1-an-instance"),
    pytest.param({"input_model": LaxInput}, "extra", id="2-extra-fields-not-configured"),
    pytest.param({"input_model": IgnoringInput}, "extra", id="2-extra-fields-ignored"),
    pytest.param({"input_model": ListInput}, "object", id="3-schema-is-not-an-object"),
    pytest.param({"description": ""}, "description", id="4-empty-description"),
    pytest.param({"description": "  \n"}, "description", id="4-blank-description"),
    pytest.param({"name": ""}, "name", id="5-empty-name"),
    pytest.param({"name": "Echo"}, "name", id="5-upper-case"),
    pytest.param({"name": "1echo"}, "name", id="5-starts-with-a-digit"),
    pytest.param({"name": "echo-text"}, "name", id="5-hyphen"),
    pytest.param({"name": "echo text"}, "name", id="5-space"),
    pytest.param({"name": "echo\n"}, "name", id="5-trailing-newline"),
    pytest.param({"name": "a" * 65}, "name", id="5-65-characters"),
    pytest.param(
        {"side_effect": "side_effecting", "retryable": True},
        "retryable",
        id="6-side-effecting-and-retryable",
    ),
    pytest.param(
        {"path_params": ("pth",), "path_root": "advisories"},
        "path_params",
        id="7-path-param-is-not-a-field",
    ),
    pytest.param({"path_params": ("text",)}, "path_root", id="8-path-params-without-a-root"),
]


@pytest.mark.parametrize(("changes", "names_the_problem"), INVALID)
def test_an_invalid_tool_is_refused(changes, names_the_problem):
    registry = ToolRegistry()

    with pytest.raises(InvalidToolError, match=names_the_problem):
        registry.register(make_tool(**changes))

    assert registry.names() == ()
    assert registry.definitions() == []


def test_one_misspelt_path_argument_among_valid_ones_is_refused():
    # Otherwise the policy's path check would silently skip the argument it cannot find (R-06).
    registry = ToolRegistry()

    with pytest.raises(InvalidToolError, match="pth"):
        registry.register(read_tool(path_params=("path", "pth")))


# --- frozen for a run (FR-018) ---


def test_register_after_freeze_is_refused():
    registry = ToolRegistry()
    registry.register(make_tool())

    registry.freeze()

    with pytest.raises(RegistryFrozenError):
        registry.register(make_tool(name="late_tool"))
    assert registry.names() == ("echo",)


def test_a_frozen_registry_refuses_even_an_invalid_or_duplicate_tool_as_frozen():
    registry = ToolRegistry()
    registry.register(make_tool())
    registry.freeze()

    with pytest.raises(RegistryFrozenError):
        registry.register(make_tool())
    with pytest.raises(RegistryFrozenError):
        registry.register(make_tool(name="Bad Name"))


def test_a_frozen_registry_still_answers_and_freeze_can_be_called_again():
    registry = ToolRegistry()
    tool = make_tool()
    registry.register(tool)
    before = registry.definitions()

    assert registry.frozen is False
    registry.freeze()
    registry.freeze()

    assert registry.frozen is True
    assert registry.get("echo") is tool
    assert registry.names() == ("echo",)
    assert registry.definitions() == before
