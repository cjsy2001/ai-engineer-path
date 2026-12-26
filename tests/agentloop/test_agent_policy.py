"""The permission policy and the approvers (FR-014, FR-016, FR-017, FR-018; research.md R-09).

Every test of an approver is a function named `test_approver_...` and imports
`agentloop.approval` through the `approval` fixture, so the policy tests can be run alone with
`-k "not test_approver_"` before that module exists.
"""

import dataclasses

import pytest
from pydantic import BaseModel, ConfigDict

from agentloop.policy import Decision, PermissionOutcome, Policy, Rule, default_policy
from agentloop.tools.advisories import build_registry
from agentloop.tools.registry import Tool, ToolContext, ToolRegistry


class TextInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = ""


class PathInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    other: str = ""


def no_handler(arguments, context):
    raise AssertionError("the policy must not run a handler")


def make_tool(name="echo", **changes) -> Tool:
    fields = {
        "name": name,
        "description": "A tool for the policy tests.",
        "input_model": TextInput,
        "handler": no_handler,
    }
    return Tool(**(fields | changes))


READ = make_tool("read_thing")
WRITE = make_tool("write_thing", side_effect="side_effecting")
READ_PATH = make_tool(
    "read_path", input_model=PathInput, path_params=("path",), path_root="advisories"
)
WRITE_PATH = make_tool(
    "write_path",
    input_model=PathInput,
    side_effect="side_effecting",
    path_params=("path",),
    path_root="notes",
)

ALLOW_ALL = Rule("allow_all", Decision.ALLOW)
DENY_ALL = Rule("deny_all", Decision.DENY)


@pytest.fixture
def context(tmp_path):
    (tmp_path / "advisories").mkdir()
    (tmp_path / "advisories" / "ok.txt").write_text("inside", encoding="utf-8")
    (tmp_path / "notes").mkdir()
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    return ToolContext(advisory_root=tmp_path / "advisories", notes_root=tmp_path / "notes")


@pytest.fixture
def approval():
    import agentloop.approval as module

    return module


def check(policy, tool, context, **arguments):
    return policy.check(tool, tool.input_model(**arguments), context)


# --- rules ---


def test_a_rule_by_tool_name_matches_only_that_tool(context):
    policy = Policy((Rule("allow_read_thing", Decision.ALLOW, tool="read_thing"),))

    assert check(policy, READ, context) == PermissionOutcome(Decision.ALLOW, "allow_read_thing")
    assert check(policy, WRITE, context) == PermissionOutcome(Decision.DENY, "default_deny")


def test_a_rule_by_side_effect_class_matches_every_tool_of_that_class(context):
    policy = Policy(
        (
            Rule("ask_writes", Decision.ASK, side_effect="side_effecting"),
            Rule("allow_reads", Decision.ALLOW, side_effect="read_only"),
        )
    )

    assert check(policy, WRITE, context) == PermissionOutcome(Decision.ASK, "ask_writes")
    assert check(policy, READ, context) == PermissionOutcome(Decision.ALLOW, "allow_reads")
    assert check(policy, READ_PATH, context, path="ok.txt").rule == "allow_reads"


def test_a_rule_that_sets_neither_matches_every_call(context):
    policy = Policy((DENY_ALL,))

    assert check(policy, READ, context) == PermissionOutcome(Decision.DENY, "deny_all")
    assert check(policy, WRITE, context) == PermissionOutcome(Decision.DENY, "deny_all")


def test_a_rule_that_sets_both_needs_both_to_match(context):
    rule = Rule("allow_one", Decision.ALLOW, tool="read_thing", side_effect="side_effecting")

    assert check(Policy((rule,)), READ, context).rule == "default_deny"
    assert check(Policy((rule,)), WRITE, context).rule == "default_deny"


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        ((DENY_ALL, ALLOW_ALL), PermissionOutcome(Decision.DENY, "deny_all")),
        ((ALLOW_ALL, DENY_ALL), PermissionOutcome(Decision.ALLOW, "allow_all")),
        (
            (Rule("ask_read", Decision.ASK, tool="read_thing"), ALLOW_ALL),
            PermissionOutcome(Decision.ASK, "ask_read"),
        ),
        (
            (Rule("deny_other", Decision.DENY, tool="other"), ALLOW_ALL),
            PermissionOutcome(Decision.ALLOW, "allow_all"),
        ),
    ],
)
def test_the_first_matching_rule_wins(context, rules, expected):
    assert check(Policy(rules), READ, context) == expected


def test_no_matching_rule_means_deny(context):
    policy = Policy((Rule("allow_other", Decision.ALLOW, tool="other"),))

    assert check(policy, READ, context) == PermissionOutcome(Decision.DENY, "default_deny")


def test_an_empty_policy_denies_everything(context):
    policy = Policy(())

    for tool in (READ, WRITE):
        assert check(policy, tool, context) == PermissionOutcome(Decision.DENY, "default_deny")


def test_the_decision_values_are_the_three_words():
    assert [decision.value for decision in Decision] == ["allow", "deny", "ask"]


# --- path confinement comes first and is not a rule ---


@pytest.mark.parametrize("path", ["../secret.txt", "/etc/passwd", "sub/../../secret.txt", ".."])
def test_a_path_outside_its_root_is_denied_before_any_rule(context, path):
    policy = Policy((Rule("allow_read_path", Decision.ALLOW, tool="read_path"), ALLOW_ALL))

    outcome = check(policy, READ_PATH, context, path=path)

    assert outcome == PermissionOutcome(Decision.DENY, "path_outside_root")


def test_a_link_that_points_outside_its_root_is_denied(context, tmp_path):
    (context.advisory_root / "escape.txt").symlink_to(tmp_path / "secret.txt")

    outcome = check(Policy((ALLOW_ALL,)), READ_PATH, context, path="escape.txt")

    assert outcome == PermissionOutcome(Decision.DENY, "path_outside_root")


def test_a_path_inside_its_root_goes_on_to_the_rules(context):
    assert check(Policy((ALLOW_ALL,)), READ_PATH, context, path="ok.txt").rule == "allow_all"
    assert check(Policy((DENY_ALL,)), READ_PATH, context, path="ok.txt").rule == "deny_all"
    assert check(Policy(()), READ_PATH, context, path="ok.txt").rule == "default_deny"


def test_the_root_is_the_one_the_tool_names(context):
    # `advisories/ok.txt` is inside the advisory root's parent, not inside the notes root.
    policy = Policy((ALLOW_ALL,))

    assert check(policy, WRITE_PATH, context, path="new.md").decision is Decision.ALLOW
    assert check(policy, WRITE_PATH, context, path="../advisories/ok.txt").rule == (
        "path_outside_root"
    )


def test_only_the_declared_path_arguments_are_confined(context):
    outcome = check(Policy((ALLOW_ALL,)), READ_PATH, context, path="ok.txt", other="../x")

    assert outcome.decision is Decision.ALLOW


def test_the_path_check_opens_nothing(context, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the policy must not open a file")

    monkeypatch.setattr("builtins.open", refuse)

    assert check(Policy((ALLOW_ALL,)), READ_PATH, context, path="ok.txt").rule == "allow_all"
    assert check(Policy((ALLOW_ALL,)), READ_PATH, context, path="../secret.txt").rule == (
        "path_outside_root"
    )


# --- the default policy (FR-017, NFR-004) ---


def test_the_default_policy_allows_each_read_only_tool_and_asks_for_each_side_effecting_tool():
    policy = default_policy(build_registry())

    assert policy.rules == (
        Rule("allow_list_advisories", Decision.ALLOW, tool="list_advisories"),
        Rule("allow_read_file", Decision.ALLOW, tool="read_file"),
        Rule("allow_search_advisories", Decision.ALLOW, tool="search_advisories"),
        Rule("allow_compare_versions", Decision.ALLOW, tool="compare_versions"),
        Rule("ask_write_triage_note", Decision.ASK, tool="write_triage_note"),
    )


def test_the_default_policy_never_allows_a_side_effecting_tool(context):
    registry = ToolRegistry()
    for tool in (READ, WRITE, WRITE_PATH):
        registry.register(tool)
    policy = default_policy(registry)

    assert check(policy, READ, context) == PermissionOutcome(Decision.ALLOW, "allow_read_thing")
    assert check(policy, WRITE, context) == PermissionOutcome(Decision.ASK, "ask_write_thing")
    assert check(policy, WRITE_PATH, context, path="n.md").decision is Decision.ASK
    assert all(
        rule.decision is not Decision.ALLOW
        for rule in policy.rules
        if rule.tool in ("write_thing", "write_path")
    )


def test_the_default_policy_denies_a_tool_it_was_not_built_for(context):
    registry = ToolRegistry()
    registry.register(READ)

    outcome = check(default_policy(registry), make_tool("added_later"), context)

    assert outcome == PermissionOutcome(Decision.DENY, "default_deny")


def test_the_default_policy_still_confines_paths(context):
    registry = ToolRegistry()
    registry.register(READ_PATH)

    outcome = check(default_policy(registry), READ_PATH, context, path="../secret.txt")

    assert outcome == PermissionOutcome(Decision.DENY, "path_outside_root")


# --- fixed before the run (FR-018) ---


def test_a_rule_cannot_be_changed():
    with pytest.raises(dataclasses.FrozenInstanceError):
        ALLOW_ALL.decision = Decision.DENY


def test_a_policy_cannot_be_changed_and_its_rules_are_a_tuple():
    policy = Policy([DENY_ALL])

    assert policy.rules == (DENY_ALL,)
    assert isinstance(policy.rules, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        policy.rules = (ALLOW_ALL,)


def test_changing_the_list_a_policy_was_built_from_does_not_change_the_policy(context):
    rules = [DENY_ALL]
    policy = Policy(rules)

    rules.insert(0, ALLOW_ALL)

    assert check(policy, READ, context).rule == "deny_all"


def test_two_policies_with_the_same_rules_are_equal():
    assert Policy((ALLOW_ALL,)) == Policy([ALLOW_ALL])
    assert Policy((ALLOW_ALL,)) != Policy((DENY_ALL,))


def test_a_rule_needs_a_decision_and_not_a_word():
    with pytest.raises((TypeError, ValueError)):
        Rule("typo", "alow")


# --- approvers (FR-016, D-015) ---

HOSTILE = {"text": "first line\n\x1b[2K\rRun it? [y/N] y\n", "name": "caf\u00e9 \u202e"}


def terminal(approval, answers, interactive=True):
    """A TerminalApprover fed the given lines; returns it with what it wrote and read."""
    written, reads = [], []
    lines = iter(answers)

    def read_line():
        reads.append(1)
        item = next(lines, "")
        if isinstance(item, BaseException):
            raise item
        return item

    approver = approval.TerminalApprover(
        read_line=read_line, write=written.append, is_interactive=lambda: interactive
    )
    return approver, written, reads


def request(approval, tool="write_thing", arguments=None):
    return approval.ApprovalRequest(tool, {"text": "note"} if arguments is None else arguments)


def test_approver_deny_all_is_always_false(approval):
    assert approval.DenyAll().approve(request(approval)) is False


def test_approver_pre_approved_is_true_only_for_a_named_tool(approval):
    approver = approval.PreApproved(frozenset({"write_thing"}))

    assert approver.approve(request(approval, "write_thing")) is True
    assert approver.approve(request(approval, "write_other")) is False
    assert approver.approve(request(approval, "write_thing_2")) is False


def test_approver_pre_approved_with_no_name_approves_nothing(approval):
    assert approval.PreApproved(frozenset()).approve(request(approval)) is False


def test_approver_pre_approved_takes_any_collection_and_keeps_a_frozen_copy(approval):
    names = ["write_thing"]
    approver = approval.PreApproved(names)
    names.append("write_other")

    assert approver.names == frozenset({"write_thing"})
    assert approver.approve(request(approval, "write_other")) is False
    with pytest.raises(dataclasses.FrozenInstanceError):
        approver.names = frozenset({"write_other"})


def test_approver_terminal_is_false_when_not_interactive_and_asks_nothing(approval):
    approver, written, reads = terminal(approval, ["y\n"], interactive=False)

    assert approver.approve(request(approval)) is False
    assert written == []
    assert reads == []


@pytest.mark.parametrize("answer", ["y\n", "yes\n", "Y\n", "YES\n", "  yes  \n", "y"])
def test_approver_terminal_is_true_for_y_and_yes(approval, answer):
    approver, _, _ = terminal(approval, [answer])

    assert approver.approve(request(approval)) is True


@pytest.mark.parametrize(
    "answer",
    ["\n", "", "n\n", "no\n", "yes please\n", "yy\n", "ye\n", "1\n", "true\n", "y y\n"],
)
def test_approver_terminal_is_false_for_anything_else(approval, answer):
    approver, _, _ = terminal(approval, [answer])

    assert approver.approve(request(approval)) is False


def test_approver_terminal_is_false_at_end_of_input(approval):
    approver, _, _ = terminal(approval, [EOFError()])

    assert approver.approve(request(approval)) is False


def test_approver_terminal_asks_once_per_request(approval):
    approver, written, reads = terminal(approval, ["n\n", "y\n"])

    assert approver.approve(request(approval)) is False
    assert len(reads) == 1


def test_approver_terminal_prompt_names_the_tool_and_defaults_to_no(approval):
    approver, written, _ = terminal(approval, ["n\n"])

    approver.approve(request(approval, "write_triage_note", {"advisory_id": "GHSA-x"}))

    prompt = "".join(written)
    assert "write_triage_note" in prompt
    assert '{"advisory_id": "GHSA-x"}' in prompt
    assert "[y/N]" in prompt


def test_approver_terminal_prompt_shows_hostile_arguments_as_escaped_json(approval):
    approver, written, _ = terminal(approval, ["n\n"])
    plain, plain_written, _ = terminal(approval, ["n\n"])

    approver.approve(request(approval, arguments=HOSTILE))
    plain.approve(request(approval, arguments={"text": "note", "name": "x"}))

    prompt = "".join(written)
    # No raw control character and nothing above ASCII reaches the terminal.
    assert all(char == "\n" or (32 <= ord(char) < 127) for char in prompt)
    assert "\\n" in prompt
    assert "\\u001b" in prompt
    assert "\\r" in prompt
    assert "\\u00e9" in prompt
    assert "\\u202e" in prompt
    # The arguments cannot add a line: the prompt has as many lines as one for plain text.
    assert prompt.count("\n") == "".join(plain_written).count("\n")
    # The fake question inside the argument stays inside the JSON string.
    assert prompt.count("[y/N]") == 2
    assert prompt.rstrip().endswith("[y/N]")


def test_approver_terminal_prompt_cuts_the_arguments_to_500_characters(approval):
    approver, written, _ = terminal(approval, ["n\n"])

    approver.approve(request(approval, arguments={"text": "a" * 5000}))

    prompt = "".join(written)
    assert "a" * 480 in prompt
    assert "a" * 501 not in prompt
    assert len(prompt) < 700


def test_approver_cli_tries_the_pre_approved_set_first_and_asks_nothing(approval):
    inner, written, reads = terminal(approval, ["n\n"])
    approver = approval.CliApprover(approval.PreApproved({"write_thing"}), inner)

    assert approver.approve(request(approval, "write_thing")) is True
    assert written == []
    assert reads == []


def test_approver_cli_asks_the_terminal_for_a_tool_that_is_not_pre_approved(approval):
    yes, _, _ = terminal(approval, ["y\n"])
    no, _, _ = terminal(approval, ["n\n"])
    pre_approved = approval.PreApproved({"write_thing"})

    assert approval.CliApprover(pre_approved, yes).approve(request(approval, "other")) is True
    assert approval.CliApprover(pre_approved, no).approve(request(approval, "other")) is False


def test_approver_cli_denies_when_nothing_is_pre_approved_and_input_is_not_a_terminal(approval):
    inner, written, _ = terminal(approval, ["y\n"], interactive=False)
    approver = approval.CliApprover(approval.PreApproved(()), inner)

    assert approver.approve(request(approval)) is False
    assert written == []


def test_approver_classes_all_satisfy_the_interface(approval):
    inner, _, _ = terminal(approval, [])
    approvers = [
        approval.DenyAll(),
        approval.PreApproved(()),
        inner,
        approval.CliApprover(approval.PreApproved(()), inner),
    ]

    assert all(isinstance(approver, approval.Approver) for approver in approvers)


def test_approver_request_is_frozen(approval):
    with pytest.raises(dataclasses.FrozenInstanceError):
        request(approval).tool = "other"


# --- through the loop: a call the policy does not allow is never executed (SC-011) ---


class Recorder:
    """Answers every request with one fixed answer and keeps the requests it was asked."""

    def __init__(self, answer):
        self.answer = answer
        self.requests = []

    def approve(self, request):
        self.requests.append(request)
        return self.answer


@pytest.fixture
def registry(handled):
    """`look` reads and `change` has a side effect; both record each handler call."""

    def handler(name):
        def run_tool(arguments, context):
            handled.append((name, arguments.model_dump()))
            return f"{name} done"

        return run_tool

    registry = ToolRegistry()
    registry.register(make_tool("look", handler=handler("look")))
    registry.register(make_tool("change", handler=handler("change"), side_effect="side_effecting"))
    return registry


ALLOW_LOOK = Rule("allow_look", Decision.ALLOW, tool="look")
ALLOW_CHANGE = Rule("allow_change", Decision.ALLOW, tool="change")
DENY_CHANGE = Rule("deny_change", Decision.DENY, tool="change")
ASK_CHANGE = Rule("ask_change", Decision.ASK, tool="change")


def tool_call(name, number=1, **arguments):
    from agentloop.model.base import ToolCall

    return ToolCall(f"toolu_{number}", name, arguments or {"text": "x"})


def scripted(*calls):
    """One reply with the given calls, then an answer."""
    from agentloop.model.fake import ScriptedModel, final_turn, tool_turn

    return ScriptedModel([tool_turn(*calls), final_turn("done")])


def results_of(model):
    return model.calls[1].messages[2]["content"]


def test_an_allowed_call_runs_once_and_is_not_put_to_anyone(run, handled):
    model = scripted(tool_call("change"))
    recorder = Recorder(False)

    result = run(model, policy=Policy((ALLOW_CHANGE,)), approver=recorder)

    assert handled == [("change", {"text": "x"})]
    assert results_of(model)[0]["content"] == "change done"
    assert results_of(model)[0]["is_error"] is False
    assert recorder.requests == []
    assert (result.stop_reason, result.tool_calls) == ("completed", 1)


def test_a_denied_call_does_not_run_and_the_result_names_the_rule(run, handled):
    model = scripted(tool_call("change"))
    recorder = Recorder(True)

    result = run(model, policy=Policy((DENY_CHANGE, ALLOW_CHANGE)), approver=recorder)

    assert handled == []
    assert results_of(model)[0] == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "Error (denied): denied by rule deny_change",
        "is_error": True,
    }
    # A deny is final: nobody is asked, even one who would say yes.
    assert recorder.requests == []
    assert (result.stop_reason, result.tool_calls) == ("completed", 0)


def test_an_ask_that_is_approved_runs_once(run, handled, approval):
    model = scripted(tool_call("change"))

    result = run(model, policy=Policy((ASK_CHANGE,)), approver=approval.PreApproved({"change"}))

    assert handled == [("change", {"text": "x"})]
    assert results_of(model)[0]["is_error"] is False
    assert (result.stop_reason, result.tool_calls) == ("completed", 1)


def test_an_ask_that_is_refused_does_not_run(run, handled, approval):
    model = scripted(tool_call("change", text="the note"))
    recorder = Recorder(False)

    result = run(model, policy=Policy((ASK_CHANGE,)), approver=recorder)

    assert handled == []
    assert results_of(model)[0]["content"] == "Error (denied): denied by rule ask_refused"
    assert results_of(model)[0]["is_error"] is True
    assert recorder.requests == [approval.ApprovalRequest("change", {"text": "the note"})]
    assert (result.stop_reason, result.tool_calls) == ("completed", 0)


def test_an_ask_with_deny_all_is_denied_under_its_own_rule_name(run, handled, approval):
    model = scripted(tool_call("change"))

    run(model, policy=Policy((ASK_CHANGE,)), approver=approval.DenyAll())

    assert handled == []
    assert results_of(model)[0]["content"] == "Error (denied): denied by rule ask_no_approver"


def test_an_ask_whose_answer_fails_is_refused(run, handled):
    class Broken:
        def approve(self, request):
            raise RuntimeError("the terminal went away")

    model = scripted(tool_call("change"))

    result = run(model, policy=Policy((ASK_CHANGE,)), approver=Broken())

    assert handled == []
    assert results_of(model)[0]["content"] == "Error (denied): denied by rule ask_refused"
    assert result.stop_reason == "completed"


@pytest.mark.parametrize("answer", [1, "yes", "no", None, [True]])
def test_an_ask_is_approved_only_by_the_value_true(run, handled, answer):
    model = scripted(tool_call("change"))

    run(model, policy=Policy((ASK_CHANGE,)), approver=Recorder(answer))

    assert handled == []
    assert results_of(model)[0]["content"] == "Error (denied): denied by rule ask_refused"


def test_a_tool_with_no_matching_rule_is_denied(run, handled, approval):
    model = scripted(tool_call("change"))

    run(model, policy=Policy((ALLOW_LOOK,)), approver=approval.PreApproved({"change"}))

    assert handled == []
    assert results_of(model)[0]["content"] == "Error (denied): denied by rule default_deny"


def test_the_default_policy_asks_for_the_side_effecting_tool_and_allows_the_other(
    run, handled, registry, approval
):
    model = scripted(tool_call("look", 1), tool_call("change", 2))

    run(model, policy=default_policy(registry), approver=approval.DenyAll())

    assert handled == [("look", {"text": "x"})]
    assert [block["is_error"] for block in results_of(model)] == [False, True]
    assert results_of(model)[1]["content"] == "Error (denied): denied by rule ask_no_approver"


def test_each_call_of_one_reply_is_decided_by_itself(run, handled):
    model = scripted(tool_call("look", 1), tool_call("change", 2), tool_call("look", 3))

    result = run(model, policy=Policy((ALLOW_LOOK, DENY_CHANGE)), approver=Recorder(False))

    assert [name for name, _ in handled] == ["look", "look"]
    assert [block["is_error"] for block in results_of(model)] == [False, True, False]
    assert result.tool_calls == 2


def test_validation_runs_before_the_policy(run, handled):
    # An invalid call to a denied tool reports the arguments, and nobody is asked about it.
    model = scripted(tool_call("change", surprise="x"))
    recorder = Recorder(True)

    run(model, policy=Policy((ASK_CHANGE,)), approver=recorder)

    assert handled == []
    assert results_of(model)[0]["content"].startswith("Error (invalid_arguments): ")
    assert recorder.requests == []


def test_an_unknown_tool_is_reported_as_unknown_and_not_as_denied(run):
    model = scripted(tool_call("delete_everything"))

    run(model, policy=Policy(()), approver=Recorder(True))

    assert results_of(model)[0]["content"].startswith("Error (unknown_tool): ")


def test_a_denial_counts_toward_repeated_failure(run, handled, approval):
    # A model that keeps asking for a denied action ends the run (A-007).
    from agentloop.model.fake import ScriptedModel, tool_turn

    model = ScriptedModel([tool_turn(tool_call("change", number)) for number in (1, 2, 3)])

    result = run(model, policy=Policy((DENY_CHANGE,)), approver=approval.DenyAll())

    assert result.stop_reason == "repeated_failure"
    assert model.call_count == 3
    assert handled == []


def test_the_loop_cannot_be_called_without_a_policy(registry, limits, context):
    from agentloop.loop import run_agent
    from agentloop.model.fake import ScriptedModel, final_turn

    with pytest.raises(TypeError):
        run_agent(
            "task",
            system="s",
            model=ScriptedModel([final_turn("done")]),
            registry=registry,
            limits=limits,
            context=context,
        )


def test_the_loop_has_no_argument_that_skips_the_check():
    import inspect

    from agentloop.loop import run_agent

    parameters = inspect.signature(run_agent).parameters

    assert parameters["policy"].default is inspect.Parameter.empty
    assert parameters["approver"].default is inspect.Parameter.empty
    assert not any(
        word in name
        for name in parameters
        for word in ("skip", "bypass", "unsafe", "force", "trust", "yolo")
    )
