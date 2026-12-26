"""The model interface and its scripted fake, which every later offline test uses (FR-023)."""

import dataclasses

import pytest

from agentloop.errors import PermanentModelError, TransientModelError
from agentloop.model.base import AgentModel, ModelTurn, ToolCall, TurnUsage
from agentloop.model.fake import ModelCall, ScriptedModel, final_turn, tool_turn

SYSTEM = "You triage advisories."
TOOLS = [{"name": "echo", "description": "Echo.", "input_schema": {"type": "object"}}]


def user(text: str) -> dict:
    return {"role": "user", "content": text}


def test_scripted_model_satisfies_the_protocol():
    assert isinstance(ScriptedModel([]), AgentModel)


def test_an_object_without_respond_does_not_satisfy_the_protocol():
    assert not isinstance(object(), AgentModel)


def test_turns_are_returned_in_script_order():
    first = tool_turn(ToolCall("toolu_1", "echo", {"text": "a"}))
    second = final_turn("done")
    model = ScriptedModel([first, second])

    assert model.respond(SYSTEM, [user("go")], TOOLS) is first
    assert model.respond(SYSTEM, [user("go")], TOOLS) is second
    assert model.call_count == 2


@pytest.mark.parametrize("error", [TransientModelError("overloaded"), PermanentModelError("400")])
def test_a_scripted_error_is_raised_in_place_of_a_turn_and_the_call_is_recorded(error):
    model = ScriptedModel([error, final_turn("done")])

    with pytest.raises(type(error)) as raised:
        model.respond(SYSTEM, [user("go")], TOOLS)

    assert raised.value is error
    assert model.call_count == 1
    assert model.respond(SYSTEM, [user("go")], TOOLS).text == "done"
    assert model.call_count == 2


def test_an_exhausted_script_fails_the_test_and_is_not_a_model_error():
    model = ScriptedModel([final_turn("done")])
    model.respond(SYSTEM, [user("go")], TOOLS)

    with pytest.raises(AssertionError, match="exhausted at call 2") as raised:
        model.respond(SYSTEM, [user("go")], TOOLS)

    # The loop catches model errors; this one must reach the test.
    assert not isinstance(raised.value, TransientModelError | PermanentModelError)
    assert model.call_count == 2


def test_every_call_records_a_deep_copy_of_what_was_sent():
    model = ScriptedModel([final_turn("one"), final_turn("two")])
    messages = [user("go")]
    tools = [dict(TOOLS[0])]

    model.respond(SYSTEM, messages, tools)
    # The loop appends to the same list between calls; the record of call 1 must not follow it.
    messages.append({"role": "assistant", "content": [{"type": "text", "text": "one"}]})
    messages[0]["content"] = "changed"
    tools[0]["description"] = "changed"
    model.respond(SYSTEM, messages, tools)

    assert model.calls[0] == ModelCall(SYSTEM, [user("go")], TOOLS)
    assert model.calls[0].messages is not messages
    assert len(model.calls[1].messages) == 2
    assert model.calls[1].tools[0]["description"] == "changed"


def test_the_script_given_to_the_model_is_copied():
    script = [final_turn("done")]
    model = ScriptedModel(script)
    script.clear()

    assert model.respond(SYSTEM, [user("go")], TOOLS).text == "done"


def test_tool_turn_builds_a_tool_use_reply_in_call_order():
    turn = tool_turn(
        ToolCall("toolu_1", "echo", {"text": "a"}),
        ToolCall("toolu_2", "read_file", {"path": "x.txt"}),
        input_tokens=120,
        output_tokens=30,
    )

    assert turn.stop_reason == "tool_use"
    assert turn.tool_calls == (
        ToolCall("toolu_1", "echo", {"text": "a"}),
        ToolCall("toolu_2", "read_file", {"path": "x.txt"}),
    )
    assert turn.content == [
        {"type": "tool_use", "id": "toolu_1", "name": "echo", "input": {"text": "a"}},
        {"type": "tool_use", "id": "toolu_2", "name": "read_file", "input": {"path": "x.txt"}},
    ]
    assert turn.text == ""
    assert turn.usage == TurnUsage(input_tokens=120, output_tokens=30)


def test_tool_turn_can_carry_text_before_the_calls():
    turn = tool_turn(ToolCall("toolu_1", "echo", {}), text="Looking it up.")

    assert turn.text == "Looking it up."
    assert turn.content[0] == {"type": "text", "text": "Looking it up."}
    assert turn.content[1]["type"] == "tool_use"


def test_tool_turn_with_no_call_is_the_edge_case_the_loop_must_stop_on():
    turn = tool_turn()

    assert turn.stop_reason == "tool_use"
    assert turn.tool_calls == ()
    assert turn.content == []


def test_final_turn_builds_an_answer():
    turn = final_turn("The fix is 2.4.1.", input_tokens=200, output_tokens=12)

    assert turn.stop_reason == "end_turn"
    assert turn.text == "The fix is 2.4.1."
    assert turn.content == [{"type": "text", "text": "The fix is 2.4.1."}]
    assert turn.tool_calls == ()
    assert turn.usage == TurnUsage(input_tokens=200, output_tokens=12)


def test_final_turn_takes_another_stop_reason_and_may_hold_no_text():
    turn = final_turn("", stop_reason="refusal")

    assert turn.stop_reason == "refusal"
    assert turn.text == ""
    assert turn.content == []


def test_helper_turns_have_usage_above_zero_by_default():
    assert final_turn("x").usage.input_tokens > 0
    assert tool_turn(ToolCall("toolu_1", "echo", {})).usage.output_tokens > 0


@pytest.mark.parametrize(
    "value",
    [ToolCall("toolu_1", "echo", {}), TurnUsage(1, 2), final_turn("x")],
)
def test_the_value_types_are_frozen(value):
    field = dataclasses.fields(value)[0].name

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(value, field, "changed")


def test_a_model_turn_defaults_to_no_calls_no_text_and_zero_usage():
    turn = ModelTurn(stop_reason="max_tokens", content=[])

    assert turn.tool_calls == ()
    assert turn.text == ""
    assert turn.usage == TurnUsage(0, 0)
