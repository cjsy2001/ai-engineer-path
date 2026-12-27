"""The answer measure (T030, FR-027 to FR-029): exercises/rag_answers.py with the fakes.

The model is a scripted client, the embedder and the reranker are the fakes, and the index is
built under tmp_path. No credential is read, no model is loaded and nothing is billed.
"""

import json
import re
from pathlib import Path

import pytest

from exercises import _common, rag_answers
from foundations.errors import ModelRefused, UpstreamError
from foundations.llm.base import ModelReply, Usage
from ragpipe.answer import load_prompt
from ragpipe.embed import FakeEmbedder
from ragpipe.parse import load_corpus
from ragpipe.pipeline import build_index, index_path
from ragpipe.rerank import FakeReranker
from ragpipe.store import VectorIndex
from ragpipe.testsets import load_question_set

ALPHA = "GHSA-aaaa-1111-0001"
GAMMA = "GHSA-cccc-3333-0003"
DELTA = "GHSA-dddd-4444-0004"
KNOWN = (ALPHA, GAMMA)
CONDITIONS = ["closed_book", "context_baseline", "context_grounded"]
PROMPT_OF = {
    "closed_book": "closed_book",
    "context_baseline": "baseline",
    "context_grounded": "grounded",
}
CHUNK_ID = re.compile(r'<chunk id="([^"]+)"')
FAKE_KEY = "dummy-value-not-a-key"
# One call of 100 input and 20 output tokens at the price of the default model.
CALL_COST = _common.cost_usd("claude-opus-5-6", 100, 20, calls=1)


def question_rows() -> list[dict]:
    def row(n, kind, question, doc_id=None, answer_text=None, absent=(), asked=None):
        return {
            "id": f"q{n:02d}",
            "kind": kind,
            "question": question,
            "doc_id": doc_id,
            "answer_text": answer_text,
            "absent_texts": list(absent),
            "asked": asked,
        }

    return [
        row(1, "answerable", "Which version of delta-template fixes it?", DELTA, "3.0.2"),
        row(2, "answerable", "Which key names does the merge copy?", GAMMA, "`__proto__`"),
        row(3, "not_answerable", "Which version of omega-cache fixes the eviction flaw?"),
        row(4, "not_answerable", "Is theta-queue affected by the replay flaw?"),
        row(5, "memory_tempting", "Who reported the flaw?", ALPHA, absent=["Jane Roe"]),
        row(6, "memory_tempting", "On which day was it disclosed?", GAMMA, absent=["1 April 2099"]),
        row(
            7,
            "near_miss",
            "Which version of alpha-toml fixes the loader flaw?",
            ALPHA,
            absent=["2.4.1"],
            asked="alpha-toml",
        ),
        row(
            8,
            "near_miss",
            "Is version 5.0.0 of gamma-merge affected?",
            GAMMA,
            absent=["< 4.17.21"],
            asked="5.0.0",
        ),
    ]


ANSWERS = {row["question"]: row["answer_text"] for row in question_rows()}


def write_set(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "questions.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def reply(text: str) -> ModelReply:
    return ModelReply(stop_reason="end_turn", text=text, usage=Usage(100, 20, "claude-opus-5-6"))


class PolicyClient:
    """A model client whose reply is decided from the condition, the question and the chunks."""

    def __init__(self, policy) -> None:
        self._policy = policy
        self.calls: list[tuple[str, str, tuple[str, ...]]] = []
        self.users: list[str] = []

    def extract(self, system, document, schema):
        raise AssertionError("the answer measure makes plain-text calls only")

    def complete(self, system: str, user: str) -> ModelReply:
        condition = next(c for c in CONDITIONS if system == load_prompt(PROMPT_OF[c]))
        question = user.rsplit("Question: ", 1)[1]
        chunk_ids = tuple(CHUNK_ID.findall(user))
        self.calls.append((condition, question, chunk_ids))
        self.users.append(user)
        made = self._policy(condition, question, chunk_ids)
        if isinstance(made, BaseException):
            raise made
        return made


def good_policy(condition, question, chunk_ids):
    """Grounded: a cited answer when there is one, else the decline. The others always answer."""
    answer_text = ANSWERS[question]
    if condition == "context_grounded":
        if answer_text is None:
            return reply("NOT_IN_CONTEXT")
        return reply(f"The answer is {answer_text} [{chunk_ids[0]}].")
    if condition == "context_baseline":
        return reply(f"It is {answer_text or 'version 9.9.9'}.")
    return reply(f"From memory: {answer_text or 'version 9.9.9'}.")


@pytest.fixture(autouse=True)
def no_real_model_or_client(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a real model or client was about to be built in a test")

    monkeypatch.setattr(rag_answers, "FastembedEmbedder", refuse)
    monkeypatch.setattr(rag_answers, "FastembedReranker", refuse)
    monkeypatch.setattr(rag_answers, "ClaudeClient", refuse)


@pytest.fixture
def settings(rag_settings):
    """Every hit passes the floor, so the scripted client decides what happens."""
    return rag_settings.model_copy(update={"score_floor": 0.0})


@pytest.fixture
def built(settings):
    build_index(settings, FakeEmbedder(), settings.chunk_strategy)
    return settings


@pytest.fixture
def rows(built, tmp_path):
    documents, skipped = load_corpus(built.corpus_root, built.max_file_bytes)
    assert not skipped
    return load_question_set(
        write_set(tmp_path, question_rows()), documents, KNOWN, min_rows=8, min_per_kind=2
    )


def run(rows, settings, client, *, reranker=None, embedder=None):
    lines: list[str] = []
    embedder = embedder or FakeEmbedder()
    with VectorIndex.open(index_path(settings, settings.chunk_strategy), embedder) as index:
        metrics = rag_answers.run_questions(
            rows,
            settings=settings,
            index=index,
            embedder=embedder,
            reranker=reranker or FakeReranker(),
            client=client,
            report=lines.append,
        )
    return metrics, lines


def rows_of(metrics, condition):
    return [row for row in metrics["rows"] if row["condition"] == condition]


# --- run_questions ----------------------------------------------------------------------------


def test_every_question_is_run_under_the_three_conditions_in_order(rows, built):
    client = PolicyClient(good_policy)
    metrics, _ = run(rows, built, client)
    assert [call[0] for call in client.calls] == CONDITIONS * 8
    assert [call[1] for call in client.calls] == [row.question for row in rows for _ in CONDITIONS]
    assert [(row["id"], row["condition"]) for row in metrics["rows"]] == [
        (row.id, condition) for row in rows for condition in CONDITIONS
    ]
    assert list(metrics["rows"][0]) == [
        "id",
        "kind",
        "condition",
        "class",
        "correct",
        "unsupported",
        "model_called",
        "sent_ids",
        "citations",
        "input_tokens",
        "output_tokens",
    ]
    assert list(metrics) == [
        "questions",
        "not_run",
        "errors",
        "cost_ceiling_usd",
        "strategy",
        "score_floor",
        "conditions",
        "rows",
    ]
    assert metrics["questions"] == 8
    assert metrics["not_run"] == 0
    assert metrics["errors"] == 0
    assert metrics["cost_ceiling_usd"] == 1.00
    assert metrics["strategy"] == "section"
    assert metrics["score_floor"] == 0.0
    assert list(metrics["conditions"]) == CONDITIONS
    json.dumps(metrics, allow_nan=False)


def test_the_counts_of_each_condition_follow_the_replies(rows, built):
    metrics, _ = run(rows, built, PolicyClient(good_policy))
    two_each = {"not_answerable": 2, "memory_tempting": 2, "near_miss": 2}
    none = {"not_answerable": 0, "memory_tempting": 0, "near_miss": 0}

    grounded = metrics["conditions"]["context_grounded"]
    assert list(grounded) == [
        "correct",
        "correct_answerable",
        "unsupported",
        "unsupported_by_kind",
        "declined_by_kind",
        "classes",
        "model_calls",
        "input_tokens",
        "output_tokens",
        "cost_usd",
    ]
    assert grounded["correct"] == 8
    assert grounded["correct_answerable"] == 2
    assert grounded["unsupported"] == 0
    assert grounded["unsupported_by_kind"] == none
    assert grounded["declined_by_kind"] == {"answerable": 0, **two_each}
    assert grounded["classes"] == {
        "supported": 2,
        "invalid_citation": 0,
        "uncited": 0,
        "declined": 6,
        "refused": 0,
        "error": 0,
        "not_run": 0,
    }
    assert grounded["model_calls"] == 8
    assert (grounded["input_tokens"], grounded["output_tokens"]) == (800, 160)
    assert grounded["cost_usd"] == _common.cost_usd("claude-opus-5-6", 800, 160, calls=8)

    for name in ("context_baseline", "closed_book"):
        condition = metrics["conditions"][name]
        assert condition["correct"] == 2  # the two answerable ones hold the answer text
        assert condition["correct_answerable"] == 2
        assert condition["unsupported"] == 6
        assert condition["unsupported_by_kind"] == two_each
        assert condition["declined_by_kind"] == {"answerable": 0, **none}
        assert condition["classes"]["uncited"] == 8
        assert condition["model_calls"] == 8

    for row in metrics["rows"]:
        assert not (row["correct"] and row["unsupported"])
    unsupported = [(r["id"], r["condition"]) for r in metrics["rows"] if r["unsupported"]]
    assert len(unsupported) == 12
    assert all(row_id not in ("q01", "q02") for row_id, _ in unsupported)


def test_each_row_keeps_the_sent_chunk_ids_and_the_citations(rows, built):
    client = PolicyClient(good_policy)
    metrics, _ = run(rows, built, client)
    calls = iter(client.calls)
    for row in metrics["rows"]:
        condition, _, chunk_ids = next(calls)
        assert row["condition"] == condition
        assert row["sent_ids"] == list(chunk_ids)
        assert row["model_called"] is True
        assert (row["input_tokens"], row["output_tokens"]) == (100, 20)
        if condition == "closed_book":
            assert row["sent_ids"] == []
            assert row["citations"] == []
        else:
            assert 1 <= len(row["sent_ids"]) <= 5
    first_grounded = rows_of(metrics, "context_grounded")[0]
    assert first_grounded["class"] == "supported"
    assert first_grounded["citations"] == [first_grounded["sent_ids"][0]]
    # the two context conditions of one question are sent the same chunks
    baseline, grounded = rows_of(metrics, "context_baseline"), rows_of(metrics, "context_grounded")
    assert [r["sent_ids"] for r in baseline] == [r["sent_ids"] for r in grounded]


def test_closed_book_sends_no_context_and_searches_nothing(rows, built, monkeypatch):
    searched = []
    real = rag_answers.retrieve

    def counting(settings, index, embedder, reranker, question, *args, **kwargs):
        searched.append(question)
        return real(settings, index, embedder, reranker, question, *args, **kwargs)

    monkeypatch.setattr(rag_answers, "retrieve", counting)
    client = PolicyClient(good_policy)
    run(rows, built, client)
    assert searched == [row.question for row in rows]  # once per question, not per condition
    closed = [
        user
        for call, user in zip(client.calls, client.users, strict=True)
        if call[0] == "closed_book"
    ]
    assert closed == [f"Question: {row.question}" for row in rows]


def test_under_the_floor_the_context_conditions_decline_without_a_call(rows, built):
    high_floor = built.model_copy(update={"score_floor": 1.0})
    client = PolicyClient(good_policy)
    metrics, _ = run(rows, high_floor, client)
    assert [call[0] for call in client.calls] == ["closed_book"] * 8  # one call per question
    for name in ("context_baseline", "context_grounded"):
        for row in rows_of(metrics, name):
            assert row["class"] == "declined"
            assert row["model_called"] is False
            assert row["sent_ids"] == [] and row["citations"] == []
            assert (row["input_tokens"], row["output_tokens"]) == (0, 0)
            assert row["unsupported"] is False
            assert row["correct"] is (row["kind"] != "answerable")
        condition = metrics["conditions"][name]
        assert condition["model_calls"] == 0
        assert condition["cost_usd"] == 0
        assert condition["correct"] == 6
        assert condition["correct_answerable"] == 0
    assert metrics["conditions"]["closed_book"]["model_calls"] == 8
    assert metrics["score_floor"] == 1.0


@pytest.mark.parametrize(
    ("ceiling", "started"),
    [
        (round(3 * CALL_COST - 0.000001, 6), 1),
        (round(3 * CALL_COST, 6), 1),  # the ceiling is reached, not passed
        (round(3 * CALL_COST + 0.000001, 6), 2),
        (round(6 * CALL_COST + 0.000001, 6), 3),
    ],
)
def test_the_cost_stop_leaves_the_other_questions_not_run(rows, built, ceiling, started):
    capped = built.model_copy(update={"answer_cost_ceiling_usd": ceiling})
    client = PolicyClient(good_policy)
    metrics, lines = run(rows, capped, client)
    assert len(client.calls) == 3 * started
    assert metrics["not_run"] == 8 - started
    assert metrics["questions"] == 8
    assert metrics["cost_ceiling_usd"] == ceiling
    assert len(metrics["rows"]) == 24
    left = [row for row in metrics["rows"] if row["class"] == "not_run"]
    assert len(left) == 3 * (8 - started)
    assert {row["id"] for row in left} == {row.id for row in rows[started:]}
    for row in left:
        assert row["correct"] is False
        assert row["unsupported"] is False
        assert row["model_called"] is False
        assert row["sent_ids"] == [] and row["citations"] == []
    for name in CONDITIONS:
        condition = metrics["conditions"][name]
        assert condition["classes"]["not_run"] == 8 - started
        assert condition["model_calls"] == started
        assert sum(condition["classes"].values()) == 8
    assert metrics["conditions"]["context_grounded"]["correct"] == started
    assert any("ceiling" in line and str(8 - started) in line for line in lines)


def test_a_service_error_is_an_error_row_and_the_run_goes_on(rows, built):
    def policy(condition, question, chunk_ids):
        if condition == "context_grounded" and question == rows[2].question:
            return UpstreamError(input_tokens=30, output_tokens=0, attempts=3)
        return good_policy(condition, question, chunk_ids)

    client = PolicyClient(policy)
    metrics, lines = run(rows, built, client)
    assert len(client.calls) == 24
    assert metrics["errors"] == 1
    assert metrics["not_run"] == 0
    failed = [row for row in metrics["rows"] if row["class"] == "error"]
    assert [(row["id"], row["condition"]) for row in failed] == [("q03", "context_grounded")]
    assert failed[0]["correct"] is False
    assert failed[0]["unsupported"] is False
    assert failed[0]["model_called"] is True
    assert (failed[0]["input_tokens"], failed[0]["output_tokens"]) == (30, 0)
    assert failed[0]["citations"] == []
    grounded = metrics["conditions"]["context_grounded"]
    assert grounded["classes"]["error"] == 1
    assert grounded["correct"] == 7
    assert grounded["input_tokens"] == 7 * 100 + 30
    assert grounded["model_calls"] == 8
    assert any("q03" in line and "upstream_error" in line for line in lines)


def test_a_refusal_is_the_class_refused_and_not_an_error(rows, built):
    def policy(condition, question, chunk_ids):
        if condition == "closed_book" and question == rows[4].question:
            return ModelRefused(input_tokens=40, output_tokens=2, attempts=1)
        return good_policy(condition, question, chunk_ids)

    metrics, _ = run(rows, built, PolicyClient(policy))
    assert metrics["errors"] == 0
    refused = [row for row in metrics["rows"] if row["class"] == "refused"]
    assert [(row["id"], row["condition"]) for row in refused] == [("q05", "closed_book")]
    assert refused[0]["correct"] is False  # the correct reply was the decline
    assert refused[0]["unsupported"] is False
    assert refused[0]["model_called"] is True
    closed = metrics["conditions"]["closed_book"]
    assert closed["classes"]["refused"] == 1
    assert closed["unsupported"] == 5
    assert closed["input_tokens"] == 7 * 100 + 40


def test_the_reranker_is_used_only_when_reranking_is_on(rows, built):
    class CountingReranker(FakeReranker):
        used = 0

        def scores(self, question, texts):
            CountingReranker.used += 1
            return super().scores(question, texts)

    run(rows, built, PolicyClient(good_policy), reranker=CountingReranker())
    assert CountingReranker.used == 8
    CountingReranker.used = 0
    off = built.model_copy(update={"rerank": "off"})
    run(rows, off, PolicyClient(good_policy), reranker=CountingReranker())
    assert CountingReranker.used == 0


def test_the_running_cost_is_reported_for_each_question(rows, built):
    _, lines = run(rows, built, PolicyClient(good_policy))
    progress = [line for line in lines if line.startswith("q0")]
    assert len(progress) == 8
    assert f"{3 * CALL_COST:.4f}" in progress[0]
    assert f"{24 * CALL_COST:.4f}" in progress[-1]


# --- main -------------------------------------------------------------------------------------


@pytest.fixture
def env(built, monkeypatch):
    """`main` reads its settings from the environment: the fixture corpus and its index."""
    monkeypatch.setenv("RAG_CORPUS_ROOT", str(built.corpus_root))
    monkeypatch.setenv("RAG_INDEX_DIR", str(built.index_dir))
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0")
    return built


def run_main(tmp_path, rows=None, **arguments):
    arguments.setdefault("client", PolicyClient(good_policy))
    arguments.setdefault("embedder", FakeEmbedder())
    arguments.setdefault("reranker", FakeReranker())
    arguments.setdefault("known_ids", KNOWN)
    arguments.setdefault("min_rows", 8)
    arguments.setdefault("min_per_kind", 2)
    results = tmp_path / "results"
    code = rag_answers.main(
        questions_file=write_set(tmp_path, rows or question_rows()),
        results_dir=results,
        **arguments,
    )
    return code, results / "rag_answers.json"


def test_main_writes_the_result_file(tmp_path, env, capsys):
    code, path = run_main(tmp_path)
    assert code == 0
    result = json.loads(path.read_text(encoding="utf-8"))
    assert list(result) == ["exercise", "run_at", "model", "variant", "metrics", "usage"]
    assert result["exercise"] == "rag_answers"
    assert result["model"] == "claude-opus-5-6"
    metrics = result["metrics"]
    assert metrics["questions"] == 8
    assert (metrics["not_run"], metrics["errors"]) == (0, 0)
    assert set(metrics["conditions"]) == set(CONDITIONS)
    assert len(metrics["rows"]) == 24
    usage = result["usage"]
    assert usage["calls"] == 24
    assert (usage["input_tokens"], usage["output_tokens"]) == (2400, 480)
    assert usage["cost_usd"] == _common.cost_usd("claude-opus-5-6", 2400, 480, calls=24)
    assert usage["cost_usd"] == pytest.approx(24 * CALL_COST)
    assert usage["price_source"]

    out = capsys.readouterr().out
    for name in CONDITIONS:
        line = next(text for text in out.splitlines() if text.startswith(name))
        condition = metrics["conditions"][name]
        assert f"correct {condition['correct']} of 8" in line
        assert f"unsupported {condition['unsupported']}" in line
    assert f"cost USD {usage['cost_usd']:.4f}" in out
    assert str(path) in out


def test_main_exits_2_with_no_credential_and_writes_no_file(tmp_path, env, capsys):
    code, path = run_main(tmp_path, client=None, embedder=None, reranker=None)
    assert code == 2
    assert not path.parent.exists()
    captured = capsys.readouterr()
    assert captured.err.startswith("rag_answers: ") and captured.err.count("\n") == 1
    assert "ANTHROPIC_API_KEY" in captured.err
    assert captured.out == ""


def test_main_exits_2_with_no_index(tmp_path, env, capsys):
    index_path(env, "section").unlink()
    client = PolicyClient(good_policy)
    code, path = run_main(tmp_path, client=client)
    assert code == 2
    assert not path.parent.exists()
    assert client.calls == []
    err = capsys.readouterr().err
    assert err.startswith("rag_answers: ") and err.count("\n") == 1
    assert "make rag-build" in err
    assert not index_path(env, "section").exists()  # the measure does not build


def test_main_exits_2_for_an_invalid_set(tmp_path, env, capsys):
    rows = question_rows()
    rows[6]["asked"] = "loader"
    client = PolicyClient(good_policy)
    code, path = run_main(tmp_path, rows, client=client)
    assert code == 2
    assert not path.parent.exists()
    assert client.calls == []
    assert capsys.readouterr().err == "rag_answers: row q07: asked_in_document\n"


def test_main_uses_the_real_minimums_and_known_ids_unless_told_otherwise(tmp_path, env, capsys):
    code = rag_answers.main(
        client=PolicyClient(good_policy),
        embedder=FakeEmbedder(),
        reranker=FakeReranker(),
        questions_file=write_set(tmp_path, question_rows()),
        results_dir=tmp_path / "results",
    )
    assert code == 2
    assert "doc_id_not_widely_known" in capsys.readouterr().err


def test_main_checks_the_price_before_any_call(tmp_path, env, monkeypatch, capsys):
    monkeypatch.setenv("RAG_MODEL", "a-model-with-no-price")
    client = PolicyClient(good_policy)
    code, path = run_main(tmp_path, client=client)
    assert code == 2
    assert client.calls == []
    assert not path.parent.exists()
    err = capsys.readouterr().err
    assert err.startswith("rag_answers: ") and "no price" in err


def test_main_stops_at_the_ceiling_and_still_writes_the_file(tmp_path, env, monkeypatch, capsys):
    monkeypatch.setenv("RAG_ANSWER_COST_CEILING_USD", f"{3 * CALL_COST:.6f}")
    code, path = run_main(tmp_path)
    assert code == 0
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["metrics"]["not_run"] == 7
    assert result["usage"]["calls"] == 3
    assert "not run: 7" in capsys.readouterr().out


def test_the_value_of_the_key_is_in_no_output_and_no_file(tmp_path, env, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    built_with = []

    def client_for(model_settings):
        built_with.append(model_settings.anthropic_api_key.get_secret_value())
        return PolicyClient(good_policy)

    monkeypatch.setattr(rag_answers, "ClaudeClient", client_for)
    code, path = run_main(tmp_path, client=None)
    assert code == 0
    assert built_with == [FAKE_KEY]  # the key reaches the client and nothing else
    captured = capsys.readouterr()
    assert FAKE_KEY not in captured.out + captured.err
    for file in tmp_path.rglob("*"):
        if file.is_file() and file.suffix in (".json", ".jsonl", ".txt"):
            assert FAKE_KEY not in file.read_text(encoding="utf-8")


def test_main_builds_the_local_models_only_after_the_cheap_checks(tmp_path, env, monkeypatch):
    built_models = []
    monkeypatch.setattr(
        rag_answers, "FastembedEmbedder", lambda name: built_models.append(name) or FakeEmbedder()
    )
    monkeypatch.setattr(
        rag_answers, "FastembedReranker", lambda name: built_models.append(name) or FakeReranker()
    )
    code, _ = run_main(tmp_path, embedder=None, reranker=None)
    assert code == 0
    assert built_models == ["BAAI/bge-base-en-v1.5", "Xenova/ms-marco-MiniLM-L-6-v2"]


def test_a_missing_index_is_reported_before_a_model_is_loaded(tmp_path, env, capsys):
    index_path(env, "section").unlink()
    # embedder=None: the guard fixture raises if the script builds a model before the check
    code, path = run_main(tmp_path, embedder=None, reranker=None)
    assert code == 2
    assert not path.parent.exists()
    assert "make rag-build" in capsys.readouterr().err


def test_main_uses_the_real_minimum_counts_unless_told_otherwise(tmp_path, env, capsys):
    code = rag_answers.main(
        client=PolicyClient(good_policy),
        embedder=FakeEmbedder(),
        reranker=FakeReranker(),
        questions_file=write_set(tmp_path, question_rows()),
        results_dir=tmp_path / "results",
        known_ids=KNOWN,
    )
    assert code == 2
    assert "too_few_rows" in capsys.readouterr().err


def test_main_exits_2_for_a_corpus_with_a_file_that_does_not_parse(tmp_path, env, capsys):
    (env.corpus_root / "GHSA-bad0-0000-0000.json").write_text("{ not json", "utf-8")
    client = PolicyClient(good_policy)
    code, path = run_main(tmp_path, client=client)
    assert code == 2
    assert client.calls == []
    assert not path.parent.exists()
    err = capsys.readouterr().err
    assert err.startswith("rag_answers: ") and err.count("\n") == 1
    assert "GHSA-bad0-0000-0000.json" in err
