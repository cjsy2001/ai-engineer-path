"""SC-012: six notes exist, and each holds the four headings."""

from pathlib import Path

import pytest

NOTES = Path(__file__).resolve().parent.parent / "notes"
NAMES = (
    "service",
    "tokens",
    "context-window",
    "embeddings",
    "hallucination",
    "prompt-comparison",
)
HEADINGS = (
    "## Result",
    "## What went wrong",
    "## How it was found",
    "## What the fix changed",
)


@pytest.mark.parametrize("name", NAMES)
def test_the_note_exists_and_holds_each_heading_once(name: str) -> None:
    lines = (NOTES / f"{name}.md").read_text(encoding="utf-8").splitlines()

    for heading in HEADINGS:
        assert lines.count(heading) == 1, f"{name}.md: {heading!r}"
