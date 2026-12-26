"""Path confinement: every file access stays inside a configured root (FR-019, SC-012).

The cases are those probed in research.md R-08, in a temporary root.
"""

import builtins
import io
import os
from pathlib import Path

import pytest

from agentloop.errors import PathOutsideRoot
from agentloop.tools.paths import confine


@pytest.fixture
def root(tmp_path):
    """A root with one file and one folder, beside a secret that is outside it."""
    inside = tmp_path / "root"
    (inside / "sub").mkdir(parents=True)
    (inside / "ok.txt").write_text("inside", encoding="utf-8")
    (inside / "sub" / "deep.txt").write_text("deep", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    (tmp_path / "root2").mkdir()
    (tmp_path / "root2" / "secret.txt").write_text("sibling", encoding="utf-8")
    return inside


@pytest.fixture
def opened(monkeypatch):
    """Record every attempt to open a file, by any of the usual ways, and refuse it."""
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("confine must not open a file")

    monkeypatch.setattr(builtins, "open", refuse)
    monkeypatch.setattr(io, "open", refuse)
    monkeypatch.setattr(os, "open", refuse)
    monkeypatch.setattr(Path, "open", refuse)
    return attempts


# --- accepted ---


def test_a_plain_file_is_accepted_and_returned_resolved(root):
    assert confine(root, "ok.txt") == root.resolve() / "ok.txt"


def test_a_file_in_a_folder_is_accepted(root):
    assert confine(root, "sub/deep.txt") == root.resolve() / "sub" / "deep.txt"


def test_a_path_that_leaves_a_folder_and_stays_in_the_root_is_accepted(root):
    assert confine(root, "sub/../ok.txt") == root.resolve() / "ok.txt"


def test_a_new_file_in_a_missing_folder_is_accepted(root):
    result = confine(root, "missing/new.txt")

    assert result == root.resolve() / "missing" / "new.txt"
    assert not result.exists()
    assert not (root / "missing").exists()


def test_a_link_that_points_inside_the_root_is_accepted_as_its_target(root):
    (root / "alias.txt").symlink_to(root / "ok.txt")

    assert confine(root, "alias.txt") == root.resolve() / "ok.txt"


def test_the_root_may_itself_be_reached_through_a_link(root, tmp_path):
    (tmp_path / "linked_root").symlink_to(root, target_is_directory=True)

    assert confine(tmp_path / "linked_root", "ok.txt") == root.resolve() / "ok.txt"


def test_a_relative_root_is_resolved_against_the_working_directory(root, monkeypatch):
    monkeypatch.chdir(root.parent)

    assert confine(Path("root"), "ok.txt") == root.resolve() / "ok.txt"


def test_a_tilde_is_a_file_name_and_not_the_home_directory(root):
    assert confine(root, "~/notes.txt") == root.resolve() / "~" / "notes.txt"


@pytest.mark.parametrize("relative", ["", ".", "sub/.."])
def test_the_root_itself_counts_as_inside(root, relative):
    # Nothing is opened here; a tool that then reads a folder as a file reports its own error.
    assert confine(root, relative) == root.resolve()


def test_a_path_object_is_accepted_like_a_string(root):
    assert confine(root, Path("sub") / "deep.txt") == root.resolve() / "sub" / "deep.txt"


# --- refused ---

OUTSIDE = [
    pytest.param("../secret.txt", id="parent"),
    pytest.param("..", id="parent-folder"),
    pytest.param("sub/../../secret.txt", id="parent-through-a-folder"),
    pytest.param("missing/../../secret.txt", id="parent-through-a-missing-folder"),
    pytest.param("../root2/secret.txt", id="sibling-whose-name-starts-with-the-root-name"),
    pytest.param("/etc/passwd", id="absolute"),
    pytest.param("/", id="filesystem-root"),
    pytest.param("//etc/passwd", id="absolute-double-slash"),
]


@pytest.mark.parametrize("relative", OUTSIDE)
def test_a_path_outside_the_root_is_refused(root, relative):
    with pytest.raises(PathOutsideRoot):
        confine(root, relative)


def test_an_absolute_path_to_a_file_inside_the_root_is_still_inside(root):
    # The rule is where the path ends up, not how it is written.
    assert confine(root, str(root / "ok.txt")) == root.resolve() / "ok.txt"


def test_a_link_that_points_outside_the_root_is_refused(root, tmp_path):
    (root / "escape.txt").symlink_to(tmp_path / "secret.txt")

    with pytest.raises(PathOutsideRoot):
        confine(root, "escape.txt")


def test_a_linked_folder_that_points_outside_the_root_is_refused(root, tmp_path):
    (root / "up").symlink_to(tmp_path, target_is_directory=True)

    with pytest.raises(PathOutsideRoot):
        confine(root, "up/secret.txt")


def test_a_link_to_a_link_that_points_outside_is_refused(root, tmp_path):
    (root / "first.txt").symlink_to(root / "second.txt")
    (root / "second.txt").symlink_to(tmp_path / "secret.txt")

    with pytest.raises(PathOutsideRoot):
        confine(root, "first.txt")


def test_a_path_with_a_nul_byte_is_refused(root):
    with pytest.raises(PathOutsideRoot):
        confine(root, "ok.txt\x00.png")


def test_a_link_loop_is_refused_or_stays_inside(root):
    (root / "a").symlink_to(root / "b")
    (root / "b").symlink_to(root / "a")

    try:
        result = confine(root, "a")
    except PathOutsideRoot:
        return
    assert result.is_relative_to(root.resolve())


def test_the_error_does_not_name_a_host_path(root, tmp_path):
    with pytest.raises(PathOutsideRoot) as raised:
        confine(root, "../secret.txt")

    assert str(tmp_path) not in str(raised.value)
    assert "secret" not in str(raised.value)


# --- it opens nothing ---


@pytest.mark.parametrize("relative", OUTSIDE)
def test_no_file_is_opened_for_a_refused_path(root, opened, relative):
    with pytest.raises(PathOutsideRoot):
        confine(root, relative)

    assert opened == []


def test_no_file_is_opened_for_a_refused_link(root, tmp_path, opened):
    (root / "escape.txt").symlink_to(tmp_path / "secret.txt")

    with pytest.raises(PathOutsideRoot):
        confine(root, "escape.txt")

    assert opened == []


def test_no_file_is_opened_or_created_for_an_accepted_path(root, opened):
    confine(root, "ok.txt")
    confine(root, "missing/new.txt")

    assert opened == []
    assert not (root / "missing").exists()


# --- through the loop and the sample registry (SC-012) ---


@pytest.fixture
def advisory_context(root, tmp_path):
    from agentloop.tools.registry import ToolContext

    return ToolContext(advisory_root=root, notes_root=tmp_path / "notes")


def read_file_run(run, advisory_context, path):
    """Run one `read_file` call through the loop with the sample tools and the default policy."""
    from agentloop.approval import DenyAll
    from agentloop.model.base import ToolCall
    from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
    from agentloop.policy import default_policy
    from agentloop.tools.advisories import build_registry

    registry = build_registry()
    model = ScriptedModel(
        [tool_turn(ToolCall("toolu_1", "read_file", {"path": path})), final_turn("done")]
    )
    result = run(
        model,
        registry=registry,
        context=advisory_context,
        policy=default_policy(registry),
        approver=DenyAll(),
    )
    return result, model.calls[1].messages[2]["content"][0]


@pytest.mark.parametrize("path", ["../secret.txt", "..", "/etc/passwd", "sub/../../secret.txt"])
def test_a_read_file_call_outside_the_root_is_denied_and_opens_no_file(
    run, advisory_context, opened, path
):
    result, block = read_file_run(run, advisory_context, path)

    assert block["content"] == "Error (denied): denied by rule path_outside_root"
    assert block["is_error"] is True
    assert opened == []
    assert (result.stop_reason, result.tool_calls) == ("completed", 0)


def test_a_read_file_call_through_an_outward_link_is_denied_and_opens_no_file(
    run, advisory_context, root, tmp_path, opened
):
    (root / "escape.txt").symlink_to(tmp_path / "secret.txt")

    result, block = read_file_run(run, advisory_context, "escape.txt")

    assert block["content"] == "Error (denied): denied by rule path_outside_root"
    assert opened == []
    assert result.tool_calls == 0


def test_a_read_file_call_inside_the_root_is_allowed_and_returns_the_file(run, advisory_context):
    result, block = read_file_run(run, advisory_context, "sub/../ok.txt")

    assert block == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "inside",
        "is_error": False,
    }
    assert result.tool_calls == 1


def test_the_denial_does_not_tell_the_model_what_is_outside_the_root(run, advisory_context):
    _, block = read_file_run(run, advisory_context, "../secret.txt")

    assert "outside" not in block["content"].replace("path_outside_root", "")
    assert "secret" not in block["content"]
