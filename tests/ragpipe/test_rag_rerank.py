"""Reranking: a second model behind one interface, never a new chunk, never a hidden failure
(FR-016, FR-017; SC-007)."""

import math
import subprocess
import sys
from pathlib import Path

import pytest

from ragpipe.chunk import Chunk, chunk_document, embedding_text
from ragpipe.errors import InvalidQuestionError, RagError, RerankError
from ragpipe.parse import load_corpus
from ragpipe.pipeline import retrieve
from ragpipe.rerank import FakeReranker, Reranker, rerank
from ragpipe.search import Hit, search
from ragpipe.store import VectorIndex


def make(n: int, text: str) -> Chunk:
    return Chunk(
        id=f"GHSA-test-0000-{n:04d}#0-{n:08x}",
        doc_id=f"GHSA-test-0000-{n:04d}",
        position=0,
        section="details",
        text=text,
        title="advisory",
        severity="high",
        ecosystem="npm",
        cve_ids=(),
        published="2026-01-01T00:00:00Z",
    )


def hits_of(*texts: str) -> list[Hit]:
    """Hits in search order: the first has the highest search score."""
    return [Hit(make(n, text), 0.9 - n / 100) for n, text in enumerate(texts, start=1)]


def ids(hits: list[Hit]) -> list[int]:
    return [int(hit.chunk.doc_id[-4:]) for hit in hits]


QUESTION = "which proxy header is crafted"
CANDIDATES = hits_of(
    "nothing to see",  # 0 question words
    "a proxy",  # 1
    "a crafted header reaches the proxy",  # 3
    "which header",  # 2
    "the proxy header is crafted and which one",  # 5
    "crafted proxy header",  # 3
)


class Scripted:
    """A reranker that returns the scores it was given, and records what it was asked."""

    name = "scripted"

    def __init__(self, scores=None, error: Exception | None = None) -> None:
        self._scores = scores
        self._error = error
        self.asked: list[tuple[str, list[str]]] = []

    def scores(self, question: str, texts: list[str]) -> list[float]:
        self.asked.append((question, list(texts)))
        if self._error is not None:
            raise self._error
        return self._scores


# --- the fake ---------------------------------------------------------------------------------


def test_the_fake_reranker_counts_the_distinct_question_words_a_text_holds():
    fake = FakeReranker()
    assert isinstance(fake, Reranker)
    assert fake.name == "fake"
    assert fake.scores("proxy header proxy", ["a proxy", "PROXY header, header", "none", ""]) == [
        1.0,
        2.0,
        0.0,
        0.0,
    ]
    assert fake.scores("", ["a proxy"]) == [0.0]
    assert fake.scores("proxy", []) == []


# --- rerank -----------------------------------------------------------------------------------


def test_the_top_n_are_ordered_by_rerank_score():
    result = rerank(FakeReranker(), QUESTION, CANDIDATES, 3)
    assert ids(result) == [5, 3, 6]
    assert [hit.rerank_score for hit in result] == [5.0, 3.0, 3.0]


def test_equal_rerank_scores_are_ordered_by_chunk_id_not_by_search_order():
    reordered = [CANDIDATES[5], CANDIDATES[2], CANDIDATES[4]]
    assert ids(rerank(FakeReranker(), QUESTION, reordered, 3)) == [5, 3, 6]
    same = rerank(Scripted([1.0] * 6), QUESTION, list(reversed(CANDIDATES)), 6)
    assert ids(same) == [1, 2, 3, 4, 5, 6]


def test_the_result_is_a_subset_of_the_candidates_with_the_search_score_kept():
    result = rerank(FakeReranker(), QUESTION, CANDIDATES, 4)
    by_id = {hit.chunk.id: hit for hit in CANDIDATES}
    assert len(result) == 4 and len({hit.chunk.id for hit in result}) == 4
    for hit in result:
        assert hit.chunk is by_id[hit.chunk.id].chunk
        assert hit.score == by_id[hit.chunk.id].score
        assert hit.rerank_score is not None


def test_the_candidates_are_not_changed():
    before = list(CANDIDATES)
    rerank(FakeReranker(), QUESTION, CANDIDATES, 3)
    assert before == CANDIDATES and all(hit.rerank_score is None for hit in CANDIDATES)


def test_the_reranker_is_given_the_question_and_the_embedding_text_of_each_hit_once():
    scripted = Scripted([0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    result = rerank(scripted, QUESTION, CANDIDATES, 2)
    assert scripted.asked == [(QUESTION, [embedding_text(hit.chunk) for hit in CANDIDATES])]
    assert ids(result) == [6, 5]
    assert [hit.rerank_score for hit in result] == [0.6, 0.5]


def test_negative_scores_order_like_any_other():
    result = rerank(Scripted([-8.5, -0.5, -3.0, 2.0, -11.0, 0.0]), QUESTION, CANDIDATES, 6)
    assert ids(result) == [4, 6, 2, 3, 1, 5]


def test_no_reranker_keeps_the_search_order():
    result = rerank(None, QUESTION, CANDIDATES, 3)
    assert result == CANDIDATES[:3]
    assert all(hit.rerank_score is None for hit in result)
    assert rerank(None, QUESTION, CANDIDATES, 50) == CANDIDATES


def test_fewer_candidates_than_n_gives_them_all():
    result = rerank(FakeReranker(), QUESTION, CANDIDATES[:2], 5)
    assert ids(result) == [2, 1]
    assert [hit.rerank_score for hit in result] == [1.0, 0.0]


def test_no_candidates_gives_no_hits_and_asks_nothing():
    scripted = Scripted([])
    assert rerank(scripted, QUESTION, [], 5) == []
    assert scripted.asked == []
    assert rerank(None, QUESTION, [], 5) == []


@pytest.mark.parametrize("scores", [[1.0] * 5, [1.0] * 7, [], None, 3.5, "123456"])
def test_a_wrong_count_of_scores_is_a_rerank_error(scores):
    with pytest.raises(RerankError) as caught:
        rerank(Scripted(scores), QUESTION, CANDIDATES, 3)
    assert "crafted" not in str(caught.value)


@pytest.mark.parametrize(
    "bad", [float("nan"), float("inf"), float("-inf"), None, "0.5", [0.5], True]
)
def test_a_score_that_is_not_a_finite_number_is_a_rerank_error(bad):
    scores = [0.1, 0.2, bad, 0.4, 0.5, 0.6]
    with pytest.raises(RerankError):
        rerank(Scripted(scores), QUESTION, CANDIDATES, 3)


def test_a_reranker_that_raises_is_a_rerank_error_with_the_type_and_not_the_message():
    error = RuntimeError("model file missing: secret detail about crafted proxy header")
    with pytest.raises(RerankError) as caught:
        rerank(Scripted(error=error), QUESTION, CANDIDATES, 3)
    assert "RuntimeError" in str(caught.value)
    assert "secret detail" not in str(caught.value)
    assert caught.value.__cause__ is error
    assert issubclass(RerankError, RagError)


def test_whole_number_and_numpy_like_scores_are_taken_as_floats():
    class Floaty:
        def __init__(self, value):
            self.value = value

        def __float__(self):
            return self.value

    result = rerank(Scripted([3, 1, 2, 0, 5, 4]), QUESTION, CANDIDATES, 2)
    assert ids(result) == [5, 6] and all(isinstance(hit.rerank_score, float) for hit in result)
    result = rerank(Scripted(tuple(Floaty(float(n)) for n in range(6))), QUESTION, CANDIDATES, 1)
    assert ids(result) == [6] and result[0].rerank_score == 5.0


@pytest.mark.parametrize("n", [0, -1, 1.5, "3", None, True])
def test_n_must_be_a_count(n):
    with pytest.raises(ValueError):
        rerank(FakeReranker(), QUESTION, CANDIDATES, n)
    with pytest.raises(ValueError):
        rerank(None, QUESTION, CANDIDATES, n)


# --- retrieve ---------------------------------------------------------------------------------


@pytest.fixture
def index(tmp_path: Path, corpus_dir: Path, fake_embedder) -> VectorIndex:
    documents, _ = load_corpus(corpus_dir, 1_000_000)
    chunks = [c for d in documents for c in chunk_document(d, "section", 200, 20)]
    made = VectorIndex.create(tmp_path / "index" / "section.db", fake_embedder, "section", 200, 20)
    made.sync(chunks, fake_embedder)
    yield made
    made.close()


ASKED = "which release of the yaml loader fixes the code execution"


def test_retrieve_searches_k_and_keeps_the_n_best_by_rerank_score(
    rag_settings, index, fake_embedder
):
    settings = rag_settings.model_copy(update={"search_k": 12, "rerank_n": 4})
    candidates = search(index, fake_embedder, ASKED, 12)
    scripted = Scripted([float(n) for n in range(12)])
    result = retrieve(settings, index, fake_embedder, scripted, ASKED)
    assert len(scripted.asked) == 1 and len(scripted.asked[0][1]) == 12
    assert scripted.asked[0][1] == [embedding_text(hit.chunk) for hit in candidates]
    assert [hit.chunk.id for hit in result] == [hit.chunk.id for hit in reversed(candidates[-4:])]
    assert [hit.rerank_score for hit in result] == [11.0, 10.0, 9.0, 8.0]
    assert {hit.chunk.id for hit in result} <= {hit.chunk.id for hit in candidates}


def test_retrieve_with_the_fake_reranker_is_what_rerank_gives(rag_settings, index, fake_embedder):
    candidates = search(index, fake_embedder, ASKED, rag_settings.search_k)
    expected = rerank(FakeReranker(), ASKED, candidates, rag_settings.rerank_n)
    result = retrieve(rag_settings, index, fake_embedder, FakeReranker(), ASKED)
    assert result == expected and len(result) == 5
    assert retrieve(rag_settings, index, fake_embedder, FakeReranker(), ASKED) == result


def test_retrieve_without_a_reranker_is_the_top_n_of_the_search(rag_settings, index, fake_embedder):
    result = retrieve(rag_settings, index, fake_embedder, None, ASKED)
    assert result == search(index, fake_embedder, ASKED, 20)[:5]


def test_retrieve_passes_the_filter_to_the_search(rag_settings, index, fake_embedder):
    result = retrieve(
        rag_settings, index, fake_embedder, FakeReranker(), ASKED, {"ecosystem": "npm"}
    )
    assert result and all(hit.chunk.ecosystem == "npm" for hit in result)
    assert retrieve(rag_settings, index, fake_embedder, None, ASKED, {"severity": "none"}) == []


def test_retrieve_refuses_a_bad_question_before_anything_runs(rag_settings, index, fake_embedder):
    scripted = Scripted([])
    settings = rag_settings.model_copy(update={"max_question_chars": 20})
    for question in ("  ", ASKED):
        with pytest.raises(InvalidQuestionError):
            retrieve(settings, index, fake_embedder, scripted, question)
    assert scripted.asked == []


def test_the_reranker_gets_the_question_without_its_outer_spaces(
    rag_settings, index, fake_embedder
):
    scripted = Scripted([0.0] * 20)
    retrieve(rag_settings, index, fake_embedder, scripted, f"  {ASKED}\n")
    assert scripted.asked[0][0] == ASKED


def test_a_failing_reranker_stops_retrieve(rag_settings, index, fake_embedder):
    with pytest.raises(RerankError):
        retrieve(rag_settings, index, fake_embedder, Scripted(error=OSError("x")), ASKED)
    with pytest.raises(RerankError):
        retrieve(rag_settings, index, fake_embedder, Scripted([math.nan] * 20), ASKED)


# --- the real reranker stays out of an import -------------------------------------------------


def test_importing_rerank_does_not_import_fastembed():
    code = "import sys, ragpipe.rerank, ragpipe.pipeline; print('fastembed' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "False", done.stderr


def test_the_real_reranker_imports_fastembed_in_its_constructor(monkeypatch):
    """With the import blocked, the class is importable and only making one fails."""
    import builtins

    from ragpipe.rerank import FastembedReranker

    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name.startswith("fastembed"):
            raise ModuleNotFoundError(f"No module named {name!r}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(ModuleNotFoundError):
        FastembedReranker("Xenova/ms-marco-MiniLM-L-6-v2")


def test_the_real_reranker_wraps_the_cross_encoder(monkeypatch):
    """A stand-in for `fastembed.rerank.cross_encoder`: the name and the call are passed on."""
    import types

    from ragpipe.rerank import FastembedReranker

    made = []

    class TextCrossEncoder:
        def __init__(self, model_name):
            made.append(model_name)

        def rerank(self, query, documents, **kwargs):
            made.append((query, list(documents)))
            return iter([0.25, -1.5])

    for name in ("fastembed", "fastembed.rerank", "fastembed.rerank.cross_encoder"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["fastembed.rerank.cross_encoder"].TextCrossEncoder = TextCrossEncoder

    reranker = FastembedReranker("some/model")
    assert isinstance(reranker, Reranker) and reranker.name == "some/model"
    assert reranker.scores("q", ["a", "b"]) == [0.25, -1.5]
    assert made == ["some/model", ("q", ["a", "b"])]
