"""The retrieval measure (T026, FR-025): exercises/rag_recall.py on the fixture corpus.

Everything here runs with the fakes and an index under tmp_path. No model is loaded, no
credential is read and `.rag/` is not touched.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from exercises import rag_recall
from ragpipe.chunk import chunk_document
from ragpipe.embed import FakeEmbedder
from ragpipe.keyword import keyword_search
from ragpipe.parse import load_corpus
from ragpipe.pipeline import index_path
from ragpipe.rerank import FakeReranker
from ragpipe.search import Hit, search
from ragpipe.store import VectorIndex
from ragpipe.testsets import RecallRow, is_relevant, normalise

ALPHA = "GHSA-aaaa-1111-0001"
BETA = "GHSA-bbbb-2222-0002"
GAMMA = "GHSA-cccc-3333-0003"
EPSILON = "GHSA-eeee-5555-0005"
ZETA = "GHSA-ffff-6666-0006"

REPO = Path(__file__).resolve().parents[2]
CONFIG_ORDER = [
    (s, c) for s in ("fixed", "section") for c in ("keyword", "vector", "vector_rerank")
]


def set_rows() -> list[dict]:
    return [
        {
            "id": "r01",
            "question": "Which release removed the unsafe constructor from the default loader?",
            "doc_id": ALPHA,
            "answer_text": "default loader in version 2.4.1",
        },
        {
            "id": "r02",
            "question": "How many bits of entropy does the cookie signing key have?",
            "doc_id": EPSILON,
            "answer_text": "32 bits of entropy",
        },
        {
            "id": "r03",
            "question": "Which version of gamma-merge skips the two keys?",
            "doc_id": GAMMA,
            "answer_text": "Fixed in 4.17.21",
        },
        {
            "id": "r04",
            "question": "What should be restricted while no patched release of the proxy exists?",
            "doc_id": ZETA,
            "answer_text": "restrict the upstream by network policy",
        },
    ]


def as_rows(rows: list[dict]) -> list[RecallRow]:
    return [RecallRow(r["id"], r["question"], r["doc_id"], r["answer_text"]) for r in rows]


def write_set(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "recall.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


class PlacingReranker:
    """Puts the chunks that hold a row's answer text first, second or last, as told per row."""

    name = "placing"

    def __init__(self, rows: list[RecallRow], modes: dict[str, str]) -> None:
        self._by_question = {row.question: (normalise(row.answer_text), row.id) for row in rows}
        self._modes = modes

    def scores(self, question: str, texts: list[str]) -> list[float]:
        wanted, row_id = self._by_question[question]
        mode = self._modes.get(row_id, "first")
        holds = [wanted in normalise(text) for text in texts]
        if mode == "last":
            return [-1.0 if held else 1.0 for held in holds]
        scores = [5.0 if held else 0.0 for held in holds]
        if mode == "second":
            scores[holds.index(False)] = 10.0
        return scores


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch):
    """A test that forgets to pass a fake fails here instead of loading a model."""

    def refuse(*args, **kwargs):
        raise AssertionError("a real model was about to be loaded in a test")

    monkeypatch.setattr(rag_recall, "FastembedEmbedder", refuse)
    monkeypatch.setattr(rag_recall, "FastembedReranker", refuse)


@pytest.fixture
def documents(corpus_dir):
    found, skipped = load_corpus(corpus_dir, 1_000_000)
    assert not skipped
    return found


@pytest.fixture
def wide_settings(rag_settings):
    """Every chunk of the small corpus is a candidate, so the reranker alone sets the order."""
    return rag_settings.model_copy(update={"search_k": 50})


@pytest.fixture
def env_settings(rag_settings, monkeypatch):
    """`main` reads its settings from the environment: point it at the fixture corpus."""
    monkeypatch.setenv("RAG_CORPUS_ROOT", str(rag_settings.corpus_root))
    monkeypatch.setenv("RAG_INDEX_DIR", str(rag_settings.index_dir))
    return rag_settings


def config(metrics: dict, strategy: str, name: str) -> dict:
    found = [c for c in metrics["configs"] if (c["strategy"], c["config"]) == (strategy, name)]
    assert len(found) == 1
    return found[0]


def rank_of(metrics: dict, strategy: str, name: str, row_id: str):
    found = [
        r["rank"]
        for r in metrics["rows"]
        if (r["strategy"], r["config"], r["id"]) == (strategy, name, row_id)
    ]
    assert len(found) == 1
    return found[0]


# --- measure ----------------------------------------------------------------------------------


def test_measure_reports_the_settings_and_six_configurations(documents, wide_settings):
    rows = as_rows(set_rows())
    metrics = rag_recall.measure(rows, documents, wide_settings, FakeEmbedder(), FakeReranker())
    assert list(metrics) == [
        "questions",
        "k",
        "candidates",
        "reranker",
        "chunk_size",
        "chunk_overlap",
        "score_floor",
        "corpus_documents",
        "configs",
        "rows",
    ]
    assert metrics["questions"] == 4
    assert metrics["k"] == 5
    assert metrics["candidates"] == 50
    assert metrics["reranker"] == "fake"
    assert (metrics["chunk_size"], metrics["chunk_overlap"]) == (800, 100)
    assert metrics["score_floor"] == 0.60
    assert metrics["corpus_documents"] == 6
    assert [(c["strategy"], c["config"]) for c in metrics["configs"]] == CONFIG_ORDER
    for entry in metrics["configs"]:
        expected = [
            "strategy",
            "config",
            "chunks",
            "recall_at_k",
            "mrr",
            "ms_per_question",
            "missed",
            "no_relevant_chunk",
        ]
        if entry["config"] != "keyword":
            expected.append("lowest_best_score")
        assert list(entry) == expected
        chunks = [c for d in documents for c in chunk_document(d, entry["strategy"], 800, 100)]
        assert entry["chunks"] == len(chunks)
        assert entry["ms_per_question"] >= 0
    assert len(metrics["rows"]) == 6 * 4
    assert [list(r) for r in metrics["rows"]] == [["id", "strategy", "config", "rank"]] * 24
    json.dumps(metrics, allow_nan=False)


def test_rank_and_reciprocal_rank_follow_the_first_relevant_chunk(documents, wide_settings):
    rows = as_rows(set_rows())
    reranker = PlacingReranker(rows, {"r02": "second", "r03": "last"})
    metrics = rag_recall.measure(rows, documents, wide_settings, FakeEmbedder(), reranker)
    for strategy in ("fixed", "section"):
        entry = config(metrics, strategy, "vector_rerank")
        ranks = [rank_of(metrics, strategy, "vector_rerank", f"r0{n}") for n in (1, 2, 3, 4)]
        assert ranks == [1, 2, None, 1]
        assert entry["recall_at_k"] == 0.75
        assert entry["mrr"] == 0.625  # (1 + 1/2 + 0 + 1) / 4
        assert entry["missed"] == ["r03"]
        assert entry["no_relevant_chunk"] == []
    assert metrics["reranker"] == "placing"


def test_keyword_and_vector_ranks_match_the_stages_run_by_hand(documents, wide_settings):
    rows = as_rows(set_rows())
    embedder = FakeEmbedder()
    metrics = rag_recall.measure(rows, documents, wide_settings, embedder, FakeReranker())

    def first_relevant(hits, row):
        places = [n for n, hit in enumerate(hits, start=1) if is_relevant(hit.chunk, row)]
        return places[0] if places else None

    for strategy in ("fixed", "section"):
        chunks = [c for d in documents for c in chunk_document(d, strategy, 800, 100)]
        with VectorIndex.open(index_path(wide_settings, strategy), embedder) as index:
            assert index.count() == len(chunks)
            best = []
            for row in rows:
                by_keyword = keyword_search(chunks, row.question, 5)
                by_vector = search(index, embedder, row.question, 5)
                assert len(by_vector) == 5
                best.append(max(hit.score for hit in by_vector))
                expected = first_relevant(by_keyword, row)
                assert rank_of(metrics, strategy, "keyword", row.id) == expected
                expected = first_relevant(by_vector, row)
                assert rank_of(metrics, strategy, "vector", row.id) == expected
        assert config(metrics, strategy, "vector")["lowest_best_score"] == round(min(best), 4)
        ranks = [rank_of(metrics, strategy, "vector", row.id) for row in rows]
        entry = config(metrics, strategy, "vector")
        assert entry["recall_at_k"] == round(sum(r is not None for r in ranks) / 4, 4)
        assert entry["mrr"] == round(sum(1 / r for r in ranks if r) / 4, 4)
        assert entry["missed"] == [row.id for row, r in zip(rows, ranks, strict=True) if r is None]


def test_the_reranked_configuration_reports_the_score_of_the_hits_it_kept(documents, wide_settings):
    rows = as_rows(set_rows())
    embedder = FakeEmbedder()
    reranker = PlacingReranker(rows, {})
    metrics = rag_recall.measure(rows, documents, wide_settings, embedder, reranker)
    for strategy in ("fixed", "section"):
        with VectorIndex.open(index_path(wide_settings, strategy), embedder) as index:
            best = []
            for row in rows:
                hits = rag_recall.retrieve(wide_settings, index, embedder, reranker, row.question)
                assert len(hits) == 5
                best.append(max(hit.score for hit in hits))
        entry = config(metrics, strategy, "vector_rerank")
        assert entry["lowest_best_score"] == round(min(best), 4)
        assert 0 < entry["lowest_best_score"] <= 1
        # the cosine score, not the reranker's score (which is 5.0 for a chunk that holds it)
        assert entry["lowest_best_score"] != 5.0


def test_a_row_that_no_chunk_can_meet_is_listed_and_counts_as_missed(documents, wide_settings):
    beta = next(d for d in documents if d.id == BETA)
    details = next(s for s in beta.sections if s.heading == "Details")
    cut = RecallRow("r-cut", "Which counter did the fix add?", BETA, details.text[690:810])
    rows = [*as_rows(set_rows()), cut]
    metrics = rag_recall.measure(rows, documents, wide_settings, FakeEmbedder(), FakeReranker())
    assert metrics["questions"] == 5
    for name in ("keyword", "vector", "vector_rerank"):
        entry = config(metrics, "section", name)
        assert entry["no_relevant_chunk"] == ["r-cut"]
        assert "r-cut" in entry["missed"]
        assert rank_of(metrics, "section", name, "r-cut") is None
        assert entry["recall_at_k"] <= 0.8  # the row counts in the total
    for entry in metrics["configs"]:
        assert set(entry["no_relevant_chunk"]) <= set(entry["missed"])


def test_measure_updates_an_index_that_is_already_built(documents, wide_settings):
    rows = as_rows(set_rows())
    first = rag_recall.measure(rows, documents, wide_settings, FakeEmbedder(), FakeReranker())
    second = rag_recall.measure(rows, documents, wide_settings, FakeEmbedder(), FakeReranker())
    for metrics in (first, second):
        for entry in metrics["configs"]:
            entry.pop("ms_per_question")
    assert first == second


# --- main -------------------------------------------------------------------------------------


def run_main(tmp_path, rows, **arguments):
    arguments.setdefault("embedder", FakeEmbedder())
    arguments.setdefault("reranker", FakeReranker())
    arguments.setdefault("min_rows", 4)
    results = tmp_path / "results"
    code = rag_recall.main(recall_file=write_set(tmp_path, rows), results_dir=results, **arguments)
    return code, results / "rag_recall.json"


def test_main_writes_the_result_file(tmp_path, env_settings, capsys):
    code, path = run_main(tmp_path, set_rows())
    assert code == 0
    result = json.loads(path.read_text(encoding="utf-8"))
    assert list(result) == [
        "exercise",
        "run_at",
        "model",
        "embedding_model",
        "variant",
        "metrics",
        "usage",
    ]
    assert result["exercise"] == "rag_recall"
    assert result["model"] is None
    assert result["embedding_model"] == "fake-64"
    assert result["variant"] is None
    assert result["usage"]["calls"] == 0
    assert result["usage"]["cost_usd"] == 0
    metrics = result["metrics"]
    assert metrics["questions"] == 4
    assert metrics["candidates"] == 20
    assert [(c["strategy"], c["config"]) for c in metrics["configs"]] == CONFIG_ORDER
    assert len(metrics["rows"]) == 24

    out = capsys.readouterr().out
    for entry in metrics["configs"]:
        line = next(
            text
            for text in out.splitlines()
            if text.split()[:2] == [entry["strategy"], entry["config"]]
        )
        assert f"{entry['recall_at_k']:.4f}" in line
        assert f"{entry['mrr']:.4f}" in line
        if entry["config"] != "keyword":
            assert f"lowest best score {entry['lowest_best_score']:.4f}" in line
        else:
            assert "lowest best score" not in line
    assert "floor 0.60" in out
    assert str(path) in out


def test_main_exits_2_for_an_invalid_set_and_writes_no_file(tmp_path, env_settings, capsys):
    rows = set_rows()
    rows[1]["answer_text"] = "64 bits of entropy"
    code, path = run_main(tmp_path, rows)
    assert code == 2
    assert not path.exists()
    assert not path.parent.exists()
    assert not env_settings.index_dir.exists()  # refused before anything was built
    captured = capsys.readouterr()
    assert captured.err == "rag_recall: row r02: answer_text_not_in_document\n"
    assert captured.out == ""


def test_main_uses_the_real_minimum_unless_told_otherwise(tmp_path, env_settings, capsys):
    results = tmp_path / "results"
    code = rag_recall.main(
        embedder=FakeEmbedder(),
        reranker=FakeReranker(),
        recall_file=write_set(tmp_path, set_rows()),
        results_dir=results,
    )
    assert code == 2
    assert not results.exists()
    assert "too_few_rows" in capsys.readouterr().err


def test_main_exits_2_for_a_corpus_with_a_file_that_does_not_parse(tmp_path, env_settings, capsys):
    (env_settings.corpus_root / "GHSA-bad0-0000-0000.json").write_text("{ not json", "utf-8")
    code, path = run_main(tmp_path, set_rows())
    assert code == 2
    assert not path.exists()
    err = capsys.readouterr().err
    assert err.startswith("rag_recall: ") and err.count("\n") == 1
    assert "GHSA-bad0-0000-0000.json" in err


def test_main_exits_2_for_a_missing_set(tmp_path, env_settings, capsys):
    code = rag_recall.main(
        embedder=FakeEmbedder(),
        reranker=FakeReranker(),
        recall_file=tmp_path / "absent.jsonl",
        results_dir=tmp_path / "results",
    )
    assert code == 2
    assert (
        capsys.readouterr().err
        == "rag_recall: absent.jsonl: no_file: the file cannot be read as UTF-8 text\n"
    )


def test_the_metrics_do_not_depend_on_a_credential(tmp_path, env_settings, monkeypatch, capsys):
    def metrics_of(folder: Path) -> dict:
        folder.mkdir()
        code, path = run_main(folder, set_rows())
        assert code == 0
        text = path.read_text(encoding="utf-8")
        metrics = json.loads(text)["metrics"]
        for entry in metrics["configs"]:
            entry.pop("ms_per_question")
        return metrics, text

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    without, _ = metrics_of(tmp_path / "without")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-value-not-a-key")
    with_dummy, text = metrics_of(tmp_path / "with")
    assert without == with_dummy
    assert "dummy-value-not-a-key" not in text
    captured = capsys.readouterr()
    assert "dummy-value-not-a-key" not in captured.out + captured.err


def test_main_builds_the_configured_local_models_when_none_is_passed(
    tmp_path, env_settings, monkeypatch
):
    built = []

    def embedder(name):
        built.append(("embedder", name))
        return FakeEmbedder()

    def reranker(name):
        built.append(("reranker", name))
        return FakeReranker()

    monkeypatch.setattr(rag_recall, "FastembedEmbedder", embedder)
    monkeypatch.setattr(rag_recall, "FastembedReranker", reranker)
    code, path = run_main(tmp_path, set_rows(), embedder=None, reranker=None)
    assert code == 0
    assert built == [
        ("embedder", "BAAI/bge-base-en-v1.5"),
        ("reranker", "Xenova/ms-marco-MiniLM-L-6-v2"),
    ]


def test_an_invalid_set_is_refused_before_a_model_is_loaded(tmp_path, env_settings):
    rows = set_rows()
    rows[0]["doc_id"] = "GHSA-zzzz-9999-0009"
    code, path = run_main(tmp_path, rows, embedder=None, reranker=None)  # the guard would raise
    assert code == 2
    assert not path.exists()


def test_importing_the_script_loads_no_model_client_and_no_model_library():
    code = (
        "import sys; import exercises.rag_recall; "
        "loaded = [m for m in ('foundations.llm.claude', 'anthropic', 'fastembed') "
        "if m in sys.modules]; print(loaded); sys.exit(1 if loaded else 0)"
    )
    done = subprocess.run(  # noqa: S603 - a fixed command, this interpreter
        [sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    source = (REPO / "exercises" / "rag_recall.py").read_text(encoding="utf-8")
    assert "foundations.llm.claude" not in source
    assert "ClaudeClient" not in source


def test_the_rank_is_the_place_of_the_first_of_several_relevant_hits(documents):
    # the fix version is in the overview and in the details
    row = RecallRow("r-twice", "Which version fixes it?", GAMMA, "4.17.21")
    chunks = [c for d in documents for c in chunk_document(d, "section", 800, 100)]
    relevant = [c for c in chunks if is_relevant(c, row)]
    other = [c for c in chunks if not is_relevant(c, row)]
    assert len(relevant) >= 2
    hits = [Hit(other[0], 0.9), Hit(relevant[0], 0.8), Hit(other[1], 0.7), Hit(relevant[1], 0.6)]
    assert rag_recall._first_relevant(hits, row) == 2
    assert rag_recall._first_relevant(hits[:1], row) is None
    assert rag_recall._first_relevant([], row) is None


def test_keyword_search_is_asked_for_the_same_number_of_hits_as_the_others(
    documents, wide_settings, monkeypatch
):
    asked = []

    def recording(chunks, question, k):
        asked.append(k)
        return keyword_search(chunks, question, k)

    monkeypatch.setattr(rag_recall, "keyword_search", recording)
    rows = as_rows(set_rows())
    rag_recall.measure(rows, documents, wide_settings, FakeEmbedder(), FakeReranker())
    assert asked == [5] * 8  # four questions, two strategies


def test_main_exits_2_and_writes_no_file_when_the_measure_fails_part_way(
    tmp_path, env_settings, capsys
):
    class BrokenReranker:
        name = "broken"

        def scores(self, question, texts):
            raise RuntimeError("the text of the error is not shown")

    code, path = run_main(tmp_path, set_rows(), reranker=BrokenReranker())
    assert code == 2
    assert not path.exists()
    assert not path.parent.exists()
    captured = capsys.readouterr()
    assert captured.err == "rag_recall: the reranker raised RuntimeError\n"
    assert captured.out == ""
