"""Every limit that ends a run (SC-005, SC-010; FR-006, FR-007, FR-013; research.md R-12).

Time is an injected clock that only the test moves, so nothing here waits.
"""

import pytest
from pydantic import BaseModel, ConfigDict

from agentloop.config import RunLimits
from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
from agentloop.tools.registry import Tool


class Clock:
    """A clock that stands still until a test moves it."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class WaitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seconds: int


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def registry(registry, clock, handled):
    """The echo registry plus `wait`, a tool whose handler moves the clock forward."""

    def wait(arguments, context):
        handled.append(("wait", arguments.model_dump()))
        clock.now += arguments.seconds
        return f"waited {arguments.seconds} s"

    registry.register(
        Tool(
            name="wait",
            description="Let the given number of seconds pass. Used by the limit tests.",
            input_model=WaitInput,
            handler=wait,
        )
    )
    return registry


def echo(number):
    return ToolCall(f"toolu_{number}", "echo", {"text": str(number)})


def wait(number, seconds):
    return ToolCall(f"toolu_{number}", "wait", {"seconds": seconds})


def unknown(number):
    return ToolCall(f"toolu_{number}", "no_such_tool", {})


def always_a_tool(turns, **usage):
    """A model that asks for one echo call on every turn; a call past `turns` fails the test."""
    return ScriptedModel([tool_turn(echo(number), **usage) for number in range(1, turns + 1)])


# --- steps (FR-006, SC-005) ---


@pytest.mark.parametrize("max_steps", [1, 2, 4])
def test_the_step_limit_ends_the_run_after_exactly_that_many_model_calls(run, handled, max_steps):
    model = always_a_tool(max_steps)

    result = run(model, limits=RunLimits(max_steps=max_steps))

    assert result.stop_reason == "step_limit"
    assert result.answer is None
    assert result.detail is None
    assert model.call_count == max_steps
    assert result.steps == max_steps
    # The calls of the last reply did not run: their results could never be sent.
    assert len(handled) == max_steps - 1
    assert result.tool_calls == max_steps - 1


def test_an_answer_on_the_last_allowed_step_completes_the_run(run):
    model = ScriptedModel([tool_turn(echo(1)), tool_turn(echo(2)), final_turn("just in time")])

    result = run(model, limits=RunLimits(max_steps=3))

    assert (result.stop_reason, result.answer) == ("completed", "just in time")
    assert result.steps == 3


def test_a_refusal_on_the_last_allowed_step_is_still_a_refusal(run):
    model = ScriptedModel([final_turn("", stop_reason="refusal")])

    assert run(model, limits=RunLimits(max_steps=1)).stop_reason == "refused"


# --- tokens (FR-007: reached at equal or above) ---


@pytest.mark.parametrize("budget", [300, 250])
def test_the_token_budget_ends_the_run_when_it_is_reached_or_passed(run, handled, budget):
    # Each reply uses 150 tokens: 300 after two replies, which equals 300 and is above 250.
    model = always_a_tool(2, input_tokens=100, output_tokens=50)

    result = run(model, limits=RunLimits(token_budget=budget))

    assert result.stop_reason == "token_budget"
    assert model.call_count == 2
    assert (result.input_tokens, result.output_tokens) == (200, 100)
    assert len(handled) == 1


def test_one_token_below_the_budget_the_run_goes_on(run):
    model = ScriptedModel(
        [
            tool_turn(echo(1), input_tokens=100, output_tokens=50),
            tool_turn(echo(2), input_tokens=100, output_tokens=50),
            final_turn("done", input_tokens=1, output_tokens=1),
        ]
    )

    result = run(model, limits=RunLimits(token_budget=301))

    assert result.stop_reason == "completed"
    assert model.call_count == 3


def test_a_single_reply_above_the_budget_ends_the_run_before_its_tools_run(run, handled):
    model = always_a_tool(1, input_tokens=5000, output_tokens=10)

    result = run(model, limits=RunLimits(token_budget=1000))

    assert result.stop_reason == "token_budget"
    assert handled == []


def test_an_answer_that_reaches_the_budget_still_completes(run):
    model = ScriptedModel([final_turn("done", input_tokens=900, output_tokens=100)])

    result = run(model, limits=RunLimits(token_budget=1000))

    assert (result.stop_reason, result.answer) == ("completed", "done")


# --- time (FR-007) ---


def test_the_time_limit_stops_the_run_before_the_next_model_call(run, clock, handled):
    # The one tool call takes the run exactly to the limit, so the second model call is not made.
    model = ScriptedModel([tool_turn(wait(1, 120)), final_turn("never sent")])

    result = run(model, limits=RunLimits(time_limit_seconds=120), clock=clock)

    assert result.stop_reason == "time_limit"
    assert result.answer is None
    assert model.call_count == 1
    assert handled == [("wait", {"seconds": 120})]


def test_just_below_the_time_limit_the_run_goes_on(run, clock):
    model = ScriptedModel([tool_turn(wait(1, 119)), final_turn("done")])

    result = run(model, limits=RunLimits(time_limit_seconds=120), clock=clock)

    assert result.stop_reason == "completed"


def test_the_time_limit_between_two_calls_of_one_reply_leaves_the_rest_unrun(run, clock, handled):
    model = ScriptedModel([tool_turn(wait(1, 70), wait(2, 70), wait(3, 70), echo(4))])

    result = run(model, limits=RunLimits(time_limit_seconds=120), clock=clock)

    assert result.stop_reason == "time_limit"
    assert model.call_count == 1
    assert handled == [("wait", {"seconds": 70}), ("wait", {"seconds": 70})]
    assert result.tool_calls == 2


def test_a_reply_that_arrives_after_the_time_limit_does_not_get_its_tools_run(run, clock, handled):
    class SlowModel(ScriptedModel):
        def respond(self, system, messages, tools):
            clock.now += 70
            return super().respond(system, messages, tools)

    model = SlowModel([tool_turn(echo(1)), tool_turn(echo(2))])

    result = run(model, limits=RunLimits(time_limit_seconds=120), clock=clock)

    assert result.stop_reason == "time_limit"
    assert model.call_count == 2
    assert handled == [("echo", {"text": "1"})]


def test_time_is_measured_from_the_start_of_the_run_not_from_zero(run, clock):
    clock.now = 5_000_000.0

    result = run(ScriptedModel([final_turn("done")]), clock=clock)

    assert result.stop_reason == "completed"


# --- consecutive errors (FR-013, SC-010) ---


def test_three_error_results_in_a_row_end_the_run(run, handled):
    model = ScriptedModel([tool_turn(unknown(number)) for number in (1, 2, 3)])

    result = run(model)

    assert result.stop_reason == "repeated_failure"
    assert result.answer is None
    assert model.call_count == 3
    assert handled == []


def test_three_errors_inside_one_reply_end_the_run_and_leave_the_rest_unrun(run, handled):
    model = ScriptedModel([tool_turn(unknown(1), unknown(2), unknown(3), echo(4))])

    result = run(model)

    assert result.stop_reason == "repeated_failure"
    assert model.call_count == 1
    assert handled == []


def test_a_successful_call_resets_the_count(run, handled):
    model = ScriptedModel(
        [
            tool_turn(unknown(1), unknown(2)),
            tool_turn(echo(3)),
            tool_turn(unknown(4), unknown(5)),
            final_turn("done"),
        ]
    )

    result = run(model)

    assert result.stop_reason == "completed"
    assert handled == [("echo", {"text": "3"})]


def test_errors_are_counted_across_replies(run):
    model = ScriptedModel([tool_turn(unknown(1), unknown(2)), tool_turn(unknown(3), echo(4))])

    result = run(model)

    assert result.stop_reason == "repeated_failure"
    assert model.call_count == 2


def test_the_error_limit_is_a_setting(run):
    model = ScriptedModel([tool_turn(unknown(1), echo(2))])

    result = run(model, limits=RunLimits(max_consecutive_errors=1))

    assert result.stop_reason == "repeated_failure"
    assert result.tool_calls == 0


# --- several limits at one check: steps, then tokens, then time (research.md R-12) ---


def test_steps_come_before_tokens_and_time(run, clock):
    model = ScriptedModel([tool_turn(wait(1, 500), input_tokens=5000)])
    limits = RunLimits(max_steps=1, token_budget=1000, time_limit_seconds=120)

    assert run(model, limits=limits, clock=clock).stop_reason == "step_limit"


def test_tokens_come_before_time(run, clock):
    class SlowModel(ScriptedModel):
        def respond(self, system, messages, tools):
            clock.now += 500
            return super().respond(system, messages, tools)

    model = SlowModel([tool_turn(echo(1), input_tokens=5000)])
    limits = RunLimits(token_budget=1000, time_limit_seconds=120)

    assert run(model, limits=limits, clock=clock).stop_reason == "token_budget"
