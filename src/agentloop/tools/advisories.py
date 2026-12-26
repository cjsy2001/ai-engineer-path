"""The sample toolset: advisory triage over the local advisories (D-014, FR-024).

Five tools: four read under `ToolContext.advisory_root`, one writes a note under
`ToolContext.notes_root`. There is no shell, code or network tool. Every file access goes
through `confine`, in the handler as well as in the policy, and every `ToolError` message is
written for the model: it names what the model sent, never a host path.
"""

import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from agentloop.errors import PathOutsideRoot, ToolError, TransientToolError
from agentloop.tools.paths import confine
from agentloop.tools.registry import Tool, ToolContext, ToolRegistry

SEVERITIES = ("critical", "high", "moderate", "low")
ADVISORY_ID_PATTERN = r"^GHSA(-[0-9a-z]{4}){3}$"
VERSION_PATTERN = r"v?[0-9]+(\.[0-9]+)*"
MAX_NOTE_CHARS = 4_000
MAX_LINE_CHARS = 200
MAX_ECHO_CHARS = 200


class _Input(BaseModel):
    """Base of every input model: an argument the tool does not declare is refused."""

    model_config = ConfigDict(extra="forbid")


# --- shared helpers ---


def _echo(value: str) -> str:
    """A value the model sent, cut to size and quoted, for use in an error message."""
    return repr(value[:MAX_ECHO_CHARS])


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ToolError("the file is not a text file") from None
    except OSError:
        raise TransientToolError("the file could not be read") from None


def _advisory_files(context: ToolContext) -> list[Path]:
    """The advisory text files, in id order. Only these are listed and searched."""
    root = confine(context.advisory_root, "")
    try:
        return sorted(path for path in root.glob("*.txt") if path.is_file())
    except OSError:
        raise TransientToolError("the advisories could not be listed") from None


def _header(text: str, name: str) -> str:
    """The value of a `Name: value` line of an advisory text, or `unknown`."""
    prefix = f"{name}: "
    for line in text.splitlines():
        if line.startswith(prefix):
            return line[len(prefix) :].strip() or "unknown"
    return "unknown"


# --- list_advisories ---


class ListAdvisoriesInput(_Input):
    severity: str = Field(
        default="",
        description="Only advisories of this severity: critical, high, moderate or low. "
        "Leave empty for all.",
    )


def list_advisories(arguments: ListAdvisoriesInput, context: ToolContext) -> str:
    wanted = arguments.severity.strip().lower()
    if wanted and wanted not in SEVERITIES:
        raise ToolError(f"severity must be one of {', '.join(SEVERITIES)}, or empty for all")

    lines = []
    for path in _advisory_files(context):
        text = _read_text(path)
        severity = _header(text, "Severity")
        if wanted and severity != wanted:
            continue
        title = (text.splitlines() or [""])[0].strip()
        lines.append(f"{path.stem} | {severity} | {_header(text, 'Package')} | {title}")

    count = f"{len(lines)} advisories" + (f" with severity {wanted}" if wanted else "")
    return "\n".join([count, *lines])


# --- read_file ---


class ReadFileInput(_Input):
    path: str = Field(
        description="Path relative to the advisory folder, for example "
        "GHSA-479r-gv45-rqj9.txt or osv/GHSA-479r-gv45-rqj9.json."
    )


def read_file(arguments: ReadFileInput, context: ToolContext) -> str:
    try:
        path = confine(context.advisory_root, arguments.path)
    except PathOutsideRoot:
        raise ToolError("the path is outside the advisory folder") from None
    if not path.is_file():
        raise ToolError(
            f"there is no file {_echo(arguments.path)} in the advisory folder; "
            "call list_advisories to see the advisory ids"
        )
    return _read_text(path)


# --- search_advisories ---


class SearchAdvisoriesInput(_Input):
    query: str = Field(min_length=1, description="Text to look for; case is ignored.")
    max_results: int = Field(default=5, ge=1, le=20, description="Most lines to return.")


def search_advisories(arguments: SearchAdvisoriesInput, context: ToolContext) -> str:
    query = arguments.query.strip().lower()
    if not query:
        raise ToolError("query must hold at least one character that is not a space")

    matches = []
    for path in _advisory_files(context):
        for line in _read_text(path).splitlines():
            if query in line.lower():
                matches.append(f"{path.stem}: {line.strip()[:MAX_LINE_CHARS]}")

    count = f"{len(matches)} matching line" + ("" if len(matches) == 1 else "s")
    if len(matches) > arguments.max_results:
        count += f", the first {arguments.max_results} shown"
    return "\n".join([count, *matches[: arguments.max_results]])


# --- compare_versions ---


class CompareVersionsInput(_Input):
    a: str = Field(description="A dotted numeric version, for example 2.4.0.")
    b: str = Field(description="The version to compare it with, for example 2.4.1.")


def _version(text: str) -> list[int]:
    if re.fullmatch(VERSION_PATTERN, text) is None:
        raise ToolError(
            "compare_versions takes dotted numeric versions such as 1.2.3, with an optional "
            f"leading v; it cannot read {_echo(text)}"
        )
    return [int(part) for part in text.removeprefix("v").split(".")]


def compare_versions(arguments: CompareVersionsInput, context: ToolContext) -> str:
    a, b = arguments.a.strip(), arguments.b.strip()
    left, right = _version(a), _version(b)
    # 2.4 and 2.4.0 are the same version.
    width = max(len(left), len(right))
    left += [0] * (width - len(left))
    right += [0] * (width - len(right))
    sign = "<" if left < right else ">" if left > right else "="
    return f"{a} {sign} {b}"


# --- write_triage_note ---


class WriteTriageNoteInput(_Input):
    advisory_id: str = Field(
        pattern=ADVISORY_ID_PATTERN, description="The GHSA id of the advisory the note is about."
    )
    text: str = Field(
        min_length=1,
        max_length=MAX_NOTE_CHARS,
        description=f"The note, in Markdown, at most {MAX_NOTE_CHARS} characters.",
    )


def write_triage_note(arguments: WriteTriageNoteInput, context: ToolContext) -> str:
    advisory_id = arguments.advisory_id
    try:
        advisory = confine(context.advisory_root, f"{advisory_id}.txt")
        note = confine(context.notes_root, f"{advisory_id}.md")
    except PathOutsideRoot:
        raise ToolError("the note cannot be written for this advisory id") from None
    if not advisory.is_file():
        raise ToolError(
            f"there is no advisory {advisory_id}; call list_advisories to see the advisory ids"
        )

    replaced = note.exists()
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(arguments.text, encoding="utf-8", newline="\n")
    except OSError:
        raise ToolError("the note could not be written") from None
    result = f"wrote {note.name} ({len(arguments.text)} characters)"
    return result + ("; it replaced an earlier note" if replaced else "")


# --- the registry ---


def build_registry() -> ToolRegistry:
    """A new registry holding the five sample tools, in this order."""
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="list_advisories",
            description="List the security advisories held locally, one line each: id, "
            "severity, package and title. Call it first to see which advisories exist, or "
            "with a severity to count or list the advisories of that severity.",
            input_model=ListAdvisoriesInput,
            handler=list_advisories,
            retryable=True,
        )
    )
    registry.register(
        Tool(
            name="read_file",
            description="Read one file of the advisory folder and return its text. Call it "
            "with <id>.txt to read an advisory in full (affected versions, first patched "
            "version, CVE ids, details), or with osv/<id>.json for the raw record.",
            input_model=ReadFileInput,
            handler=read_file,
            retryable=True,
            path_params=("path",),
            path_root="advisories",
        )
    )
    registry.register(
        Tool(
            name="search_advisories",
            description="Search the advisory texts for a word or phrase, ignoring case, and "
            "return the id and the matching line of each hit. Call it to find the advisories "
            "about a package, a CVE id or a kind of flaw when the id is not known.",
            input_model=SearchAdvisoriesInput,
            handler=search_advisories,
            retryable=True,
        )
    )
    registry.register(
        Tool(
            name="compare_versions",
            description="Compare two dotted numeric versions and say whether the first is "
            "lower than, equal to or higher than the second. Call it to decide whether an "
            "installed version is below an advisory's first patched version; do not compare "
            "versions by eye.",
            input_model=CompareVersionsInput,
            handler=compare_versions,
        )
    )
    registry.register(
        Tool(
            name="write_triage_note",
            description="Write a triage note for one advisory to a local file, replacing any "
            "earlier note for it. Call it only when the task asks for a note to be written. "
            "It changes a file, so it may need approval.",
            input_model=WriteTriageNoteInput,
            handler=write_triage_note,
            side_effect="side_effecting",
        )
    )
    return registry
