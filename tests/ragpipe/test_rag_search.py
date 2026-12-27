"""Search by meaning: a fixed order, a filter, a bad question refused early (FR-012 to FR-014)."""

import dataclasses
import math
from pathlib import Path

import pytest

from ragpipe.chunk import Chunk, chunk_document
from ragpipe.embed import FakeEmbedder
from ragpipe.errors import InvalidFilterError, InvalidQuestionError, InvalidVectorError
from ragpipe.parse import load_corpus
from ragpipe.search import Hit, check_question, search
from ragpipe.store import VectorIndex


class CountingEmbedder(FakeEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.queries: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return super().embed_query(text)


def make(n: int, text: str, severity: str = "high", ecosystem: str = "npm") -> Chunk:
    """A chunk whose embedding text is the words `title`, `heading` and those of `text`."""
    return Chunk(
        id=f"GHSA-test-0000-{n:04d}#0-{n:08x}",
        doc_id=f"GHSA-test-0000-{n:04d}",
        position=0,
        section="heading",
        text=text,
        title="title",
        severity=severity,
        ecosystem=ecosystem,
        cve_ids=(),
        published="2026-01-01T00:00:00Z",
    )


HAND = [
    make(1, "alpha"),  # counts 1, 1, 1 -> 1 / sqrt(3)
    make(2, "alpha alpha"),  # counts 1, 1, 2 -> 2 / sqrt(6)
    make(3, "beta", severity="low"),  # no alpha -> 0
    make(4, "alpha beta", ecosystem="pypi"),  # -> 1 / sqrt(4)
    make(5, "alpha alpha alpha", severity="low", ecosystem="pypi"),  # -> 3 / sqrt(11)
]
EXPECTED = [
    (HAND[4].id, 3 / math.sqrt(11)),
    (HAND[1].id, 2 / math.sqrt(6)),
    (HAND[0].id, 1 / math.sqrt(3)),
    (HAND[3].id, 0.5),
    (HAND[2].id, 0.0),
]


@pytest.fixture
def embedder() -> CountingEmbedder:
    return CountingEmbedder()


@pytest.fixture
def hand(tmp_path: Path, embedder) -> VectorIndex:
    index = VectorIndex.create(tmp_path / "hand.db", embedder, "section", 800, 100)
    index.sync(HAND, FakeEmbedder())  # the counting embedder sees questions only
    yield index
    index.close()


@pytest.fixture
def corpus_index(tmp_path: Path, corpus_dir: Path, embedder) -> VectorIndex:
    documents, _ = load_corpus(corpus_dir, 1_000_000)
    chunks = [c for d in documents for c in chunk_document(d, "section", 200, 20)]
    index = VectorIndex.create(tmp_path / "corpus.db", embedder, "section", 200, 20)
    index.sync(chunks, FakeEmbedder())
    yield index
    index.close()


def test_the_four_words_of_the_hand_made_chunks_fall_in_four_buckets(embedder):
    vector = embedder.embed_query("title heading alpha beta")
    assert sum(1 for value in vector if value) == 4


def test_the_order_and_the_scores_are_the_hand_computed_cosines(hand, embedder):
    hits = search(hand, embedder, "alpha", 5)
    assert all(isinstance(hit, Hit) for hit in hits)
    assert [hit.chunk.id for hit in hits] == [key for key, _ in EXPECTED]
    for hit, (_, cosine) in zip(hits, EXPECTED, strict=True):
        assert hit.score == pytest.approx(cosine, abs=1e-6)
        assert hit.rerank_score is None
    assert hits[0].chunk == HAND[4]


def test_k_cuts_the_list_from_the_top(hand, embedder):
    for k in (1, 2, 4):
        hits = search(hand, embedder, "alpha", k)
        assert [hit.chunk.id for hit in hits] == [key for key, _ in EXPECTED[:k]]
    assert len(search(hand, embedder, "alpha", 50)) == 5


def test_the_same_question_gives_the_same_result_twice(corpus_index, embedder):
    first = search(corpus_index, embedder, "which release fixes the yaml loader", 20)
    second = search(corpus_index, embedder, "which release fixes the yaml loader", 20)
    assert first == second and len(first) == 20
    scores = [hit.score for hit in first]
    assert scores == sorted(scores, reverse=True)


def test_equal_scores_are_ordered_by_chunk_id(tmp_path, embedder):
    same = [make(n, "the same words") for n in (7, 2, 9, 4)] + [make(1, "other text entirely")]
    with VectorIndex.create(tmp_path / "ties.db", embedder, "section", 800, 100) as index:
        index.sync(same, embedder)
        hits = search(index, embedder, "same words", 5)
    assert [hit.chunk.id for hit in hits[:4]] == sorted(c.id for c in same[:4])
    assert len({hit.score for hit in hits[:4]}) == 1
    assert hits[4].chunk.id == same[4].id


def test_the_order_is_score_descending_then_chunk_id(corpus_index, embedder):
    hits = search(corpus_index, embedder, "a crafted request reaches the proxy", 30)
    assert [(-hit.score, hit.chunk.id) for hit in hits] == sorted(
        (-hit.score, hit.chunk.id) for hit in hits
    )


@pytest.mark.parametrize(
    ("filter", "expected"),
    [
        ({"severity": "low"}, [5, 3]),
        ({"severity": "high"}, [2, 1, 4]),
        ({"ecosystem": "pypi"}, [5, 4]),
        ({"ecosystem": "npm"}, [2, 1, 3]),
        ({"doc_id": "GHSA-test-0000-0004"}, [4]),
        ({"severity": "low", "ecosystem": "pypi"}, [5]),
        ({"severity": "high", "ecosystem": "npm"}, [2, 1]),
        ({"severity": "low", "ecosystem": "npm", "doc_id": "GHSA-test-0000-0003"}, [3]),
        ({"severity": "high", "doc_id": "GHSA-test-0000-0003"}, []),
        ({"severity": "critical"}, []),
        ({"ecosystem": "PyPI"}, []),
        ({}, [5, 2, 1, 4, 3]),
        (None, [5, 2, 1, 4, 3]),
    ],
)
def test_the_filter_keeps_only_matching_chunks_in_the_same_order(hand, embedder, filter, expected):
    hits = search(hand, embedder, "alpha", 5, filter)
    assert [int(hit.chunk.doc_id[-4:]) for hit in hits] == expected


def test_an_unknown_filter_field_is_refused(hand, embedder):
    with pytest.raises(InvalidFilterError):
        search(hand, embedder, "alpha", 5, {"title": "t"})


def test_an_empty_index_gives_no_hits(tmp_path, embedder):
    with VectorIndex.create(tmp_path / "empty.db", embedder, "section", 800, 100) as index:
        assert search(index, embedder, "alpha", 5) == []
        assert search(index, embedder, "alpha", 5, {"severity": "high"}) == []


@pytest.mark.parametrize("question", ["", " ", "\n\t  ", "\u00a0\u2003"])
def test_a_blank_question_is_refused_before_it_is_embedded(hand, embedder, question):
    with pytest.raises(InvalidQuestionError) as caught:
        search(hand, embedder, question, 5)
    assert embedder.queries == []
    assert str(caught.value) == "the question is blank"


def test_a_question_over_the_limit_is_refused_before_it_is_embedded(hand, embedder):
    long_question = "alpha " * 200  # 1,200 characters
    with pytest.raises(InvalidQuestionError) as caught:
        search(hand, embedder, long_question, 5)
    assert embedder.queries == []
    assert "alpha" not in str(caught.value)
    assert "1,000" in str(caught.value) or "1000" in str(caught.value)


def test_the_limit_is_the_one_that_is_given(hand, embedder):
    with pytest.raises(InvalidQuestionError):
        search(hand, embedder, "alpha beta gamma", 5, max_question_chars=10)
    assert embedder.queries == []
    assert len(search(hand, embedder, "alpha beta", 5, max_question_chars=10)) == 5
    assert len(search(hand, embedder, "a" * 1000, 5)) == 5
    with pytest.raises(InvalidQuestionError):
        search(hand, embedder, "a" * 1001, 5)


def test_a_question_that_is_not_text_is_refused(hand, embedder):
    for question in (None, 5, b"alpha", ["alpha"]):
        with pytest.raises(InvalidQuestionError):
            search(hand, embedder, question, 5)
    assert embedder.queries == []


def test_the_question_is_embedded_once_without_its_outer_spaces(hand, embedder):
    hits = search(hand, embedder, "  alpha\n", 5)
    assert embedder.queries == ["alpha"]
    assert [hit.chunk.id for hit in hits] == [key for key, _ in EXPECTED]


def test_check_question_returns_the_stripped_question():
    assert check_question("  what is fixed?  ", 100) == "what is fixed?"
    with pytest.raises(InvalidQuestionError):
        check_question("   ", 100)


def test_a_question_with_no_word_has_no_vector(hand, embedder):
    """The fake embedder gives a zero vector for `?!`; the index refuses it."""
    with pytest.raises(InvalidVectorError):
        search(hand, embedder, "?!", 5)


def test_sql_text_in_the_question_is_only_a_question(hand, embedder):
    before = hand.count()
    hits = search(hand, embedder, "alpha'; DROP TABLE chunks; --", 5)
    assert hand.count() == before and len(hits) == 5


def test_a_hit_is_a_frozen_record(hand, embedder):
    hit = search(hand, embedder, "alpha", 1)[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        hit.score = 2.0
    assert dataclasses.replace(hit, rerank_score=1.5).rerank_score == 1.5
