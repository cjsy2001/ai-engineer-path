"""SC-015, SC-017: the five notes of spec 003 and the hand-over note exist with their headings."""

from pathlib import Path

import pytest

NOTES = Path(__file__).resolve().parents[2] / "notes"
NOTE_HEADINGS = (
    "## Result",
    "## What went wrong",
    "## How it was found",
    "## What the fix changed",
)
HANDOVER_HEADINGS = (
    "## What to carry over",
    "## Settings that worked",
    "## What did not work",
    "## Open points for the lab",
)
CASES = (
    ("rag-parse-chunk", NOTE_HEADINGS),
    ("rag-index", NOTE_HEADINGS),
    ("rag-search-rerank", NOTE_HEADINGS),
    ("rag-answers", NOTE_HEADINGS),
    ("rag-measures", NOTE_HEADINGS),
    ("rag-handover", HANDOVER_HEADINGS),
)


@pytest.mark.parametrize(("name", "headings"), CASES, ids=[name for name, _ in CASES])
def test_the_note_exists_and_holds_each_heading_once(name: str, headings: tuple[str, ...]) -> None:
    path = NOTES / f"{name}.md"
    assert path.is_file(), f"{name}.md is missing"

    lines = path.read_text(encoding="utf-8").splitlines()
    for heading in headings:
        assert lines.count(heading) == 1, f"{name}.md: {heading!r}"
