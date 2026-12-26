"""Bad tool calls are answered with an error result and not executed (SC-006, SC-007, SC-008).

(FR-008, FR-009, FR-010, FR-020; "Handling one tool call" in plan.md.) The only real wait in
the whole suite is the 0.05 s handler timeout here (NFR-007).
"""

import threading

import pytest
from pydantic import BaseModel, ConfigDict

from agentloop.approval import PreApproved
from agentloop.config import RunLimits
from agentloop.errors import ToolError
from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
from agentloop.tools.registry import Tool

HOST_PATH = "/home/someone/private/advisories/GHSA-479r-gv45-rqj9.txt"
MODEL_MESSAGE = "there is no advisory GHSA-xxxx-xxxx-xxxx; call list_advisories"


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CountInput(_Input):
    n: int
    label: str = ""


class FailInput(_Input):
    how: str


class SizeInput(_Input):
    chars: int


class NoInput(_Input):
    pass


@pytest.fixture
def release():
    """Lets every blocked handler finish when the test ends, so no thread outlives the suite."""
    event = threading.Event()
    yield event
    event.set()


@pytest.fixture
def registry(registry, handled, release):
    """The echo registry plus tools that count, fail, block and return text of a given size."""

    def count(arguments, context):
        handled.append(("count", arguments.model_dump()))
        return str(arguments.n)

    def fail(arguments, context):
        handled.append(("fail", arguments.model_dump()))
        if arguments.how == "tool_error":
            raise ToolError(MODEL_MESSAGE)
        if arguments.how == "long_tool_error":
            raise ToolError("e" * 500)
        if arguments.how == "os_error":
            raise OSError(f"[Errno 13] Permission denied: '{HOST_PATH}'\nTraceback (fake)")
        if arguments.how == "returns_none":
            return None
        raise RuntimeError(f"unexpected failure while reading {HOST_PATH}")

    def block(arguments, context):
        handled.append(("block", {}))
        release.wait(timeout=5)
        return "finished late"

    def size(arguments, context):
        return "x" * arguments.chars

    tools = [
        Tool("count", "Return the number. Used by the bad-call tests.", CountInput, count),
        Tool("fail", "Fail in the way named. Used by the bad-call tests.", FailInput, fail),
        Tool("block", "Wait until released. Used by the timeout tests.", NoInput, block),
        Tool(
            "block_write",
            "Wait until released, as a tool that changes something.",
            NoInput,
            block,
            side_effect="side_effecting",
        ),
        Tool("size", "Return text of the given length.", SizeInput, size),
    ]
    for tool in tools:
        registry.register(tool)
    return registry


def call(name, arguments, number=1):
    return ToolCall(f"toolu_{number}", name, arguments)


def one_call_then_answer(tool_call):
    return ScriptedModel([tool_turn(tool_call), final_turn("done")])


def result_of(model):
    """The first tool_result block that was sent back with the second model call."""
    return model.calls[1].messages[2]["content"][0]


# --- an unknown tool (FR-009, SC-006) ---


def test_an_unknown_tool_gets_an_error_that_lists_the_registered_names(run, handled, registry):
    model = one_call_then_answer(call("delete_everything", {"path": "/"}))

    result = run(model)

    assert result_of(model) == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": (
            "Error (unknown_tool): there is no tool named 'delete_everything'; "
            "the tools are: echo, count, fail, block, block_write, size"
        ),
        "is_error": True,
    }
    assert handled == []
    assert result.stop_reason == "completed"
    assert result.tool_calls == 0


def test_an_unknown_name_is_echoed_only_after_it_is_cut_to_64_characters(run):
    model = one_call_then_answer(call("x" * 500, {}))

    run(model)

    content = result_of(model)["content"]
    assert "x" * 64 in content
    assert "x" * 65 not in content


def test_control_characters_in_an_unknown_name_are_escaped(run):
    model = one_call_then_answer(call("evil\n\x1b[2Jname", {}))

    run(model)

    content = result_of(model)["content"]
    assert "\n" not in content
    assert "\x1b" not in content


# --- invalid arguments (FR-008, SC-007) ---


def test_a_missing_required_argument_is_named_and_no_handler_runs(run, handled):
    model = one_call_then_answer(call("count", {}))

    result = run(model)

    assert result_of(model)["content"] == "Error (invalid_arguments): n: missing"
    assert result_of(model)["is_error"] is True
    assert handled == []
    assert result.stop_reason == "completed"
    assert result.tool_calls == 0


def test_a_wrongly_typed_argument_is_named_and_no_handler_runs(run, handled):
    # Lax validation would accept "12" for an int (research.md R-06); the loop validates strictly.
    model = one_call_then_answer(call("count", {"n": "12"}))

    run(model)

    assert result_of(model)["content"] == "Error (invalid_arguments): n: int_type"
    assert handled == []


@pytest.mark.parametrize("value", [True, 1.5, None, [1], {"n": 1}])
def test_other_wrong_types_for_an_int_are_refused(run, handled, value):
    model = one_call_then_answer(call("count", {"n": value}))

    run(model)

    assert result_of(model)["content"].startswith("Error (invalid_arguments): n: ")
    assert handled == []


def test_an_extra_argument_is_refused(run, handled):
    model = one_call_then_answer(call("count", {"n": 1, "surprise": "x"}))

    run(model)

    assert result_of(model)["content"] == "Error (invalid_arguments): surprise: extra_forbidden"
    assert handled == []


def test_every_invalid_field_is_listed(run):
    model = one_call_then_answer(call("count", {"label": 7, "surprise": "x"}))

    run(model)

    assert result_of(model)["content"] == (
        "Error (invalid_arguments): n: missing; label: string_type; surprise: extra_forbidden"
    )


@pytest.mark.parametrize("arguments", ["just text", None, ["n", 1], 12])
def test_arguments_that_are_not_an_object_are_refused_and_the_run_goes_on(run, handled, arguments):
    model = one_call_then_answer(call("count", arguments))

    result = run(model)

    assert result_of(model)["content"].startswith("Error (invalid_arguments): ")
    assert result_of(model)["is_error"] is True
    assert handled == []
    assert result.stop_reason == "completed"


def test_the_value_of_an_invalid_argument_is_not_echoed(run):
    model = one_call_then_answer(call("count", {"n": "VALUE-THAT-MUST-NOT-COME-BACK"}))

    run(model)

    assert "VALUE-THAT-MUST-NOT-COME-BACK" not in result_of(model)["content"]


def test_valid_arguments_reach_the_handler_as_a_validated_model(run, handled):
    model = one_call_then_answer(call("count", {"n": 12, "label": "twelve"}))

    result = run(model)

    assert result_of(model) == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "12",
        "is_error": False,
    }
    assert handled == [("count", {"n": 12, "label": "twelve"})]
    assert result.tool_calls == 1


# --- a handler that fails (FR-010, SC-008) ---


def test_a_tool_error_returns_its_own_message(run, handled):
    model = one_call_then_answer(call("fail", {"how": "tool_error"}))

    result = run(model)

    assert result_of(model)["content"] == f"Error (failed): {MODEL_MESSAGE}"
    assert result_of(model)["is_error"] is True
    assert result.stop_reason == "completed"
    assert result.tool_calls == 1
    assert len(handled) == 1


@pytest.mark.parametrize(
    ("how", "class_name"), [("os_error", "OSError"), ("runtime_error", "RuntimeError")]
)
def test_any_other_exception_is_reduced_to_its_class_name(run, how, class_name):
    model = one_call_then_answer(call("fail", {"how": how}))

    result = run(model)

    content = result_of(model)["content"]
    assert content == f"Error (failed): internal error in tool ({class_name})"
    assert "Traceback" not in content
    assert HOST_PATH not in content
    assert "/home" not in content
    assert result.stop_reason == "completed"


def test_a_handler_that_returns_no_text_is_a_failed_call(run):
    model = one_call_then_answer(call("fail", {"how": "returns_none"}))

    result = run(model)

    assert result_of(model)["content"].startswith("Error (failed): internal error in tool")
    assert result_of(model)["is_error"] is True
    assert result.stop_reason == "completed"


def test_a_failed_call_beside_a_good_one_does_not_stop_the_good_one(run, handled):
    model = ScriptedModel(
        [
            tool_turn(
                call("fail", {"how": "os_error"}, 1),
                call("count", {"n": 3}, 2),
                call("count", {}, 3),
            ),
            final_turn("done"),
        ]
    )

    run(model)

    blocks = model.calls[1].messages[2]["content"]
    assert [(block["tool_use_id"], block["is_error"]) for block in blocks] == [
        ("toolu_1", True),
        ("toolu_2", False),
        ("toolu_3", True),
    ]
    assert [name for name, _ in handled] == ["fail", "count"]


# --- a handler that does not finish (FR-010, research.md R-07) ---


def test_a_handler_past_its_timeout_is_timed_out_and_the_run_goes_on(run, handled):
    model = one_call_then_answer(call("block", {}))

    result = run(model, limits=RunLimits(tool_timeout_seconds=0.05))

    content = result_of(model)["content"]
    assert content.startswith("Error (timed_out): ")
    assert "0.05" in content
    assert "may still have taken effect" not in content
    assert result_of(model)["is_error"] is True
    assert result.stop_reason == "completed"
    assert handled == [("block", {})]
    assert result.tool_calls == 1


def test_a_timed_out_side_effecting_tool_says_the_action_may_have_taken_effect(run):
    model = one_call_then_answer(call("block_write", {}))

    run(
        model,
        limits=RunLimits(tool_timeout_seconds=0.05),
        approver=PreApproved({"block_write"}),
    )

    content = result_of(model)["content"]
    assert content.startswith("Error (timed_out): ")
    assert "the action may still have taken effect" in content


def test_a_handler_that_finishes_in_time_is_not_timed_out(run, release):
    release.set()
    model = one_call_then_answer(call("block", {}))

    run(model, limits=RunLimits(tool_timeout_seconds=5))

    assert result_of(model) == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "finished late",
        "is_error": False,
    }


# --- the size of a result (FR-020) ---


def test_a_result_over_the_limit_is_cut_and_followed_by_the_marker(run):
    model = one_call_then_answer(call("size", {"chars": 250}))

    run(model, limits=RunLimits(max_result_chars=100))

    content = result_of(model)["content"]
    marker = "[cut: the result was 250 characters, the limit is 100]"
    assert content[:100] == "x" * 100
    assert content[100:].strip() == marker
    # The marker is added after the cut and does not count toward the limit.
    assert len(content) > 100
    assert result_of(model)["is_error"] is False


def test_a_result_of_exactly_the_limit_is_not_cut(run):
    model = one_call_then_answer(call("size", {"chars": 100}))

    run(model, limits=RunLimits(max_result_chars=100))

    assert result_of(model)["content"] == "x" * 100


def test_a_result_one_character_over_the_limit_is_cut(run):
    model = one_call_then_answer(call("size", {"chars": 101}))

    run(model, limits=RunLimits(max_result_chars=100))

    content = result_of(model)["content"]
    assert content[:100] == "x" * 100
    assert content[100:].strip() == "[cut: the result was 101 characters, the limit is 100]"


def test_an_error_message_is_cut_to_the_same_limit(run):
    model = one_call_then_answer(call("fail", {"how": "long_tool_error"}))

    run(model, limits=RunLimits(max_result_chars=100))

    content = result_of(model)["content"]
    assert content.startswith("Error (failed): eeee")
    assert "[cut: the result was " in content
    assert len(content.split("[cut:")[0].rstrip()) == 100
    assert result_of(model)["is_error"] is True


def test_an_empty_result_is_sent_as_it_is(run):
    model = one_call_then_answer(call("size", {"chars": 0}))

    run(model)

    assert result_of(model)["content"] == ""
    assert result_of(model)["is_error"] is False
