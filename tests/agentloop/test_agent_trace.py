"""The trace of a run: one record per model call, per tool call and per run (SC-014, SC-011).

(FR-022; data-model.md, Trace; research.md R-13.) A tool-call record holds the arguments and the
permission decision, never the result text; no record holds the credential.
"""

import inspect
import json
import uuid

import pytest
from pydantic import BaseModel, ConfigDict

from agentloop.approval import DenyAll, PreApproved
from agentloop.config import AgentSettings, RunLimits
from agentloop.errors import PermanentModelError, TransientModelError, TransientToolError
from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
from agentloop.policy import Decision, Policy, Rule
from agentloop.tools.registry import Tool
from agentloop.trace import Trace

MARKER_KEY = "marker-key-not-a-real-credential"
RESULT_TEXT = "RESULT-TEXT-THAT-MUST-NOT-BE-RECORDED"
BIG_CHARS = 500

MODEL_CALL_FIELDS = {
    "run_id",
    "seq",
    "type",
    "step",
    "attempts",
    "stop_reason",
    "error",
    "input_tokens",
    "output_tokens",
    "latency_ms",
}
TOOL_CALL_FIELDS = {
    "run_id",
    "seq",
    "type",
    "step",
    "tool_use_id",
    "tool",
    "arguments",
    "decision",
    "rule",
    "outcome",
    "attempts",
    "latency_ms",
    "result_chars",
    "cut",
}
RUN_FIELDS = {
    "run_id",
    "seq",
    "type",
    "stop_reason",
    "detail",
    "steps",
    "tool_calls",
    "input_tokens",
    "output_tokens",
    "elapsed_ms",
    "model",
}


class TextInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = "x"


@pytest.fixture
def now():
    """The time of the injected clock, in seconds; the tool `slow` moves it."""
    return [0.0]


@pytest.fixture
def registry(registry, handled, now):
    """The echo registry plus `look`, `big`, `flaky`, `slow` (read-only) and `change`
    (side-effecting)."""
    attempts = []

    def look(arguments, context):
        handled.append(("look", arguments.model_dump()))
        return f"{RESULT_TEXT}: {arguments.text}"

    def big(arguments, context):
        return RESULT_TEXT + "b" * (BIG_CHARS - len(RESULT_TEXT))

    def flaky(arguments, context):
        attempts.append(1)
        if len(attempts) == 1:
            raise TransientToolError("the store is busy")
        return "ok"

    def slow(arguments, context):
        now[0] += 500.0
        return "late"

    def change(arguments, context):
        handled.append(("change", arguments.model_dump()))
        return "changed"

    for name, handler, extra in (
        ("look", look, {}),
        ("big", big, {}),
        ("flaky", flaky, {"retryable": True}),
        ("slow", slow, {}),
        ("change", change, {"side_effect": "side_effecting"}),
    ):
        registry.register(
            Tool(
                name=name,
                description=f"The test tool {name}. Call it when the task says so.",
                input_model=TextInput,
                handler=handler,
                **extra,
            )
        )
    return registry


@pytest.fixture
def trace():
    return Trace()


def call(name, number=1, **arguments):
    return ToolCall(f"toolu_{number}", name, arguments)


def of_type(trace, kind):
    return [record for record in trace.records if record["type"] == kind]


def one_tool_record(run, trace, tool_call, **overrides):
    """Run one reply holding one call, then an answer; return that call's record."""
    run(ScriptedModel([tool_turn(tool_call), final_turn("done")]), trace=trace, **overrides)
    (record,) = of_type(trace, "tool_call")
    return record


@pytest.fixture
def full_run(run, trace):
    """Two model calls; three tool calls of different outcomes; one call that is not run.

    The second reply reaches the step limit, so its call is recorded as `not_run`.
    """
    model = ScriptedModel(
        [
            tool_turn(
                call("look", 1, text="first"),
                call("change", 2, text="second"),
                call("nope", 3, text="third"),
            ),
            tool_turn(call("look", 4, text="fourth")),
        ]
    )
    result = run(model, trace=trace, limits=RunLimits(max_steps=2))
    return result, trace


# --- the trace object (research.md R-13) ---


def test_a_trace_mints_a_uuid4_hex_run_id():
    trace = Trace()

    assert len(trace.run_id) == 32
    assert uuid.UUID(hex=trace.run_id).version == 4
    assert uuid.UUID(hex=trace.run_id).hex == trace.run_id
    assert trace.path is None
    assert trace.records == []


def test_two_traces_have_different_run_ids():
    assert Trace().run_id != Trace().run_id


def test_in_dir_creates_the_directory_and_names_the_file_after_the_run(tmp_path):
    directory = tmp_path / "missing" / "traces"

    trace = Trace.in_dir(directory)

    assert directory.is_dir()
    assert trace.path == directory / f"{trace.run_id}.jsonl"
    assert trace.path.is_file()
    assert trace.path.read_text(encoding="utf-8") == ""


def test_in_dir_raises_an_os_error_when_the_directory_cannot_be_created(tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("not a directory", encoding="utf-8")

    with pytest.raises(OSError):
        Trace.in_dir(blocker / "traces")


def test_the_loop_cannot_be_called_without_a_trace(registry, limits, context):
    from agentloop.loop import run_agent
    from agentloop.policy import default_policy

    assert inspect.signature(run_agent).parameters["trace"].default is inspect.Parameter.empty
    with pytest.raises(TypeError):
        run_agent(
            "task",
            system="s",
            model=ScriptedModel([final_turn("done")]),
            registry=registry,
            limits=limits,
            context=context,
            policy=default_policy(registry),
            approver=DenyAll(),
        )


def test_the_run_result_carries_the_run_id_of_the_trace(run, trace):
    result = run(ScriptedModel([final_turn("done")]), trace=trace)

    assert result.run_id == trace.run_id


# --- the records of one run (SC-014) ---


def test_a_run_writes_one_record_per_model_call_and_per_tool_call_and_one_run_record(full_run):
    _, trace = full_run

    assert [record["type"] for record in trace.records] == [
        "model_call",
        "tool_call",
        "tool_call",
        "tool_call",
        "model_call",
        "tool_call",
        "run",
    ]


def test_every_record_has_the_run_id_and_a_sequence_number_from_one(full_run):
    _, trace = full_run

    assert {record["run_id"] for record in trace.records} == {trace.run_id}
    assert [record["seq"] for record in trace.records] == list(range(1, 8))


def test_each_record_type_has_exactly_the_fields_of_the_data_model(full_run):
    _, trace = full_run

    for record in trace.records:
        expected = {
            "model_call": MODEL_CALL_FIELDS,
            "tool_call": TOOL_CALL_FIELDS,
            "run": RUN_FIELDS,
        }
        assert set(record) == expected[record["type"]]


def test_a_model_call_record_holds_the_step_the_stop_reason_and_the_tokens(full_run):
    _, trace = full_run
    first, second = of_type(trace, "model_call")

    assert (first["step"], second["step"]) == (1, 2)
    for record in (first, second):
        assert record["attempts"] == 1
        assert record["stop_reason"] == "tool_use"
        assert record["error"] is None
        assert (record["input_tokens"], record["output_tokens"]) == (100, 20)
        assert isinstance(record["latency_ms"], int) and record["latency_ms"] >= 0


def test_a_tool_call_record_holds_the_call_and_what_became_of_it(full_run):
    _, trace = full_run
    look, change, nope, not_run = of_type(trace, "tool_call")

    assert [record["step"] for record in (look, change, nope, not_run)] == [1, 1, 1, 2]
    assert [record["tool_use_id"] for record in (look, change, nope, not_run)] == [
        "toolu_1",
        "toolu_2",
        "toolu_3",
        "toolu_4",
    ]
    assert [record["tool"] for record in (look, change, nope, not_run)] == [
        "look",
        "change",
        "nope",
        "look",
    ]
    assert [record["outcome"] for record in (look, change, nope, not_run)] == [
        "ok",
        "denied",
        "unknown_tool",
        "not_run",
    ]
    assert [record["attempts"] for record in (look, change, nope, not_run)] == [1, 0, 0, 0]
    assert json.loads(look["arguments"]) == {"text": "first"}
    assert look["result_chars"] == len(f"{RESULT_TEXT}: first")
    assert look["cut"] is False
    assert isinstance(look["latency_ms"], int) and look["latency_ms"] >= 0


def test_a_call_that_is_not_run_is_recorded_with_no_decision_and_no_result(full_run, handled):
    _, trace = full_run
    not_run = of_type(trace, "tool_call")[-1]

    assert (not_run["decision"], not_run["rule"]) == (None, None)
    assert (not_run["attempts"], not_run["result_chars"], not_run["cut"]) == (0, 0, False)
    assert json.loads(not_run["arguments"]) == {"text": "fourth"}
    assert handled == [("look", {"text": "first"})]


def test_the_run_record_is_the_last_record_and_holds_the_totals(full_run):
    result, trace = full_run
    (run_record,) = of_type(trace, "run")

    assert trace.records[-1] is run_record
    assert run_record["stop_reason"] == result.stop_reason == "step_limit"
    assert run_record["detail"] is None
    assert run_record["steps"] == result.steps == 2
    assert run_record["tool_calls"] == result.tool_calls == 1
    assert (run_record["input_tokens"], run_record["output_tokens"]) == (200, 40)
    assert run_record["model"] == "scripted"
    assert isinstance(run_record["elapsed_ms"], int) and run_record["elapsed_ms"] >= 0


def test_the_elapsed_time_comes_from_the_injected_clock(run, trace):
    ticks = iter(range(1000))

    run(ScriptedModel([final_turn("done")]), trace=trace, clock=lambda: next(ticks) * 0.25)

    (run_record,) = of_type(trace, "run")
    assert run_record["elapsed_ms"] >= 250
    assert run_record["elapsed_ms"] % 250 == 0


@pytest.mark.parametrize(
    ("script", "stop_reason", "detail"),
    [
        ([final_turn("done")], "completed", None),
        ([final_turn("", stop_reason="refusal")], "refused", None),
        ([final_turn("half", stop_reason="max_tokens")], "model_error", "max_tokens"),
        ([tool_turn()], "model_error", "tool_use_without_calls"),
        ([PermanentModelError("BadRequestError (400)")], "model_error", "BadRequestError (400)"),
    ],
)
def test_every_way_out_of_the_run_writes_exactly_one_run_record_last(
    run, trace, script, stop_reason, detail
):
    result = run(ScriptedModel(script), trace=trace)

    assert result.stop_reason == stop_reason
    assert [record["type"] for record in trace.records].count("run") == 1
    assert trace.records[-1]["type"] == "run"
    assert (trace.records[-1]["stop_reason"], trace.records[-1]["detail"]) == (stop_reason, detail)


# --- the model call record: attempts and errors ---


def test_a_model_call_that_needed_a_second_attempt_records_two_attempts(run, trace):
    model = ScriptedModel([TransientModelError("OverloadedError (529)"), final_turn("done")])

    run(model, trace=trace, sleep=lambda seconds: None)

    (record,) = of_type(trace, "model_call")
    assert (record["step"], record["attempts"], record["stop_reason"]) == (1, 2, "end_turn")


def test_a_model_call_that_failed_is_recorded_with_its_error_and_no_stop_reason(run, trace):
    model = ScriptedModel([TransientModelError("OverloadedError (529)")] * 3)

    result = run(model, trace=trace, sleep=lambda seconds: None)

    (record,) = of_type(trace, "model_call")
    assert record["error"] == "OverloadedError (529)"
    assert record["stop_reason"] is None
    assert (record["step"], record["attempts"]) == (1, 3)
    assert (record["input_tokens"], record["output_tokens"]) == (0, 0)
    # A failed call is not a step.
    assert result.steps == 0
    assert of_type(trace, "run")[0]["steps"] == 0


# --- the permission decision in the record (SC-011) ---


def test_an_allowed_call_records_allow_and_the_rule(run, trace):
    record = one_tool_record(run, trace, call("look"))

    assert (record["decision"], record["rule"], record["outcome"]) == ("allow", "allow_look", "ok")


def test_a_denied_call_records_deny_and_the_rule(run, trace):
    policy = Policy((Rule("deny_look", Decision.DENY, tool="look"),))

    record = one_tool_record(run, trace, call("look"), policy=policy)

    assert (record["decision"], record["rule"], record["outcome"]) == (
        "deny",
        "deny_look",
        "denied",
    )
    assert record["attempts"] == 0


def test_a_call_with_no_matching_rule_records_the_default_deny(run, trace):
    record = one_tool_record(run, trace, call("look"), policy=Policy(()))

    assert (record["decision"], record["rule"], record["outcome"]) == (
        "deny",
        "default_deny",
        "denied",
    )


def test_an_ask_that_is_approved_records_ask_and_the_rule_that_asked(run, trace, handled):
    record = one_tool_record(run, trace, call("change"), approver=PreApproved({"change"}))

    assert (record["decision"], record["rule"], record["outcome"]) == ("ask", "ask_change", "ok")
    assert record["attempts"] == 1
    assert len(handled) == 1


def test_an_ask_that_is_refused_records_ask_and_ask_refused(run, trace, handled):
    record = one_tool_record(run, trace, call("change"), approver=PreApproved({"look"}))

    assert (record["decision"], record["rule"], record["outcome"]) == (
        "ask",
        "ask_refused",
        "denied",
    )
    assert record["attempts"] == 0
    assert handled == []


def test_an_ask_with_no_approver_records_ask_and_ask_no_approver(run, trace, handled):
    record = one_tool_record(run, trace, call("change"), approver=DenyAll())

    assert (record["decision"], record["rule"], record["outcome"]) == (
        "ask",
        "ask_no_approver",
        "denied",
    )
    assert handled == []


def test_an_unknown_tool_records_no_decision(run, trace):
    record = one_tool_record(run, trace, call("nope"))

    assert (record["decision"], record["rule"], record["outcome"]) == (None, None, "unknown_tool")


def test_invalid_arguments_record_no_decision(run, trace):
    record = one_tool_record(run, trace, call("look", text=7))

    assert (record["decision"], record["rule"], record["outcome"]) == (
        None,
        None,
        "invalid_arguments",
    )


# --- attempts of a tool, and the calls left over when a run stops ---


def test_a_retried_tool_records_its_attempts(run, trace):
    record = one_tool_record(run, trace, call("flaky"))

    assert (record["outcome"], record["attempts"]) == ("ok", 2)


def test_the_calls_after_the_last_allowed_error_are_recorded_as_not_run(run, trace):
    model = ScriptedModel([tool_turn(call("nope", 1), call("nope", 2), call("look", 3))])

    result = run(model, trace=trace, limits=RunLimits(max_consecutive_errors=2))

    assert result.stop_reason == "repeated_failure"
    assert [record["outcome"] for record in of_type(trace, "tool_call")] == [
        "unknown_tool",
        "unknown_tool",
        "not_run",
    ]
    assert trace.records[-1]["type"] == "run"


def test_the_calls_after_the_time_limit_are_recorded_as_not_run(run, trace, handled, now):
    # `slow` moves the injected clock past the time limit, so `look` is never run.
    model = ScriptedModel([tool_turn(call("slow", 1), call("look", 2))])

    result = run(model, trace=trace, clock=lambda: now[0])

    assert result.stop_reason == "time_limit"
    assert [record["outcome"] for record in of_type(trace, "tool_call")] == ["ok", "not_run"]
    assert handled == []


# --- what a record must not hold ---


def test_a_cut_result_is_marked_in_the_record_and_its_text_is_not_recorded(run, trace):
    model = ScriptedModel([tool_turn(call("big")), final_turn("done")])

    run(model, trace=trace, limits=RunLimits(max_result_chars=100))

    sent = model.calls[1].messages[2]["content"][0]["content"]
    assert sent.startswith(RESULT_TEXT)
    assert sent.endswith("[cut: the result was 500 characters, the limit is 100]")
    assert len(sent.split("\n[cut: ")[0]) == 100
    (record,) = of_type(trace, "tool_call")
    assert (record["cut"], record["result_chars"]) == (True, BIG_CHARS)
    assert RESULT_TEXT not in json.dumps(trace.records)


def test_the_text_of_a_result_is_in_no_record(full_run):
    _, trace = full_run

    assert RESULT_TEXT not in json.dumps(trace.records)


def test_the_arguments_are_recorded_as_json_text_cut_to_the_result_limit(run, trace):
    record = one_tool_record(
        run, trace, call("look", text="a" * 500), limits=RunLimits(max_result_chars=100)
    )

    assert isinstance(record["arguments"], str)
    assert len(record["arguments"]) == 100
    assert record["arguments"].startswith('{"text": "aaa')


def test_arguments_that_are_not_an_object_are_still_recorded_as_text(run, trace):
    record = one_tool_record(run, trace, ToolCall("toolu_1", "look", ["not", "an", "object"]))

    assert record["outcome"] == "invalid_arguments"
    assert json.loads(record["arguments"]) == ["not", "an", "object"]


def test_the_name_of_an_unknown_tool_is_recorded_cut_and_printable(run, trace):
    record = one_tool_record(run, trace, call("x" * 200 + "\x1b[2J"))

    assert record["tool"] == "x" * 64


def test_a_control_character_in_a_tool_name_is_not_recorded(run, trace):
    record = one_tool_record(run, trace, call("no\x1b[2Jpe\n"))

    assert record["tool"] == "no?[2Jpe?"


def test_no_record_holds_the_credential(run, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)
    settings = AgentSettings()
    assert settings.configured
    trace = Trace.in_dir(tmp_path / "traces")
    model = ScriptedModel(
        [tool_turn(call("look", 1, text="t"), call("change", 2), call("nope", 3)), final_turn("a")]
    )

    run(model, trace=trace, limits=settings.limits())

    assert len(trace.records) == 6
    assert MARKER_KEY not in json.dumps(trace.records)
    assert MARKER_KEY not in trace.path.read_text(encoding="utf-8")


# --- the JSON Lines file ---


def test_the_file_holds_the_same_records_one_json_object_per_line(run, tmp_path):
    trace = Trace(tmp_path / "run.jsonl")
    model = ScriptedModel(
        [tool_turn(call("look", 1, text="é\nline"), call("nope", 2)), final_turn("done")]
    )

    run(model, trace=trace)

    lines = trace.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(trace.records) == 5
    assert [json.loads(line) for line in lines] == trace.records
    assert all(isinstance(json.loads(line), dict) for line in lines)


def test_a_trace_with_no_path_writes_no_file(run, trace, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    run(ScriptedModel([final_turn("done")]), trace=trace)

    assert trace.path is None
    assert list(tmp_path.rglob("*.jsonl")) == []


def test_each_record_is_in_the_file_as_soon_as_it_is_written(tmp_path):
    trace = Trace(tmp_path / "run.jsonl")

    trace.write("model_call", step=1)

    assert json.loads(trace.path.read_text(encoding="utf-8")) == {
        "run_id": trace.run_id,
        "seq": 1,
        "type": "model_call",
        "step": 1,
    }
