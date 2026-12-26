"""SC-017: the four notes of spec 002 exist, and each holds the four headings once."""

from pathlib import Path

import pytest

NOTES = Path(__file__).resolve().parents[2] / "notes"
NAMES = (
    "agent-registry",
    "agent-loop",
    "agent-permissions",
    "agent-scenarios",
)
HEADINGS = (
    "## Result",
    "## What went wrong",
    "## How it was found",
    "## What the fix changed",
)


@pytest.mark.parametrize("name", NAMES)
def test_the_note_exists_and_holds_each_heading_once(name: str) -> None:
    path = NOTES / f"{name}.md"
    assert path.is_file(), f"{name}.md is missing"

    lines = path.read_text(encoding="utf-8").splitlines()
    for heading in HEADINGS:
        assert lines.count(heading) == 1, f"{name}.md: {heading!r}"
