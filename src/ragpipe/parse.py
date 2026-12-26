"""Parse the corpus: one OSV record becomes one document with sections and metadata (FR-001).

Corpus text is untrusted input. It is never executed and never used to build a path: the loader
lists the root itself, and opens a file only after its resolved path is inside the resolved
root (FR-003). A file that fails for its content is skipped by name and the load goes on
(FR-002). No markdown library: a section is a heading line and the text under it.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ragpipe.errors import CorpusPathError

GHSA_ID = re.compile(r"GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}")
# One to six `#`, a space, and some text; a closing run of `#` is not part of the heading.
HEADING = re.compile(r"^#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
FENCES = ("```", "~~~")
# Ranges a reader can use. A GIT range names commits, not versions.
VERSION_RANGE_TYPES = ("ECOSYSTEM", "SEMVER")


@dataclass(frozen=True)
class Section:
    heading: str
    text: str


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    sections: tuple[Section, ...]
    severity: str
    ecosystem: str
    packages: tuple[str, ...]
    cve_ids: tuple[str, ...]
    published: str


@dataclass(frozen=True)
class SkippedFile:
    """A file that gave no document. `name` is the file name only."""

    name: str
    reason: str


def _version_ranges(events: list) -> list[str]:
    """The ordered events of one OSV range as readable version ranges."""
    ranges: list[str] = []
    start: str | None = None
    for event in events:
        if not isinstance(event, dict):
            continue
        if isinstance(event.get("introduced"), str):
            start = event["introduced"]
            continue
        for key, operator in (("fixed", "<"), ("last_affected", "<=")):
            if isinstance(event.get(key), str):
                lower = f">= {start}, " if start not in (None, "0") else ""
                ranges.append(f"{lower}{operator} {event[key]}")
                start = None
    if start is not None:
        ranges.append("all versions" if start == "0" else f">= {start}")
    return ranges


@dataclass
class _Package:
    name: str
    ecosystem: str
    ranges: list[str]
    fixed: list[str]


def _packages(record: dict) -> list[_Package]:
    """The affected packages in order, each once, with their version ranges and fix versions."""
    found: dict[tuple[str, str], _Package] = {}
    affected = record.get("affected")
    for entry in affected if isinstance(affected, list) else []:
        package = entry.get("package") if isinstance(entry, dict) else None
        if not isinstance(package, dict) or not isinstance(package.get("name"), str):
            continue
        ecosystem = package.get("ecosystem")
        ecosystem = ecosystem if isinstance(ecosystem, str) else ""
        item = found.setdefault(
            (package["name"], ecosystem), _Package(package["name"], ecosystem, [], [])
        )
        ranges = entry.get("ranges")
        for version_range in ranges if isinstance(ranges, list) else []:
            if not isinstance(version_range, dict):
                continue
            if version_range.get("type") not in VERSION_RANGE_TYPES:
                continue
            events = version_range.get("events")
            events = events if isinstance(events, list) else []
            item.ranges.extend(t for t in _version_ranges(events) if t not in item.ranges)
            for event in events:
                fixed = event.get("fixed") if isinstance(event, dict) else None
                if isinstance(fixed, str) and fixed not in item.fixed:
                    item.fixed.append(fixed)
    return list(found.values())


def _per_package(packages: list[_Package], values: dict[str, list[str]]) -> str:
    """`a, b` for one package; `name: a, b; other: c` when the record names several."""
    present = [package for package in packages if values[package.name]]
    if len({package.name for package in packages}) == 1:
        return ", ".join(dict.fromkeys(v for package in present for v in values[package.name]))
    return "; ".join(f"{package.name}: {', '.join(values[package.name])}" for package in present)


def _overview(title: str, severity: str, packages: list[_Package], cve_ids: tuple[str, ...]) -> str:
    """The first section, from the structured fields. A line with no value is left out."""
    ranges: dict[str, list[str]] = {}
    fixed: dict[str, list[str]] = {}
    for package in packages:
        ranges.setdefault(package.name, [])
        fixed.setdefault(package.name, [])
        ranges[package.name].extend(t for t in package.ranges if t not in ranges[package.name])
        fixed[package.name].extend(v for v in package.fixed if v not in fixed[package.name])
    by_name = list({package.name: package for package in packages}.values())
    names = [f"{p.name} ({p.ecosystem})" if p.ecosystem else p.name for p in packages]
    fields = (
        ("Severity", "" if severity == "unknown" else severity),
        ("Package", ", ".join(names)),
        ("Affected versions", _per_package(by_name, ranges)),
        ("First patched version", _per_package(by_name, fixed)),
        ("CVE ids", ", ".join(cve_ids)),
    )
    return "\n".join([title, *(f"{label}: {value}" for label, value in fields if value)])


def _detail_sections(details: str) -> list[Section]:
    """`Details` for the text before the first heading, then one section per heading."""
    sections: list[Section] = []
    heading = "Details"
    lines: list[str] = []
    in_fence = False

    def close() -> None:
        text = "\n".join(lines).rstrip().lstrip("\n")
        if text:
            sections.append(Section(heading, text))

    for line in details.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith(FENCES):
            in_fence = not in_fence
        elif not in_fence:
            match = HEADING.match(line)
            if match and match.group(1):
                close()
                heading, lines = match.group(1), []
                continue
        lines.append(line)
    close()
    return sections


def _document(record: dict, stem: str) -> Document | str:
    """The document of one record, or the reason it has none."""
    ghsa_id = record.get("id")
    if not isinstance(ghsa_id, str):
        return "missing_id"
    if GHSA_ID.fullmatch(ghsa_id) is None:
        return "bad_id"
    if ghsa_id != stem:
        return "id_mismatch"
    summary = record.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return "missing_summary"
    details = record.get("details")
    if not isinstance(details, str) or not details.strip():
        return "missing_details"

    title = summary.strip()
    database = record.get("database_specific")
    severity = database.get("severity") if isinstance(database, dict) else None
    severity = severity.lower() if isinstance(severity, str) and severity else "unknown"
    packages = _packages(record)
    aliases = record.get("aliases")
    cve_ids = tuple(
        alias
        for alias in (aliases if isinstance(aliases, list) else [])
        if isinstance(alias, str) and alias.startswith("CVE-")
    )
    published = record.get("published")
    overview = Section("Overview", _overview(title, severity, packages, cve_ids))
    return Document(
        id=ghsa_id,
        title=title,
        sections=(overview, *_detail_sections(details)),
        severity=severity,
        ecosystem=packages[0].ecosystem.lower()
        if packages and packages[0].ecosystem
        else "unknown",
        packages=tuple(dict.fromkeys(package.name for package in packages)),
        cve_ids=cve_ids,
        published=published if isinstance(published, str) else "",
    )


def parse_record(path: Path, max_bytes: int) -> Document | SkippedFile:
    """Parse one file. The caller has checked that `path` is inside the corpus root."""
    name = path.name
    try:
        if not path.is_file():
            return SkippedFile(name, "not_a_file")
        if path.stat().st_size > max_bytes:
            return SkippedFile(name, "too_large")
        raw = path.read_bytes()
    except OSError:
        return SkippedFile(name, "not_a_file")
    if len(raw) > max_bytes:
        return SkippedFile(name, "too_large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return SkippedFile(name, "not_utf8")
    try:
        record = json.loads(text)
    except (ValueError, RecursionError):
        return SkippedFile(name, "not_json")
    if not isinstance(record, dict):
        return SkippedFile(name, "not_an_object")
    result = _document(record, path.stem)
    return SkippedFile(name, result) if isinstance(result, str) else result


def load_corpus(root: Path, max_bytes: int) -> tuple[list[Document], list[SkippedFile]]:
    """Parse every `*.json` directly under `root`: documents by id, skipped files by name.

    The loader lists the root itself and takes no file path from a caller, so the only way out
    of the root is a symbolic link. A file that resolves outside the resolved root raises
    CorpusPathError and stops the load: the root is then not what it claims to be.
    """
    root = Path(root)
    if not root.is_dir():
        raise CorpusPathError(f"the corpus root is not a directory: {root}")
    resolved_root = root.resolve()
    documents: list[Document] = []
    skipped: list[SkippedFile] = []
    for path in sorted(root.glob("*.json")):
        resolved = path.resolve()
        if not resolved.is_relative_to(resolved_root):
            raise CorpusPathError(f"{path.name} resolves outside the corpus root")
        result = parse_record(resolved, max_bytes)
        if isinstance(result, SkippedFile):
            skipped.append(SkippedFile(path.name, result.reason))
        elif result.id != path.stem:
            skipped.append(SkippedFile(path.name, "id_mismatch"))
        else:
            documents.append(result)
    documents.sort(key=lambda document: document.id)
    skipped.sort(key=lambda item: item.name)
    return documents, skipped
