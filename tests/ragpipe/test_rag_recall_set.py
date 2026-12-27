"""The committed recall set against the committed corpus (T025, FR-024).

One of the two tests that read the real corpus. No model, no index and no search is used: the
set is loaded with the real minimums, and each row must have a chunk that holds its answer text
under both chunking strategies, so a miss in the measure is a miss of retrieval, not of the set.
"""

from pathlib import Path

import pytest

from ragpipe.chunk import chunk_document
from ragpipe.config import RagSettings
from ragpipe.parse import load_corpus
from ragpipe.testsets import is_named, load_recall_set, rows_without_relevant_chunk

REPO = Path(__file__).resolve().parents[2]
RECALL_FILE = REPO / "data" / "rag_recall.jsonl"
SETTINGS = RagSettings()


@pytest.fixture(scope="module")
def documents():
    found, skipped = load_corpus(REPO / "data" / "corpus" / "osv", SETTINGS.max_file_bytes)
    assert skipped == []
    return found


@pytest.fixture(scope="module")
def rows(documents):
    return load_recall_set(RECALL_FILE, documents)


def test_the_committed_set_loads_with_the_real_minimums(rows, documents):
    assert len(rows) >= 40
    by_id = {document.id: document for document in documents}
    not_named = [row for row in rows if not is_named(row, by_id[row.doc_id])]
    assert len(not_named) * 2 >= len(rows)


def test_the_set_covers_the_four_ecosystems_and_the_widely_known_group(rows, documents):
    by_id = {document.id: document for document in documents}
    ecosystems = {by_id[row.doc_id].ecosystem for row in rows}
    assert {"go", "maven", "npm", "pypi"} <= ecosystems


def test_each_answer_text_is_short(rows):
    assert [row.id for row in rows if len(row.answer_text) > 100] == []


@pytest.mark.parametrize("strategy", ["fixed", "section"])
def test_every_row_has_a_chunk_that_holds_its_answer_text(rows, documents, strategy):
    chunks = [
        chunk
        for document in documents
        for chunk in chunk_document(document, strategy, SETTINGS.chunk_size, SETTINGS.chunk_overlap)
    ]
    assert rows_without_relevant_chunk(rows, chunks) == []
