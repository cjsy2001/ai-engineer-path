"""The committed harder question set against the committed corpus (T029, FR-026).

One of the two tests that read the real corpus. No model, no index and no search is used.
"""

from collections import Counter
from pathlib import Path

import pytest

from ragpipe.config import RagSettings
from ragpipe.parse import load_corpus
from ragpipe.testsets import KINDS, WIDELY_KNOWN_IDS, documents_holding, load_question_set

REPO = Path(__file__).resolve().parents[2]
QUESTIONS_FILE = REPO / "data" / "rag_questions.jsonl"


@pytest.fixture(scope="module")
def documents():
    found, skipped = load_corpus(REPO / "data" / "corpus" / "osv", RagSettings().max_file_bytes)
    assert skipped == []
    return found


@pytest.fixture(scope="module")
def rows(documents):
    return load_question_set(QUESTIONS_FILE, documents)


def test_the_committed_set_loads_with_the_real_minimums(rows):
    assert len(rows) >= 30
    counts = Counter(row.kind for row in rows)
    assert set(counts) == set(KINDS)
    assert min(counts.values()) >= 6


def test_memory_tempting_rows_ask_about_the_widely_known_advisories(rows):
    asked_about = {row.doc_id for row in rows if row.kind == "memory_tempting"}
    assert asked_about <= set(WIDELY_KNOWN_IDS)
    assert len(asked_about) >= 6


def test_what_a_near_miss_row_asks_about_is_in_no_document_of_the_corpus(rows, documents):
    """Analysis finding M1: the loader checks `asked` against one document; this checks all."""
    held = {
        row.id: documents_holding(row.asked, documents)
        for row in rows
        if row.kind == "near_miss" and documents_holding(row.asked, documents)
    }
    assert held == {}


def test_an_answerable_row_has_a_short_answer_text(rows):
    """A reply is correct when it holds the answer text, so the text is a value, not a sentence."""
    long = [row.id for row in rows if row.kind == "answerable" and len(row.answer_text) > 40]
    assert long == []
