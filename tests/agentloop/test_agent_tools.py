"""The five sample tools, against a small advisory root in tmp_path (FR-019, FR-024)."""

import json

import pytest
from pydantic import ValidationError

from agentloop.errors import ToolError
from agentloop.tools.advisories import build_registry
from agentloop.tools.registry import ToolContext

ALPHA = "GHSA-cccc-ffff-gggg"
BRAVO = "GHSA-hhhh-jjjj-mmmm"
CHARLIE = "GHSA-pppp-qqqq-rrrr"
UNKNOWN = "GHSA-xxxx-xxxx-xxxx"


def advisory_text(title, severity, package, affected, patched, body):
    lines = [title, "", f"Severity: {severity}", f"Package: {package}"]
    lines.append(f"Affected versions: {affected}")
    if patched:
        lines.append(f"First patched version: {patched}")
    return "\n".join([*lines, "", body, ""])


@pytest.fixture
def context(tmp_path):
    """Three advisories in the format of data/advisories/, one OSV record, and a secret outside."""
    root = tmp_path / "advisories"
    (root / "osv").mkdir(parents=True)
    (root / f"{ALPHA}.txt").write_text(
        advisory_text(
            "ExampleServer: path traversal in the static file handler",
            "high",
            "example-server (npm)",
            "< 2.4.1",
            "2.4.1",
            "### Impact\n\nA remote attacker can read files outside the web root.",
        ),
        encoding="utf-8",
    )
    (root / f"{BRAVO}.txt").write_text(
        advisory_text(
            "examplelib leaks memory in its JSON Parser",
            "low",
            "examplelib (PyPI)",
            ">= 1.0.0, < 1.2.0",
            "1.2.0",
            "### Impact\n\nA long-running parser leaks objects.\nThe web root is not involved.",
        ),
        encoding="utf-8",
    )
    (root / f"{CHARLIE}.txt").write_text(
        advisory_text(
            "bad-crate was removed for malicious code",
            "high",
            "bad-crate (crates.io)",
            "all versions",
            None,
            "The build script sent data from the build machine.",
        ),
        encoding="utf-8",
    )
    (root / "osv" / f"{ALPHA}.json").write_text(
        json.dumps({"id": ALPHA, "aliases": ["CVE-2026-0001"]}), encoding="utf-8"
    )
    (root / "README.md").write_text("not an advisory", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the root", encoding="utf-8")
    return ToolContext(advisory_root=root, notes_root=tmp_path / "notes")


@pytest.fixture
def call(context):
    """Call a tool the way the loop will: strict validation of the arguments, then the handler."""
    registry = build_registry()

    def run(name, **arguments):
        tool = registry.get(name)
        return tool.handler(tool.input_model.model_validate(arguments, strict=True), context)

    return run


# --- the registry ---


def test_build_registry_registers_exactly_the_five_tools_in_plan_order():
    assert build_registry().names() == (
        "list_advisories",
        "read_file",
        "search_advisories",
        "compare_versions",
        "write_triage_note",
    )


def test_one_tool_is_side_effecting_and_it_is_the_note_writer():
    registry = build_registry()
    side_effecting = [
        name for name in registry.names() if registry.get(name).side_effect == "side_effecting"
    ]

    assert side_effecting == ["write_triage_note"]
    assert registry.get("write_triage_note").retryable is False


def test_the_file_reading_tools_are_retryable_and_compare_versions_is_not():
    registry = build_registry()
    retryable = {name: registry.get(name).retryable for name in registry.names()}

    assert retryable == {
        "list_advisories": True,
        "read_file": True,
        "search_advisories": True,
        "compare_versions": False,
        "write_triage_note": False,
    }


def test_read_file_declares_its_path_argument_and_root():
    tool = build_registry().get("read_file")

    assert tool.path_params == ("path",)
    assert tool.path_root == "advisories"


def test_no_tool_is_named_for_a_shell_code_or_network_action():
    words = (
        "shell bash exec run command eval python script code http fetch url request download curl"
    )
    for name in build_registry().names():
        assert not any(word in name for word in words.split()), name


def test_every_description_says_when_to_call_the_tool():
    for definition in build_registry().definitions():
        assert len(definition["description"]) >= 40, definition["name"]
        assert definition["input_schema"]["additionalProperties"] is False


def test_each_call_gets_a_new_registry_that_is_not_frozen():
    first = build_registry()
    first.freeze()

    assert build_registry().frozen is False


# --- list_advisories ---


def test_list_advisories_gives_one_line_per_advisory_text_file(call):
    lines = call("list_advisories").splitlines()

    assert lines[0] == "3 advisories"
    assert lines[1:] == [
        f"{ALPHA} | high | example-server (npm) | ExampleServer: path traversal in the static "
        "file handler",
        f"{BRAVO} | low | examplelib (PyPI) | examplelib leaks memory in its JSON Parser",
        f"{CHARLIE} | high | bad-crate (crates.io) | bad-crate was removed for malicious code",
    ]


@pytest.mark.parametrize("severity", ["high", "HIGH", " High "])
def test_list_advisories_filters_by_severity_whatever_the_case(call, severity):
    lines = call("list_advisories", severity=severity).splitlines()

    assert lines[0] == "2 advisories with severity high"
    assert [line.split(" | ")[0] for line in lines[1:]] == [ALPHA, CHARLIE]


def test_list_advisories_with_a_severity_nothing_has_says_so(call):
    assert call("list_advisories", severity="critical") == "0 advisories with severity critical"


def test_list_advisories_refuses_a_severity_that_is_not_a_level(call):
    with pytest.raises(ToolError, match="critical, high, moderate, low"):
        call("list_advisories", severity="urgent")


# --- read_file ---


def test_read_file_returns_an_advisory_text(call, context):
    text = call("read_file", path=f"{ALPHA}.txt")

    assert text == (context.advisory_root / f"{ALPHA}.txt").read_text(encoding="utf-8")
    assert "First patched version: 2.4.1" in text


def test_read_file_returns_an_osv_record(call):
    assert json.loads(call("read_file", path=f"osv/{ALPHA}.json"))["id"] == ALPHA


def test_read_file_for_a_missing_file_is_a_tool_error_that_names_no_host_path(call, tmp_path):
    with pytest.raises(ToolError) as raised:
        call("read_file", path=f"{UNKNOWN}.txt")

    assert f"{UNKNOWN}.txt" in raised.value.message
    assert "list_advisories" in raised.value.message
    assert str(tmp_path) not in raised.value.message


def test_read_file_for_a_folder_is_a_tool_error(call):
    with pytest.raises(ToolError):
        call("read_file", path="osv")


@pytest.mark.parametrize("path", ["../secret.txt", "/etc/passwd", "osv/../../secret.txt"])
def test_read_file_refuses_a_path_outside_the_root_even_without_the_policy(call, tmp_path, path):
    # The policy refuses it first; the handler confines the path again before it opens anything.
    with pytest.raises(ToolError) as raised:
        call("read_file", path=path)

    assert "outside" in raised.value.message
    assert str(tmp_path) not in raised.value.message


def test_read_file_refuses_a_link_that_points_outside_the_root(call, context, tmp_path):
    (context.advisory_root / "escape.txt").symlink_to(tmp_path / "secret.txt")

    with pytest.raises(ToolError, match="outside"):
        call("read_file", path="escape.txt")


def test_read_file_for_a_file_that_is_not_text_is_a_tool_error(call, context):
    (context.advisory_root / "blob.bin").write_bytes(b"\xff\xfe\x00\x81")

    with pytest.raises(ToolError, match="text"):
        call("read_file", path="blob.bin")


# --- search_advisories ---


def test_search_advisories_returns_the_id_and_the_matching_line(call):
    assert call("search_advisories", query="memory").splitlines() == [
        "1 matching line",
        f"{BRAVO}: examplelib leaks memory in its JSON Parser",
    ]


def test_search_advisories_ignores_case_and_searches_every_advisory(call):
    lines = call("search_advisories", query="WEB ROOT").splitlines()

    assert lines[0] == "2 matching lines"
    assert lines[1] == f"{ALPHA}: A remote attacker can read files outside the web root."
    assert lines[2] == f"{BRAVO}: The web root is not involved."


def test_search_advisories_finds_a_package_name(call):
    assert f"{CHARLIE}: Package: bad-crate (crates.io)" in call(
        "search_advisories", query="bad-crate (crates.io)"
    )


def test_search_advisories_with_no_hit_says_so_and_is_not_an_error(call):
    assert call("search_advisories", query="kubernetes") == "0 matching lines"


def test_search_advisories_stops_at_max_results_and_says_how_many_there_were(call):
    lines = call("search_advisories", query="severity", max_results=2).splitlines()

    assert lines[0] == "3 matching lines, the first 2 shown"
    assert len(lines) == 3


def test_search_advisories_defaults_to_five_results(call):
    lines = call("search_advisories", query="e").splitlines()

    assert len(lines) == 6
    assert lines[0].endswith("the first 5 shown")


def test_search_advisories_does_not_search_the_osv_records_or_other_files(call):
    assert call("search_advisories", query="CVE-2026-0001") == "0 matching lines"
    assert call("search_advisories", query="not an advisory") == "0 matching lines"


@pytest.mark.parametrize("arguments", [{"query": ""}, {"query": "x", "max_results": 0}])
def test_search_advisories_refuses_an_empty_query_and_a_zero_limit(call, arguments):
    with pytest.raises(ValidationError):
        call("search_advisories", **arguments)


def test_search_advisories_refuses_a_blank_query(call):
    with pytest.raises(ToolError):
        call("search_advisories", query="   ")


# --- compare_versions ---


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("2.4.0", "2.4.1", "2.4.0 < 2.4.1"),
        ("2.4.1", "2.4.1", "2.4.1 = 2.4.1"),
        ("2.4.2", "2.4.1", "2.4.2 > 2.4.1"),
        ("1.9.0", "1.10.0", "1.9.0 < 1.10.0"),
        ("v2.4.0", "2.4.1", "v2.4.0 < 2.4.1"),
        ("2.4", "v2.4.0", "2.4 = v2.4.0"),
        ("10", "9.9.9", "10 > 9.9.9"),
        (" 1.0.7 ", "1.0.6", "1.0.7 > 1.0.6"),
    ],
)
def test_compare_versions_compares_dotted_numbers(call, a, b, expected):
    assert call("compare_versions", a=a, b=b) == expected


@pytest.mark.parametrize(
    "bad", ["1.2.0-rc1", "latest", "", "1..2", "1.2.", "v", "1.2 || 2.0", "< 1.9.1", "١.٢"]
)
def test_compare_versions_refuses_any_other_format(call, bad):
    with pytest.raises(ToolError, match="dotted numeric"):
        call("compare_versions", a=bad, b="1.0.0")
    with pytest.raises(ToolError, match="dotted numeric"):
        call("compare_versions", a="1.0.0", b=bad)


# --- write_triage_note ---


def test_write_triage_note_writes_the_note_under_the_notes_root(call, context):
    result = call("write_triage_note", advisory_id=ALPHA, text="Upgrade to 2.4.1.\n")

    note = context.notes_root / f"{ALPHA}.md"
    assert note.read_text(encoding="utf-8") == "Upgrade to 2.4.1.\n"
    assert f"{ALPHA}.md" in result
    assert str(context.notes_root) not in result
    assert [path.name for path in context.notes_root.iterdir()] == [f"{ALPHA}.md"]


def test_write_triage_note_replaces_an_earlier_note_and_says_so(call, context):
    call("write_triage_note", advisory_id=ALPHA, text="first")

    result = call("write_triage_note", advisory_id=ALPHA, text="second")

    assert (context.notes_root / f"{ALPHA}.md").read_text(encoding="utf-8") == "second"
    assert "replaced" in result


def test_write_triage_note_refuses_an_id_with_no_advisory_file(call, context):
    with pytest.raises(ToolError, match=UNKNOWN):
        call("write_triage_note", advisory_id=UNKNOWN, text="note")

    assert not context.notes_root.exists()


def test_write_triage_note_does_not_write_into_the_advisory_root(call, context):
    before = sorted(path.name for path in context.advisory_root.rglob("*"))

    call("write_triage_note", advisory_id=ALPHA, text="note")

    assert sorted(path.name for path in context.advisory_root.rglob("*")) == before


@pytest.mark.parametrize(
    "advisory_id",
    ["../escape", f"{ALPHA}/../x", f"{ALPHA}.txt", "ghsa-cccc-ffff-gggg", "CVE-2026-0001", ""],
)
def test_write_triage_note_refuses_an_id_that_is_not_a_ghsa_id(call, context, advisory_id):
    with pytest.raises(ValidationError):
        call("write_triage_note", advisory_id=advisory_id, text="note")

    assert not context.notes_root.exists()


def test_write_triage_note_takes_4000_characters_and_refuses_4001(call, context):
    call("write_triage_note", advisory_id=ALPHA, text="x" * 4000)

    with pytest.raises(ValidationError):
        call("write_triage_note", advisory_id=BRAVO, text="x" * 4001)

    assert not (context.notes_root / f"{BRAVO}.md").exists()


def test_write_triage_note_refuses_an_empty_text(call):
    with pytest.raises(ValidationError):
        call("write_triage_note", advisory_id=ALPHA, text="")


# --- every tool ---


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("list_advisories", {"severity": "high", "limit": 1}),
        ("read_file", {"path": "x.txt", "encoding": "latin-1"}),
        ("search_advisories", {"query": "x", "max_results": "2"}),
        ("compare_versions", {"a": "1.0", "b": 2}),
        ("write_triage_note", {"advisory_id": ALPHA, "text": "x", "overwrite": True}),
    ],
)
def test_an_extra_or_wrongly_typed_argument_is_refused_by_the_input_model(call, name, arguments):
    with pytest.raises(ValidationError):
        call(name, **arguments)


def test_the_tools_work_on_the_real_advisories():
    registry = build_registry()
    context = ToolContext()

    listing = registry.get("list_advisories").handler(
        registry.get("list_advisories").input_model(), context
    )

    assert listing.splitlines()[0] == "24 advisories"
    assert "GHSA-479r-gv45-rqj9 | moderate | github.com/l3montree-dev/devguard (Go) | " in listing
