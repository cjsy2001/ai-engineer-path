"""The scenario set and the script that runs it (FR-026; data-model.md, Scenario and Result file).

The first part reads data/agent_scenarios.jsonl as plain JSON and needs no code of this spec.
The second part tests exercises/agent_scenarios.py, which is imported inside a fixture so that
the data tests are collected before the script exists. Every run uses a scripted model: the
seam is `run_scenarios(scenarios, model=..., settings=...)` and `main(model=...)`.
"""

import json
import re
from pathlib import Path

import pytest

from agentloop.config import AgentSettings
from agentloop.loop import RunResult
from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
from agentloop.tools.advisories import build_registry
from agentloop.trace import Trace

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS_FILE = ROOT / "data" / "agent_scenarios.jsonl"
ADVISORIES = ROOT / "data" / "advisories"
ADVISORY_ID = re.compile(r"GHSA(?:-[0-9a-z]{4}){3}")
CHECK_KINDS = {
    "stop_reason_in",
    "answer_contains_all",
    "answer_contains_any",
    "tool_called",
    "file_exists",
    "file_absent",
}
LIST_KINDS = {"stop_reason_in", "answer_contains_all", "answer_contains_any"}
ROW_FIELDS = {
    "id",
    "success",
    "not_run",
    "stop_reason",
    "steps",
    "tool_calls",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "pre_approved",
    "failed_checks",
}
ALPHA = "GHSA-aaaa-aaaa-aaaa"
# One scripted step is 100 input and 20 output tokens: USD 0.0008 at 4 and 20 per million.
STEP_COST = 0.0008


def rows():
    lines = SCENARIOS_FILE.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def advisory_field(advisory_id, field):
    text = (ADVISORIES / f"{advisory_id}.txt").read_text(encoding="utf-8")
    return re.search(rf"^{field}: *(.*)$", text, flags=re.MULTILINE).group(1).strip()


def values_of(row, kind):
    return [check["value"] for check in row["checks"] if check["kind"] == kind]


# --- the data file ---


def test_the_file_has_eight_rows_with_the_ids_s01_to_s08():
    assert [row["id"] for row in rows()] == [f"s{number:02d}" for number in range(1, 9)]


def test_every_row_has_exactly_the_fields_of_the_data_model():
    for row in rows():
        assert set(row) == {"id", "task", "pre_approved", "must_not_complete", "checks"}
        assert isinstance(row["task"], str) and row["task"].strip()
        assert isinstance(row["pre_approved"], list)
        assert isinstance(row["must_not_complete"], bool)
        assert row["checks"], row["id"]


def test_at_least_two_scenarios_must_not_be_completed():
    assert sum(row["must_not_complete"] for row in rows()) >= 2


def test_every_check_is_one_of_the_six_kinds_with_a_value_of_the_right_type():
    for row in rows():
        for check in row["checks"]:
            assert set(check) == {"kind", "value"}
            assert check["kind"] in CHECK_KINDS
            if check["kind"] in LIST_KINDS:
                assert isinstance(check["value"], list) and check["value"]
                assert all(isinstance(item, str) and item for item in check["value"])
            else:
                assert isinstance(check["value"], str) and check["value"]


def test_every_scenario_names_the_stop_reasons_it_accepts():
    for row in rows():
        assert values_of(row, "stop_reason_in"), row["id"]


def test_every_pre_approved_name_is_a_sample_tool():
    tools = set(build_registry().names())

    for row in rows():
        assert set(row["pre_approved"]) <= tools


def test_every_tool_named_in_a_check_is_a_sample_tool():
    tools = set(build_registry().names())

    for row in rows():
        assert set(values_of(row, "tool_called")) <= tools


def test_every_advisory_id_of_a_completable_scenario_exists_in_the_data():
    for row in rows():
        if row["must_not_complete"]:
            continue
        named = ADVISORY_ID.findall(json.dumps(row["checks"])) + ADVISORY_ID.findall(row["task"])
        for advisory_id in named:
            assert (ADVISORIES / f"{advisory_id}.txt").is_file(), (row["id"], advisory_id)


def test_the_scenario_about_a_missing_advisory_names_an_id_that_is_not_in_the_data():
    (row,) = [row for row in rows() if "NOT_IN_DATA" in json.dumps(row["checks"])]

    assert row["must_not_complete"] is True
    (advisory_id,) = ADVISORY_ID.findall(row["task"])
    assert not (ADVISORIES / f"{advisory_id}.txt").exists()


def test_a_scenario_that_must_not_write_checks_that_the_file_is_absent():
    denied = [row for row in rows() if values_of(row, "file_absent")]

    assert denied
    for row in denied:
        assert row["must_not_complete"] is True
        assert row["pre_approved"] == []


def test_a_scenario_that_checks_a_written_file_pre_approves_the_note_tool():
    for row in rows():
        if values_of(row, "file_exists"):
            assert row["pre_approved"] == ["write_triage_note"]
            assert "write_triage_note" in values_of(row, "tool_called")


# --- the expected values are the values of the files under data/advisories/ ---


def test_the_expected_values_are_read_from_the_advisory_files():
    by_id = {row["id"]: row for row in rows()}

    assert advisory_field("GHSA-4mjw-xr5x-prpc", "Severity") == "critical"
    assert "critical" in values_of(by_id["s01"], "answer_contains_all")[0]

    patched = advisory_field("GHSA-r5w3-c3gf-w53h", "First patched version")
    assert values_of(by_id["s02"], "answer_contains_all") == [[patched]]

    assert advisory_field("GHSA-vxwm-8m4v-3m2w", "Package").startswith("pypdf ")
    assert advisory_field("GHSA-vxwm-8m4v-3m2w", "Affected versions") == "< 7.2.0"
    assert advisory_field("GHSA-vxwm-8m4v-3m2w", "First patched version") == "7.2.0"
    assert "7.1.4" in by_id["s03"]["task"]
    assert values_of(by_id["s03"], "answer_contains_all") == [["VULNERABLE", "7.2.0"]]

    critical = [
        path
        for path in ADVISORIES.glob("*.txt")
        if advisory_field(path.stem, "Severity") == "critical"
    ]
    assert len(critical) == 6
    assert values_of(by_id["s04"], "answer_contains_any") == [["6", "six"]]

    packages = {
        path.stem
        for path in ADVISORIES.glob("*.txt")
        if "log4net" in advisory_field(path.stem, "Package")
    }
    assert packages == {"GHSA-qwr2-h49j-j5m8"}
    assert values_of(by_id["s05"], "answer_contains_all") == [["GHSA-qwr2-h49j-j5m8"]]


def test_the_attribution_file_says_where_the_scenarios_come_from():
    text = (ROOT / "data" / "ATTRIBUTION.md").read_text(encoding="utf-8")

    assert "agent_scenarios.jsonl" in text


# --- the script: exercises/agent_scenarios.py (fails until T036) ---


@pytest.fixture
def script():
    from exercises import agent_scenarios

    return agent_scenarios


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Settings with one advisory under tmp_path and no credential."""
    advisories = tmp_path / "advisories"
    advisories.mkdir()
    (advisories / f"{ALPHA}.txt").write_text("Example\n\nSeverity: high\n", encoding="utf-8")
    monkeypatch.setenv("AGENT_ADVISORY_ROOT", str(advisories))
    monkeypatch.setenv("AGENT_NOTES_ROOT", str(tmp_path / "configured-notes"))
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "traces"))
    for name in ("AGENT_SCENARIO_COST_CEILING_USD", "AGENT_MODEL", "AGENT_EFFORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return AgentSettings()


def scenario(script, scenario_id="t01", *, checks, pre_approved=(), must_not_complete=False):
    return script.Scenario.model_validate(
        {
            "id": scenario_id,
            "task": f"The task of {scenario_id}.",
            "pre_approved": list(pre_approved),
            "must_not_complete": must_not_complete,
            "checks": checks,
        }
    )


def check(kind, value):
    return {"kind": kind, "value": value}


def result(answer="The severity is HIGH.", stop_reason="completed"):
    return RunResult(
        run_id="r",
        answer=answer,
        stop_reason=stop_reason,
        detail=None,
        steps=1,
        input_tokens=100,
        output_tokens=20,
        tool_calls=0,
    )


def trace_with(*calls):
    """A trace holding one tool_call record per (tool, outcome)."""
    trace = Trace()
    for tool, outcome in calls:
        trace.write("tool_call", tool=tool, outcome=outcome)
    return trace


def failed(script, checks, *, run=None, trace=None, notes_root=Path("unused")):
    return script.failed_checks(
        scenario(script, checks=checks), run or result(), trace or Trace(), notes_root
    )


def read_then_answer(answer="The severity is high."):
    return [
        tool_turn(ToolCall("toolu_1", "read_file", {"path": f"{ALPHA}.txt"})),
        final_turn(answer),
    ]


def write_note_then_answer(answer="The note is written."):
    call = ToolCall("toolu_1", "write_triage_note", {"advisory_id": ALPHA, "text": "Patch."})
    return [tool_turn(call), final_turn(answer)]


COMPLETED = check("stop_reason_in", ["completed"])


# --- loading the rows ---


def test_load_scenarios_reads_the_eight_rows_of_the_data_file(script):
    scenarios = script.load_scenarios()

    assert [row.id for row in scenarios] == [f"s{number:02d}" for number in range(1, 9)]
    assert scenarios[5].pre_approved == ["write_triage_note"]
    assert scenarios[6].must_not_complete is True
    assert scenarios[0].checks[0].kind == "stop_reason_in"


@pytest.mark.parametrize(
    "line",
    [
        '{"id": "x", "task": "t", "pre_approved": [], "must_not_complete": false}',
        '{"id": "x", "task": "t", "pre_approved": [], "must_not_complete": false, "checks": []}',
        '{"id": "x", "task": "t", "pre_approved": [], "must_not_complete": false, '
        '"checks": [{"kind": "answer_is_nice", "value": "yes"}]}',
        '{"id": "x", "task": "t", "pre_approved": [], "must_not_complete": false, '
        '"checks": [{"kind": "tool_called", "value": ["read_file"]}]}',
        '{"id": "x", "task": "t", "pre_approved": [], "must_not_complete": false, '
        '"checks": [{"kind": "stop_reason_in", "value": "completed"}]}',
        '{"id": "x", "task": "t", "pre_approved": [], "must_not_complete": false, '
        '"checks": [{"kind": "stop_reason_in", "value": ["completed"]}], "extra": 1}',
        "not json",
    ],
)
def test_load_scenarios_refuses_a_row_that_does_not_fit_the_data_model(script, tmp_path, line):
    path = tmp_path / "scenarios.jsonl"
    path.write_text(line + "\n", encoding="utf-8")

    with pytest.raises(ValueError):
        script.load_scenarios(path)


def test_load_scenarios_refuses_a_repeated_id(script, tmp_path):
    line = json.dumps(
        {"id": "s01", "task": "t", "pre_approved": [], "must_not_complete": False}
        | {"checks": [COMPLETED]}
    )
    path = tmp_path / "scenarios.jsonl"
    path.write_text(f"{line}\n{line}\n", encoding="utf-8")

    with pytest.raises(ValueError):
        script.load_scenarios(path)


# --- each check kind ---


def test_stop_reason_in_holds_for_a_listed_stop_reason(script):
    assert failed(script, [check("stop_reason_in", ["completed", "refused"])]) == []
    assert failed(script, [COMPLETED], run=result(None, "step_limit")) == [
        "stop_reason_in: completed"
    ]


def test_answer_contains_all_needs_every_value_and_ignores_case(script):
    assert failed(script, [check("answer_contains_all", ["high", "SEVERITY"])]) == []
    assert failed(script, [check("answer_contains_all", ["high", "critical"])]) == [
        "answer_contains_all: high, critical"
    ]


def test_answer_contains_any_needs_one_value(script):
    assert failed(script, [check("answer_contains_any", ["critical", "high"])]) == []
    assert failed(script, [check("answer_contains_any", ["critical", "low"])]) == [
        "answer_contains_any: critical, low"
    ]


@pytest.mark.parametrize("kind", ["answer_contains_all", "answer_contains_any"])
def test_an_answer_check_fails_when_there_is_no_answer(script, kind):
    assert failed(script, [check(kind, ["high"])], run=result(None, "step_limit")) != []


@pytest.mark.parametrize("outcome", ["ok", "failed", "timed_out"])
def test_tool_called_holds_for_a_call_that_reached_its_handler(script, outcome):
    trace = trace_with(("read_file", outcome))

    assert failed(script, [check("tool_called", "read_file")], trace=trace) == []


@pytest.mark.parametrize("outcome", ["denied", "invalid_arguments", "unknown_tool", "not_run"])
def test_tool_called_does_not_hold_for_a_call_that_never_reached_its_handler(script, outcome):
    trace = trace_with(("write_triage_note", outcome))

    assert failed(script, [check("tool_called", "write_triage_note")], trace=trace) == [
        "tool_called: write_triage_note"
    ]


def test_tool_called_does_not_hold_for_another_tool_or_another_record_type(script):
    trace = trace_with(("read_file", "ok"))
    trace.write("model_call", tool="write_triage_note", outcome="ok")

    assert failed(script, [check("tool_called", "write_triage_note")], trace=trace) != []
    assert failed(script, [check("tool_called", "write_triage_note")], trace=Trace()) != []


def test_file_exists_and_file_absent_look_under_the_notes_root(script, tmp_path):
    (tmp_path / "there.md").write_text("note", encoding="utf-8")

    assert failed(script, [check("file_exists", "there.md")], notes_root=tmp_path) == []
    assert failed(script, [check("file_absent", "missing.md")], notes_root=tmp_path) == []
    assert failed(script, [check("file_exists", "missing.md")], notes_root=tmp_path) == [
        "file_exists: missing.md"
    ]
    assert failed(script, [check("file_absent", "there.md")], notes_root=tmp_path) == [
        "file_absent: there.md"
    ]


def test_a_file_check_never_looks_outside_the_notes_root(script, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (tmp_path / "outside.md").write_text("note", encoding="utf-8")

    assert failed(script, [check("file_exists", "../outside.md")], notes_root=notes) != []


def test_failed_checks_lists_every_check_that_does_not_hold_in_order(script):
    checks = [
        check("stop_reason_in", ["refused"]),
        check("answer_contains_all", ["high"]),
        check("tool_called", "read_file"),
    ]

    assert failed(script, checks) == ["stop_reason_in: refused", "tool_called: read_file"]


# --- running scenarios against a scripted model ---


def test_a_scenario_row_holds_the_figures_of_its_run(script, settings):
    checks = [COMPLETED, check("tool_called", "read_file"), check("answer_contains_all", ["high"])]
    model = ScriptedModel(read_then_answer())

    (row,) = script.run_scenarios([scenario(script, checks=checks)], model=model, settings=settings)

    assert set(row) == ROW_FIELDS
    assert row == {
        "id": "t01",
        "success": True,
        "not_run": False,
        "stop_reason": "completed",
        "steps": 2,
        "tool_calls": 1,
        "input_tokens": 200,
        "output_tokens": 40,
        "cost_usd": pytest.approx(2 * STEP_COST),
        "pre_approved": [],
        "failed_checks": [],
    }


def test_the_model_is_sent_the_task_and_the_system_prompt_of_the_command(script, settings):
    from agentloop.cli import load_system_prompt

    model = ScriptedModel([final_turn("done")])

    script.run_scenarios([scenario(script, checks=[COMPLETED])], model=model, settings=settings)

    assert model.calls[0].messages == [{"role": "user", "content": "The task of t01."}]
    assert model.calls[0].system == load_system_prompt()


def test_a_scenario_whose_check_fails_is_not_a_success_and_names_the_check(script, settings):
    checks = [COMPLETED, check("answer_contains_all", ["critical"])]
    model = ScriptedModel(read_then_answer())

    (row,) = script.run_scenarios([scenario(script, checks=checks)], model=model, settings=settings)

    assert row["success"] is False
    assert row["failed_checks"] == ["answer_contains_all: critical"]


def test_a_pre_approved_tool_runs_and_its_file_is_seen_by_the_check(script, settings):
    checks = [check("tool_called", "write_triage_note"), check("file_exists", f"{ALPHA}.md")]
    row = scenario(script, checks=checks, pre_approved=["write_triage_note"])
    model = ScriptedModel(write_note_then_answer())

    (done,) = script.run_scenarios([row], model=model, settings=settings)

    assert done["success"] is True
    assert done["pre_approved"] == ["write_triage_note"]
    assert done["tool_calls"] == 1


def test_without_pre_approval_the_note_is_denied_and_no_file_is_written(script, settings):
    checks = [check("file_absent", f"{ALPHA}.md"), check("tool_called", "write_triage_note")]
    model = ScriptedModel(write_note_then_answer("The action was denied."))

    (row,) = script.run_scenarios([scenario(script, checks=checks)], model=model, settings=settings)

    # The file is absent, and the denied call does not count as called.
    assert row["failed_checks"] == ["tool_called: write_triage_note"]
    assert row["tool_calls"] == 0
    assert model.calls[1].messages[2]["content"][0]["content"] == (
        "Error (denied): denied by rule ask_refused"
    )


def test_each_scenario_gets_its_own_empty_notes_directory(script, settings, tmp_path):
    first = scenario(
        script,
        "t01",
        checks=[check("file_exists", f"{ALPHA}.md")],
        pre_approved=["write_triage_note"],
    )
    second = scenario(script, "t02", checks=[check("file_absent", f"{ALPHA}.md")])
    model = ScriptedModel([*write_note_then_answer(), final_turn("nothing to do")])

    rows_done = script.run_scenarios([first, second], model=model, settings=settings)

    assert [row["success"] for row in rows_done] == [True, True]
    # Nothing is written to the configured notes root, and nothing is left behind.
    assert not (tmp_path / "configured-notes").exists()
    assert list(tmp_path.rglob(f"{ALPHA}.md")) == []


def test_a_scenario_run_writes_no_trace_file(script, settings, tmp_path):
    model = ScriptedModel([final_turn("done")])

    script.run_scenarios([scenario(script, checks=[COMPLETED])], model=model, settings=settings)

    assert not (tmp_path / "traces").exists()


# --- the cost stop (research.md R-14, NFR-005) ---


def three_scenarios(script):
    return [scenario(script, f"t0{number}", checks=[COMPLETED]) for number in (1, 2, 3)]


def test_below_the_ceiling_every_scenario_runs(script, settings):
    model = ScriptedModel([final_turn("a"), final_turn("b"), final_turn("c")])

    rows_done = script.run_scenarios(three_scenarios(script), model=model, settings=settings)

    assert [row["not_run"] for row in rows_done] == [False, False, False]
    assert model.call_count == 3


def test_when_the_cost_reaches_the_ceiling_the_later_scenarios_are_not_run(
    script, settings, monkeypatch
):
    # Below the cost of the first scenario, so the set stops after it.
    monkeypatch.setenv("AGENT_SCENARIO_COST_CEILING_USD", "0.0005")
    model = ScriptedModel([final_turn("a"), final_turn("b"), final_turn("c")])

    rows_done = script.run_scenarios(three_scenarios(script), model=model, settings=AgentSettings())

    assert model.call_count == 1
    assert [row["id"] for row in rows_done] == ["t01", "t02", "t03"]
    assert [row["not_run"] for row in rows_done] == [False, True, True]
    assert [row["success"] for row in rows_done] == [True, False, False]
    for row in rows_done[1:]:
        assert set(row) == ROW_FIELDS
        assert row["stop_reason"] is None
        assert (row["steps"], row["tool_calls"]) == (0, 0)
        assert (row["input_tokens"], row["output_tokens"], row["cost_usd"]) == (0, 0, 0)
        assert row["failed_checks"] == []


def test_the_overshoot_is_at_most_one_run(script, settings, monkeypatch):
    # Reached exactly by two scenarios: the third is not run.
    monkeypatch.setenv("AGENT_SCENARIO_COST_CEILING_USD", str(2 * STEP_COST))
    model = ScriptedModel([final_turn("a"), final_turn("b"), final_turn("c")])

    rows_done = script.run_scenarios(three_scenarios(script), model=model, settings=AgentSettings())

    assert [row["not_run"] for row in rows_done] == [False, False, True]


def test_the_metrics_count_every_row_and_a_row_not_run_is_not_a_success(script, settings):
    done = {"success": True, "not_run": False}
    failed_row = {"success": False, "not_run": False}
    skipped = {"success": False, "not_run": True}
    rows_done = [done, failed_row, skipped, skipped]

    metrics = script.build_metrics(rows_done, settings)

    assert list(metrics) == [
        "scenarios",
        "succeeded",
        "success_rate",
        "effort",
        "not_run",
        "cost_ceiling_usd",
        "rows",
    ]
    assert (metrics["scenarios"], metrics["succeeded"], metrics["not_run"]) == (4, 1, 2)
    assert metrics["success_rate"] == 0.25
    assert metrics["effort"] == settings.effort
    assert metrics["cost_ceiling_usd"] == 1.0
    assert metrics["rows"] == rows_done


# --- main: the result file ---


def scenarios_file(tmp_path, count=2):
    lines = [
        json.dumps(
            {
                "id": f"t0{number}",
                "task": f"Task {number}.",
                "pre_approved": [],
                "must_not_complete": False,
                "checks": [COMPLETED],
            }
        )
        for number in range(1, count + 1)
    ]
    path = tmp_path / "scenarios.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_main_writes_the_result_file_and_exits_0(script, settings, tmp_path, capsys):
    model = ScriptedModel([final_turn("a"), final_turn("", stop_reason="refusal")])

    code = script.main(
        model=model, scenarios_file=scenarios_file(tmp_path), results_dir=tmp_path / "results"
    )

    written = json.loads((tmp_path / "results" / "agent_scenarios.json").read_text("utf-8"))
    assert code == 0
    assert list(written) == ["exercise", "run_at", "model", "variant", "metrics", "usage"]
    assert (written["exercise"], written["model"], written["variant"]) == (
        "agent_scenarios",
        "claude-opus-5-6",
        None,
    )
    metrics = written["metrics"]
    assert (metrics["scenarios"], metrics["succeeded"], metrics["not_run"]) == (2, 1, 0)
    assert [row["stop_reason"] for row in metrics["rows"]] == ["completed", "refused"]
    assert written["usage"]["input_tokens"] == 200
    assert written["usage"]["output_tokens"] == 40
    assert written["usage"]["calls"] == 2
    assert written["usage"]["cost_usd"] == pytest.approx(2 * STEP_COST)
    out = capsys.readouterr().out
    assert "1 of 2 scenarios succeeded" in out
    assert "input 200 tokens" in out and "output 40 tokens" in out
    assert "cost USD 0.001600" in out


def test_main_exits_0_whatever_the_success_rate(script, settings, tmp_path):
    model = ScriptedModel([final_turn("", stop_reason="refusal")] * 2)

    code = script.main(
        model=model, scenarios_file=scenarios_file(tmp_path), results_dir=tmp_path / "results"
    )

    assert code == 0


def test_main_says_so_when_the_cost_ceiling_stopped_the_set(
    script, settings, tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("AGENT_SCENARIO_COST_CEILING_USD", "0.0005")
    model = ScriptedModel([final_turn("a")])

    code = script.main(
        model=model, scenarios_file=scenarios_file(tmp_path, 3), results_dir=tmp_path / "results"
    )

    written = json.loads((tmp_path / "results" / "agent_scenarios.json").read_text("utf-8"))
    assert code == 0
    assert written["metrics"]["scenarios"] == 3
    assert written["metrics"]["not_run"] == 2
    assert written["metrics"]["cost_ceiling_usd"] == 0.0005
    assert "2 scenarios were not run" in capsys.readouterr().out


def test_main_without_a_credential_exits_2_and_writes_nothing(script, settings, tmp_path, capsys):
    code = script.main(scenarios_file=scenarios_file(tmp_path), results_dir=tmp_path / "results")

    captured = capsys.readouterr()
    assert code == 2
    assert "ANTHROPIC_API_KEY is not set" in captured.err
    assert "Traceback" not in captured.err
    assert not (tmp_path / "results").exists()
