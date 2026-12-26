"""The loop's contract for a run that ends with an answer (SC-003, SC-004).

(FR-004, FR-005, FR-009, FR-021.) Every run uses the scripted model; nothing here sleeps.
"""

import dataclasses

import pytest

from agentloop.model.base import ModelTurn, ToolCall, TurnUsage
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn

SYSTEM = "You are a test agent. Use the tools."


def echo_call(number, text):
    return ToolCall(f"toolu_{number}", "echo", {"text": text})


def two_tools_then_answer():
    return ScriptedModel(
        [
            tool_turn(echo_call(1, "a"), input_tokens=100, output_tokens=10),
            tool_turn(echo_call(2, "b"), input_tokens=150, output_tokens=20),
            final_turn("The answer is b.", input_tokens=200, output_tokens=30),
        ]
    )


# --- SC-003: two tool turns, then an answer ---


def test_two_tool_turns_then_an_answer_complete_the_run(run, handled):
    model = two_tools_then_answer()

    result = run(model)

    assert result.stop_reason == "completed"
    assert result.answer == "The answer is b."
    assert result.detail is None
    assert model.call_count == 3
    assert handled == [("echo", {"text": "a"}), ("echo", {"text": "b"})]


def test_the_result_carries_steps_tool_calls_and_token_totals(run):
    result = run(two_tools_then_answer())

    assert result.steps == 3
    assert result.tool_calls == 2
    assert result.input_tokens == 450
    assert result.output_tokens == 60


def test_the_result_cannot_be_changed(run):
    result = run(ScriptedModel([final_turn("done")]))

    with pytest.raises(dataclasses.FrozenInstanceError):
        result.stop_reason = "completed"


def test_an_answer_with_no_tool_call_is_one_step(run, handled):
    model = ScriptedModel([final_turn("Nothing to look up.")])

    result = run(model)

    assert (result.stop_reason, result.answer) == ("completed", "Nothing to look up.")
    assert (result.steps, result.tool_calls) == (1, 0)
    assert handled == []


# --- what each model call is sent (FR-004) ---


def test_the_first_call_holds_the_task_as_the_only_user_message(run):
    model = ScriptedModel([final_turn("done")])

    run(model, task="Which version fixes it?")

    assert model.calls[0].messages == [{"role": "user", "content": "Which version fixes it?"}]


def test_every_call_is_sent_the_same_system_prompt_and_the_registry_definitions(run, registry):
    model = two_tools_then_answer()

    run(model)

    for call in model.calls:
        assert call.system == SYSTEM
        assert call.tools == registry.definitions()


def test_the_assistant_content_is_passed_back_equal_to_what_the_model_returned(run):
    first = tool_turn(echo_call(1, "a"), text="Looking it up.")
    model = ScriptedModel([first, final_turn("done")])

    run(model)

    # The fake recorded a deep copy of the messages, so this compares by value.
    assert model.calls[1].messages[1] == {"role": "assistant", "content": first.content}


def test_the_assistant_content_is_appended_as_the_same_object(run):
    # Not a copy and not a filtered list: thinking blocks must go back exactly as received.
    content = [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "tool_use", "id": "toolu_1", "name": "echo", "input": {"text": "a"}},
    ]
    seen = []

    class Watching:
        def __init__(self):
            self.turns = [
                ModelTurn("tool_use", content, (echo_call(1, "a"),), "", TurnUsage(1, 1)),
                final_turn("done"),
            ]

        def respond(self, system, messages, tools):
            seen.append(list(messages))
            return self.turns.pop(0)

    run(Watching())

    assert seen[1][1]["content"] is content


def test_earlier_messages_are_identical_between_consecutive_calls(run):
    model = two_tools_then_answer()

    run(model)

    first, second, third = (call.messages for call in model.calls)
    assert len(first) == 1
    assert len(second) == 3
    assert len(third) == 5
    assert second[:1] == first
    assert third[:3] == second
    assert [message["role"] for message in third] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
    ]


# --- SC-004: several calls in one reply ---


def test_two_calls_in_one_reply_get_one_user_message_with_two_results_in_order(run, handled):
    model = ScriptedModel([tool_turn(echo_call(1, "a"), echo_call(2, "b")), final_turn("done")])

    result = run(model)

    messages = model.calls[1].messages
    assert len(messages) == 3
    assert messages[2] == {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": "toolu_1",
                "content": "echo: a",
                "is_error": False,
            },
            {
                "type": "tool_result",
                "tool_use_id": "toolu_2",
                "content": "echo: b",
                "is_error": False,
            },
        ],
    }
    assert handled == [("echo", {"text": "a"}), ("echo", {"text": "b"})]
    assert (result.steps, result.tool_calls) == (2, 2)


def test_five_calls_in_one_reply_get_five_results_with_matching_ids(run):
    calls = [echo_call(number, str(number)) for number in range(1, 6)]
    model = ScriptedModel([tool_turn(*calls), final_turn("done")])

    run(model)

    results = model.calls[1].messages[2]["content"]
    assert [block["tool_use_id"] for block in results] == [call.id for call in calls]
    assert all(set(block) == {"type", "tool_use_id", "content", "is_error"} for block in results)


# --- stop reasons that end the run without running a tool (research.md R-03) ---


def turn_with_calls(stop_reason):
    """A reply that carries a tool call under a stop reason at which tools must not run."""
    call = echo_call(1, "must not run")
    content = [{"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}]
    return ModelTurn(stop_reason, content, (call,), "partial text", TurnUsage(100, 20))


def test_a_refusal_ends_the_run_as_refused_and_runs_no_tool(run, handled):
    model = ScriptedModel([turn_with_calls("refusal")])

    result = run(model)

    assert result.stop_reason == "refused"
    assert result.answer is None
    assert handled == []
    assert (result.steps, result.tool_calls) == (1, 0)
    assert model.call_count == 1


@pytest.mark.parametrize(
    "api_stop_reason",
    [
        "max_tokens",
        "model_context_window_exceeded",
        "schema_enforcement_failed",
        "pause_turn",
        "stop_sequence",
        "a_value_added_later",
    ],
)
def test_any_other_stop_reason_is_a_model_error_with_that_detail_and_runs_no_tool(
    run, handled, api_stop_reason
):
    model = ScriptedModel([turn_with_calls(api_stop_reason)])

    result = run(model)

    assert result.stop_reason == "model_error"
    assert result.detail == api_stop_reason
    assert result.answer is None
    assert handled == []
    assert model.call_count == 1


def test_end_turn_runs_no_tool_even_when_the_reply_holds_a_tool_use_block(run, handled):
    model = ScriptedModel([turn_with_calls("end_turn")])

    result = run(model)

    assert (result.stop_reason, result.answer) == ("completed", "partial text")
    assert handled == []


def test_tool_use_with_no_tool_call_is_a_model_error(run):
    model = ScriptedModel([tool_turn()])

    result = run(model)

    assert result.stop_reason == "model_error"
    assert result.detail == "tool_use_without_calls"
    assert model.call_count == 1


def test_end_turn_with_no_text_completes_with_an_empty_answer(run):
    result = run(ScriptedModel([final_turn("")]))

    assert result.stop_reason == "completed"
    assert result.answer == ""
    assert result.answer is not None


def test_the_tokens_of_the_last_reply_are_counted_whatever_ends_the_run(run):
    result = run(ScriptedModel([turn_with_calls("refusal")]))

    assert (result.input_tokens, result.output_tokens) == (100, 20)


# --- a tool that is not registered (FR-009; the content of the result is fixed by T020) ---


def test_a_call_to_an_unregistered_tool_runs_no_handler_and_the_run_goes_on(run, handled):
    model = ScriptedModel(
        [tool_turn(ToolCall("toolu_1", "delete_everything", {"path": "/"})), final_turn("done")]
    )

    result = run(model)

    assert result.stop_reason == "completed"
    assert handled == []
    assert result.tool_calls == 0
    block = model.calls[1].messages[2]["content"][0]
    assert block["tool_use_id"] == "toolu_1"
    assert block["is_error"] is True


def test_an_unknown_call_beside_a_known_one_still_gets_its_own_result(run, handled):
    model = ScriptedModel(
        [
            tool_turn(ToolCall("toolu_1", "no_such_tool", {}), echo_call(2, "b")),
            final_turn("done"),
        ]
    )

    result = run(model)

    results = model.calls[1].messages[2]["content"]
    assert [(block["tool_use_id"], block["is_error"]) for block in results] == [
        ("toolu_1", True),
        ("toolu_2", False),
    ]
    assert handled == [("echo", {"text": "b"})]
    assert result.tool_calls == 1


# --- the registry is fixed for the run (FR-018) ---


def test_the_registry_is_frozen_when_the_run_starts(run, registry):
    assert registry.frozen is False

    run(ScriptedModel([final_turn("done")]))

    assert registry.frozen is True
