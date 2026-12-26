"""Which failures are retried, and how often (SC-009; FR-011, FR-012; research.md R-05, R-07).

The delay between model attempts goes through an injected sleep, so nothing here waits except
one 0.05 s handler timeout.
"""

import threading

import pytest
from pydantic import BaseModel, ConfigDict

from agentloop.approval import PreApproved
from agentloop.config import RunLimits
from agentloop.errors import PermanentModelError, ToolError, TransientModelError, TransientToolError
from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
from agentloop.tools.registry import Tool


class FlakyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    failures: int
    kind: str = "transient"


@pytest.fixture
def sleeps():
    """Every delay the loop asked for, in order."""
    return []


@pytest.fixture
def release():
    event = threading.Event()
    yield event
    event.set()


@pytest.fixture
def registry(registry, handled, release):
    """The echo registry plus tools that fail a given number of times before they succeed."""
    attempts = {}

    def flaky(name):
        def handler(arguments, context):
            handled.append((name, arguments.model_dump()))
            attempts[name] = attempts.get(name, 0) + 1
            if attempts[name] <= arguments.failures:
                if arguments.kind == "tool_error":
                    raise ToolError("the advisory is malformed")
                raise TransientToolError(f"the store is busy (attempt {attempts[name]})")
            return f"ok after {attempts[name]} attempts"

        return handler

    def block(arguments, context):
        handled.append(("flaky_block", arguments.model_dump()))
        release.wait(timeout=5)
        return "finished late"

    description = "Fail the given number of times, then succeed. Used by the retry tests."
    registry.register(Tool("flaky", description, FlakyInput, flaky("flaky"), retryable=True))
    registry.register(Tool("flaky_plain", description, FlakyInput, flaky("flaky_plain")))
    registry.register(
        Tool(
            "flaky_write",
            description,
            FlakyInput,
            flaky("flaky_write"),
            side_effect="side_effecting",
        )
    )
    registry.register(Tool("flaky_block", description, FlakyInput, block, retryable=True))
    return registry


def call(name, failures, kind="transient"):
    return ToolCall("toolu_1", name, {"failures": failures, "kind": kind})


def one_call_then_answer(tool_call):
    return ScriptedModel([tool_turn(tool_call), final_turn("done")])


def result_of(model):
    return model.calls[1].messages[2]["content"][0]


def busy():
    return TransientModelError("OverloadedError (529)")


# --- the model call (FR-011) ---


def test_two_transient_model_errors_then_an_answer_complete_the_run(run, sleeps):
    model = ScriptedModel([busy(), busy(), final_turn("done")])

    result = run(model, sleep=sleeps.append)

    assert (result.stop_reason, result.answer) == ("completed", "done")
    assert model.call_count == 3
    assert sleeps == [0.5, 1.0]


def test_failed_attempts_do_not_count_as_steps(run, sleeps):
    model = ScriptedModel([busy(), busy(), final_turn("done", input_tokens=100, output_tokens=20)])

    result = run(model, sleep=sleeps.append)

    assert result.steps == 1
    assert (result.input_tokens, result.output_tokens) == (100, 20)


def test_a_retried_call_is_sent_the_same_request(run, sleeps):
    model = ScriptedModel([busy(), final_turn("done")])

    run(model, sleep=sleeps.append)

    assert model.calls[0] == model.calls[1]


def test_transient_errors_on_every_attempt_end_the_run_as_a_model_error(run, sleeps):
    model = ScriptedModel([busy(), busy(), busy()])

    result = run(model, limits=RunLimits(model_attempts=3), sleep=sleeps.append)

    assert result.stop_reason == "model_error"
    assert result.detail == "OverloadedError (529)"
    assert result.answer is None
    assert model.call_count == 3
    assert result.steps == 0
    # No delay after the last attempt: nothing follows it.
    assert sleeps == [0.5, 1.0]


def test_one_attempt_means_no_retry(run, sleeps):
    model = ScriptedModel([busy()])

    result = run(model, limits=RunLimits(model_attempts=1), sleep=sleeps.append)

    assert result.stop_reason == "model_error"
    assert model.call_count == 1
    assert sleeps == []


def test_a_permanent_model_error_ends_the_run_after_one_call_and_no_delay(run, sleeps):
    model = ScriptedModel([PermanentModelError("BadRequestError (400)"), final_turn("never")])

    result = run(model, sleep=sleeps.append)

    assert result.stop_reason == "model_error"
    assert result.detail == "BadRequestError (400)"
    assert model.call_count == 1
    assert sleeps == []


def test_the_delay_doubles_and_is_capped_at_eight_seconds(run, sleeps):
    model = ScriptedModel([busy()] * 6 + [final_turn("done")])

    result = run(model, limits=RunLimits(model_attempts=7), sleep=sleeps.append)

    assert result.stop_reason == "completed"
    assert sleeps == [0.5, 1.0, 2.0, 4.0, 8.0, 8.0]


def test_the_attempts_are_counted_per_model_call_not_per_run(run, sleeps):
    echo = ToolCall("toolu_1", "echo", {"text": "a"})
    model = ScriptedModel([busy(), busy(), tool_turn(echo), busy(), busy(), final_turn("done")])

    result = run(model, limits=RunLimits(model_attempts=3), sleep=sleeps.append)

    assert result.stop_reason == "completed"
    assert result.steps == 2
    assert sleeps == [0.5, 1.0, 0.5, 1.0]


def test_a_model_error_after_some_steps_keeps_what_the_run_did(run, sleeps, handled):
    echo = ToolCall("toolu_1", "echo", {"text": "a"})
    model = ScriptedModel(
        [tool_turn(echo, input_tokens=100, output_tokens=20), PermanentModelError("X (400)")]
    )

    result = run(model, sleep=sleeps.append)

    assert result.stop_reason == "model_error"
    assert (result.steps, result.tool_calls) == (1, 1)
    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert len(handled) == 1


def test_an_error_that_is_not_a_model_error_is_not_swallowed(run):
    model = ScriptedModel([KeyError("a bug in the model class")])

    with pytest.raises(KeyError):
        run(model)


# --- a tool call (FR-012) ---


def test_a_retryable_read_only_tool_is_retried_and_succeeds(run, handled, sleeps):
    model = one_call_then_answer(call("flaky", failures=1))

    result = run(model, sleep=sleeps.append)

    assert result_of(model) == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "ok after 2 attempts",
        "is_error": False,
    }
    assert len(handled) == 2
    # One call that reached its handler, however many attempts it took.
    assert result.tool_calls == 1
    assert result.stop_reason == "completed"


def test_a_tool_that_fails_on_every_attempt_is_failed_after_tool_attempts_calls(run, handled):
    model = one_call_then_answer(call("flaky", failures=99))

    result = run(model, limits=RunLimits(tool_attempts=2))

    assert result_of(model)["content"] == "Error (failed): the store is busy (attempt 2)"
    assert result_of(model)["is_error"] is True
    assert len(handled) == 2
    assert result.stop_reason == "completed"


@pytest.mark.parametrize("tool_attempts", [1, 4])
def test_the_number_of_tool_attempts_is_a_setting(run, handled, tool_attempts):
    model = one_call_then_answer(call("flaky", failures=99))

    run(model, limits=RunLimits(tool_attempts=tool_attempts))

    assert len(handled) == tool_attempts


def test_a_read_only_tool_that_is_not_flagged_retryable_is_called_once(run, handled):
    model = one_call_then_answer(call("flaky_plain", failures=1))

    run(model)

    assert len(handled) == 1
    assert result_of(model)["content"] == "Error (failed): the store is busy (attempt 1)"


def test_a_side_effecting_tool_is_called_exactly_once(run, handled):
    model = one_call_then_answer(call("flaky_write", failures=1))

    run(model, approver=PreApproved({"flaky_write"}))

    assert len(handled) == 1
    assert result_of(model)["is_error"] is True


def test_a_tool_error_that_is_not_transient_is_not_retried(run, handled):
    model = one_call_then_answer(call("flaky", failures=1, kind="tool_error"))

    run(model)

    assert len(handled) == 1
    assert result_of(model)["content"] == "Error (failed): the advisory is malformed"


def test_a_timed_out_retryable_tool_is_not_retried(run, handled):
    # The first attempt is still running, so a second one would run beside it (R-07).
    model = one_call_then_answer(call("flaky_block", failures=0))

    run(model, limits=RunLimits(tool_timeout_seconds=0.05, tool_attempts=3))

    assert len(handled) == 1
    assert result_of(model)["content"].startswith("Error (timed_out): ")


def test_tool_retries_do_not_use_the_model_delay(run, sleeps):
    model = one_call_then_answer(call("flaky", failures=1))

    run(model, sleep=sleeps.append)

    assert sleeps == []


def test_a_retried_tool_call_counts_as_one_error_or_one_success(run):
    # Two calls that each fail on every attempt are two errors in a row, not four.
    first = ToolCall("toolu_1", "flaky", {"failures": 99})
    second = ToolCall("toolu_2", "flaky", {"failures": 99})
    model = ScriptedModel([tool_turn(first, second), final_turn("done")])

    result = run(model, limits=RunLimits(tool_attempts=2, max_consecutive_errors=3))

    assert result.stop_reason == "completed"
