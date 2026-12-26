"""The command `python -m agentloop`: arguments, output and exit codes (FR-025).

Every run here uses a scripted model and roots under tmp_path, the trace directory included, so
no test writes into the repo or needs a credential. `agentloop.cli` is imported inside the
fixture: the file must be collected before the command exists.
"""

import json

import pytest

from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn

ADVISORY = "GHSA-479r-gv45-rqj9"
ADVISORY_TEXT = "Example: a test advisory\n\nSeverity: moderate\nFirst patched version: 1.9.1\n"
TASK = "What is the severity of GHSA-479r-gv45-rqj9?"
MARKER_KEY = "marker-key-not-a-real-credential"


@pytest.fixture
def roots(tmp_path, monkeypatch):
    """Advisory, notes and trace roots under tmp_path, set through the environment; no key."""
    advisories = tmp_path / "advisories"
    advisories.mkdir()
    (advisories / f"{ADVISORY}.txt").write_text(ADVISORY_TEXT, encoding="utf-8")
    monkeypatch.setenv("AGENT_ADVISORY_ROOT", str(advisories))
    monkeypatch.setenv("AGENT_NOTES_ROOT", str(tmp_path / "notes"))
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for name in ("AGENT_MAX_STEPS", "AGENT_MODEL", "AGENT_TOKEN_BUDGET"):
        monkeypatch.delenv(name, raising=False)
    # Nothing may land in the repo, whatever a test gets wrong.
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def main(roots):
    from agentloop import cli

    return cli.main


def read_then_answer(answer="The severity is moderate."):
    return ScriptedModel(
        [
            tool_turn(ToolCall("toolu_1", "read_file", {"path": f"{ADVISORY}.txt"})),
            final_turn(answer),
        ]
    )


def write_note_then_answer():
    call = ToolCall("toolu_1", "write_triage_note", {"advisory_id": ADVISORY, "text": "Patch."})
    return ScriptedModel([tool_turn(call), final_turn("Done.")])


def first_result(model):
    return model.calls[1].messages[2]["content"][0]


def trace_files(roots):
    return sorted((roots / "traces").glob("*.jsonl"))


class FakeTerminal:
    """Stands in for `sys.stdin`: a terminal that answers each prompt with the next line."""

    def __init__(self, *lines):
        self._lines = list(lines)

    def isatty(self):
        return True

    def readline(self):
        return self._lines.pop(0) if self._lines else ""


# --- a run to an answer ---


def test_a_completed_run_prints_the_answer_and_exits_0(main, capsys):
    code = main([TASK], model=read_then_answer())

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("The severity is moderate.\n")


def test_the_summary_has_one_line_each_for_the_figures_of_the_run(main, capsys, roots):
    main([TASK], model=read_then_answer())

    lines = capsys.readouterr().out.splitlines()
    (trace_file,) = trace_files(roots)
    assert lines[-6:] == [
        "stop reason: completed",
        "steps: 2",
        "tool calls: 1",
        "input tokens: 200",
        "output tokens: 40",
        f"trace: {trace_file}",
    ]


def test_nothing_is_written_to_stderr_for_a_normal_run(main, capsys):
    main([TASK], model=read_then_answer())

    assert capsys.readouterr().err == ""


def test_the_task_is_the_first_user_message_and_the_system_prompt_is_the_prompt_file(main):
    from agentloop import cli

    model = read_then_answer()

    main([TASK], model=model)

    first = model.calls[0]
    assert first.messages == [{"role": "user", "content": TASK}]
    assert first.system == cli.load_system_prompt()
    assert "NOT_IN_DATA" in first.system
    assert "denied" in first.system
    # The prompt is fixed for the run.
    assert model.calls[1].system == first.system


def test_the_model_is_given_the_five_sample_tools(main):
    model = read_then_answer()

    main([TASK], model=model)

    assert [tool["name"] for tool in model.calls[0].tools] == [
        "list_advisories",
        "read_file",
        "search_advisories",
        "compare_versions",
        "write_triage_note",
    ]


def test_the_tools_read_from_the_configured_advisory_root(main):
    model = read_then_answer()

    main([TASK], model=model)

    assert first_result(model)["content"] == ADVISORY_TEXT
    assert first_result(model)["is_error"] is False


def test_an_empty_answer_is_printed_as_no_answer(main, capsys):
    code = main([TASK], model=ScriptedModel([final_turn("")]))

    assert code == 0
    assert capsys.readouterr().out.startswith("no answer\n")


def test_control_characters_in_the_answer_are_not_printed(main, capsys):
    main([TASK], model=ScriptedModel([final_turn("line one\n\tline two\x1b[2J\x07")]))

    out = capsys.readouterr().out
    assert out.startswith("line one\n\tline two?[2J?\n")
    assert "\x1b" not in out


# --- a run that does not complete ---


def test_a_run_that_reaches_the_step_limit_exits_1_with_no_answer(main, capsys):
    code = main(["--max-steps", "1", TASK], model=read_then_answer())

    out = capsys.readouterr().out
    assert code == 1
    assert out.startswith("no answer\n")
    assert "stop reason: step_limit" in out.splitlines()
    assert "steps: 1" in out.splitlines()


def test_max_steps_overrides_the_setting(main, monkeypatch):
    monkeypatch.setenv("AGENT_MAX_STEPS", "7")
    model = read_then_answer()

    main(["--max-steps", "1", TASK], model=model)

    assert model.call_count == 1


def test_without_max_steps_the_setting_is_used(main, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_MAX_STEPS", "1")
    model = read_then_answer()

    code = main([TASK], model=model)

    assert (code, model.call_count) == (1, 1)
    assert "stop reason: step_limit" in capsys.readouterr().out.splitlines()


def test_the_detail_of_a_model_error_is_on_the_stop_reason_line(main, capsys):
    model = ScriptedModel([final_turn("half an ans", stop_reason="max_tokens")])

    code = main([TASK], model=model)

    out = capsys.readouterr().out
    assert code == 1
    assert "stop reason: model_error (max_tokens)" in out.splitlines()
    assert "half an ans" not in out


def test_a_refusal_exits_1(main, capsys):
    code = main([TASK], model=ScriptedModel([final_turn("", stop_reason="refusal")]))

    assert code == 1
    assert "stop reason: refused" in capsys.readouterr().out.splitlines()


# --- the trace ---


def test_a_run_writes_its_trace_file_under_the_configured_directory(main, roots):
    main([TASK], model=read_then_answer())

    (trace_file,) = trace_files(roots)
    records = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()]
    assert [record["type"] for record in records] == [
        "model_call",
        "tool_call",
        "model_call",
        "run",
    ]
    assert records[-1]["stop_reason"] == "completed"
    assert trace_file.stem == records[0]["run_id"]


def test_no_trace_writes_no_file_and_says_so(main, capsys, roots):
    code = main(["--no-trace", TASK], model=read_then_answer())

    assert code == 0
    assert not (roots / "traces").exists()
    assert list(roots.rglob("*.jsonl")) == []
    assert capsys.readouterr().out.splitlines()[-1] == "trace: not written (--no-trace)"


def test_a_trace_directory_that_cannot_be_created_exits_2_before_any_model_call(
    main, capsys, roots, monkeypatch
):
    blocker = roots / "a-file"
    blocker.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("AGENT_TRACE_DIR", str(blocker / "traces"))
    model = read_then_answer()

    code = main([TASK], model=model)

    captured = capsys.readouterr()
    assert code == 2
    assert model.call_count == 0
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "trace" in captured.err
    assert "Traceback" not in captured.err


# --- usage errors: exit code 2 and one line on stderr ---


@pytest.mark.parametrize(
    "argv",
    [
        [],
        [""],
        ["   "],
        ["--max-steps", "3"],
        ["--max-steps", "0", TASK],
        ["--max-steps", "-2", TASK],
        ["--max-steps", "many", TASK],
        ["--approve", "delete_everything", TASK],
        ["--approve", "write_triage_note", "--approve", "nope", TASK],
        ["--unknown-flag", TASK],
        [TASK, "a second task"],
    ],
)
def test_a_usage_error_exits_2_with_one_line_on_stderr_and_no_model_call(main, capsys, roots, argv):
    model = read_then_answer()

    code = main(argv, model=model)

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err
    assert model.call_count == 0
    assert not (roots / "traces").exists()


def test_an_approve_name_that_is_not_a_tool_is_named_in_the_message(main, capsys):
    main(["--approve", "delete_everything", TASK], model=read_then_answer())

    err = capsys.readouterr().err
    assert "delete_everything" in err
    assert "write_triage_note" in err


def test_a_missing_credential_exits_2_with_the_message_and_no_stack_trace(main, capsys, roots):
    code = main([TASK])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.splitlines() == ["agentloop: ANTHROPIC_API_KEY is not set"]
    assert not (roots / "traces").exists()


def test_an_invalid_setting_exits_2_with_one_line(main, capsys, monkeypatch):
    monkeypatch.setenv("AGENT_MAX_STEPS", "0")
    model = read_then_answer()

    code = main([TASK], model=model)

    captured = capsys.readouterr()
    assert code == 2
    assert len(captured.err.splitlines()) == 1
    assert "max_steps" in captured.err
    assert model.call_count == 0


def test_the_credential_value_is_never_printed(main, capsys, monkeypatch, roots):
    monkeypatch.setenv("ANTHROPIC_API_KEY", MARKER_KEY)

    main([TASK], model=read_then_answer())

    captured = capsys.readouterr()
    (trace_file,) = trace_files(roots)
    assert MARKER_KEY not in captured.out + captured.err
    assert MARKER_KEY not in trace_file.read_text(encoding="utf-8")


# --- approval (FR-016, D-015) ---


def test_approve_lets_the_note_tool_run(main, roots):
    model = write_note_then_answer()

    code = main(["--approve", "write_triage_note", TASK], model=model)

    assert code == 0
    assert (roots / "notes" / f"{ADVISORY}.md").read_text(encoding="utf-8") == "Patch."
    assert first_result(model)["is_error"] is False


def test_without_approve_the_note_tool_is_denied_when_stdin_is_not_a_terminal(main, roots, capsys):
    model = write_note_then_answer()

    code = main([TASK], model=model)

    captured = capsys.readouterr()
    assert code == 0
    assert not (roots / "notes").exists()
    assert first_result(model) == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "Error (denied): denied by rule ask_refused",
        "is_error": True,
    }
    # Nobody was asked: no prompt was written anywhere.
    assert "Run it?" not in captured.out + captured.err


def test_approving_a_read_only_tool_does_not_approve_the_note_tool(main, roots):
    model = write_note_then_answer()

    main(["--approve", "read_file", TASK], model=model)

    assert not (roots / "notes").exists()
    assert first_result(model)["is_error"] is True


def test_on_a_terminal_the_answer_yes_lets_the_note_tool_run(main, roots, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeTerminal("y\n"))
    model = write_note_then_answer()

    main([TASK], model=model)

    captured = capsys.readouterr()
    assert (roots / "notes" / f"{ADVISORY}.md").is_file()
    # The prompt goes to stderr, so the answer on stdout stays clean.
    assert "write_triage_note" in captured.err
    assert "Run it? [y/N]" in captured.err
    assert "Run it?" not in captured.out


@pytest.mark.parametrize("line", ["n\n", "\n", "", "maybe\n"])
def test_on_a_terminal_any_other_answer_denies(main, roots, monkeypatch, line):
    monkeypatch.setattr("sys.stdin", FakeTerminal(line))
    model = write_note_then_answer()

    main([TASK], model=model)

    assert not (roots / "notes").exists()
    assert first_result(model)["content"] == "Error (denied): denied by rule ask_refused"


def test_an_abbreviated_flag_is_a_usage_error(main, capsys, roots):
    model = write_note_then_answer()

    code = main(["--app", "write_triage_note", TASK], model=model)

    assert code == 2
    assert model.call_count == 0
    assert not (roots / "notes").exists()


def test_ctrl_c_stops_the_command_with_one_line_and_exit_130(main, capsys):
    code = main([TASK], model=ScriptedModel([KeyboardInterrupt()]))

    captured = capsys.readouterr()
    assert code == 130
    assert captured.err.splitlines() == ["agentloop: interrupted"]
    assert captured.out == ""


# --- the module entry point ---


def test_python_m_agentloop_with_no_task_exits_2(roots):
    import subprocess
    import sys

    done = subprocess.run(
        [sys.executable, "-m", "agentloop"], capture_output=True, text=True, check=False
    )

    assert done.returncode == 2
    assert done.stdout == ""
    assert len(done.stderr.splitlines()) == 1
