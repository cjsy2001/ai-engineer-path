"""The retrieval tool for spec 002's loop (T034, FR-031, SC-014).

The tool is registered in spec 002's registry by these tests; nothing under src/agentloop/ is
changed. The index is built under tmp_path with the fake embedder and no model is called.
"""

import json

import pytest
from pydantic import ValidationError

from agentloop.approval import DenyAll
from agentloop.config import RunLimits
from agentloop.errors import ToolError
from agentloop.loop import run_agent
from agentloop.model.base import ToolCall
from agentloop.model.fake import ScriptedModel, final_turn, tool_turn
from agentloop.policy import Decision, default_policy
from agentloop.tools.registry import ToolContext, ToolRegistry
from agentloop.trace import Trace
from ragpipe.chunk import chunk_document
from ragpipe.embed import FakeEmbedder
from ragpipe.parse import load_corpus
from ragpipe.pipeline import build_index, index_path
from ragpipe.rerank import FakeReranker
from ragpipe.search import Hit, search
from ragpipe.store import VectorIndex
from ragpipe.tool import MAX_K, TOOL_NAME, index_searcher, retrieval_tool

QUESTION = "Which version of gamma-merge skips the two keys?"


@pytest.fixture
def index(rag_settings):
    build_index(rag_settings, FakeEmbedder(), "section")
    with VectorIndex.open(index_path(rag_settings, "section"), FakeEmbedder()) as opened:
        yield opened


@pytest.fixture
def chunk_ids(rag_settings):
    documents, _ = load_corpus(rag_settings.corpus_root, rag_settings.max_file_bytes)
    return {c.id for d in documents for c in chunk_document(d, "section", 800, 100)}


@pytest.fixture
def tool(rag_settings, index):
    return retrieval_tool(index_searcher(rag_settings, FakeEmbedder()))


@pytest.fixture
def context(tmp_path):
    return ToolContext(advisory_root=tmp_path / "advisories", notes_root=tmp_path / "notes")


def call(tool, context, **arguments) -> list[dict]:
    text = tool.handler(tool.input_model(**arguments), context)
    return [json.loads(line) for line in text.splitlines()]


# --- the tool as the registry sees it ---------------------------------------------------------


def test_the_tool_registers_in_the_registry_of_spec_002(tool):
    registry = ToolRegistry()
    registry.register(tool)  # the eight registration checks pass
    assert registry.names() == ("search_corpus",)
    assert TOOL_NAME == "search_corpus"
    assert tool.side_effect == "read_only"
    assert tool.retryable is False
    assert tool.path_params == ()
    assert tool.path_root is None
    assert tool.description.strip()


def test_the_input_schema_is_a_question_and_a_bounded_k(tool):
    schema = tool.input_model.model_json_schema()
    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"question", "k"}
    assert schema["required"] == ["question"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["question"]["type"] == "string"
    k = schema["properties"]["k"]
    assert (k["type"], k["minimum"], k["maximum"], k["default"]) == ("integer", 1, 10, 5)
    assert MAX_K == 10

    model = tool.input_model
    assert model(question="q").k == 5
    assert model(question="q", k=1).k == 1
    assert model(question="q", k=10).k == 10
    for bad in (
        {"k": 0},
        {"k": 11},
        {"k": "many"},
        {"k": "3"},
        {"filter": {"severity": "high"}},
        {"k": 2.5},
    ):
        with pytest.raises(ValidationError):
            model(question="q", **bad)
    with pytest.raises(ValidationError):
        model(k=3)
    with pytest.raises(ValidationError):
        model(question=5)


def test_the_default_policy_allows_it(tool, context):
    registry = ToolRegistry()
    registry.register(tool)
    outcome = default_policy(registry).check(tool, tool.input_model(question="q"), context)
    assert outcome.decision is Decision.ALLOW
    assert outcome.rule == "allow_search_corpus"


# --- what a call returns ----------------------------------------------------------------------


def test_a_call_returns_one_json_line_per_hit(tool, context, index, chunk_ids):
    lines = call(tool, context, question=QUESTION, k=3)
    assert len(lines) == 3
    expected = search(index, FakeEmbedder(), QUESTION, 3)
    for line, hit in zip(lines, expected, strict=True):
        assert list(line) == ["id", "document", "section", "score", "text"]
        assert line["id"] == hit.chunk.id
        assert line["id"] in chunk_ids
        assert line["document"] == hit.chunk.doc_id
        assert line["section"] == hit.chunk.section
        assert line["text"] == hit.chunk.text
        assert line["score"] == round(hit.score, 4)
    scores = [line["score"] for line in lines]
    assert scores == sorted(scores, reverse=True)


def test_k_defaults_to_five_and_is_the_number_of_lines(tool, context):
    assert len(call(tool, context, question=QUESTION)) == 5
    assert len(call(tool, context, question=QUESTION, k=1)) == 1
    assert len(call(tool, context, question=QUESTION, k=2)) == 2


def test_the_handler_gets_the_question_and_k_and_calls_no_model(context):
    asked = []
    hit = Hit(_chunk("GHSA-aaaa-1111-0001#0-0123abcd", "short text"), 0.91234567)

    def searcher(question, k):
        asked.append((question, k))
        return [hit]

    tool = retrieval_tool(searcher)
    lines = call(tool, context, question="  what is it?  ", k=4)
    assert asked == [("  what is it?  ", 4)]  # the searcher checks the question itself
    assert lines == [
        {
            "id": "GHSA-aaaa-1111-0001#0-0123abcd",
            "document": "GHSA-aaaa-1111-0001",
            "section": "Details",
            "score": 0.9123,
            "text": "short text",
        }
    ]


def test_no_hit_gives_an_empty_result(context):
    tool = retrieval_tool(lambda question, k: [])
    assert tool.handler(tool.input_model(question="q"), context) == ""


def _chunk(chunk_id: str, text: str):
    from ragpipe.chunk import Chunk

    doc_id, _, rest = chunk_id.partition("#")
    return Chunk(
        id=chunk_id,
        doc_id=doc_id,
        position=int(rest.split("-")[0]),
        section="Details",
        text=text,
        title="A title",
        severity="high",
        ecosystem="npm",
        cve_ids=(),
        published="2026-12-01T00:00:00Z",
    )


def test_ten_chunks_of_800_characters_come_back_as_fewer_whole_lines(context):
    hits = [
        Hit(_chunk(f"GHSA-aaaa-1111-0001#{n}-0123abc{n}", f"{n}" + "x" * 799), 0.9 - n / 100)
        for n in range(10)
    ]
    tool = retrieval_tool(lambda question, k: hits[:k])
    text = tool.handler(tool.input_model(question="q", k=10), context)
    assert len(text) <= 8_000
    lines = text.splitlines()
    assert 1 <= len(lines) < 10
    parsed = [json.loads(line) for line in lines]  # each line is whole JSON
    assert [p["id"] for p in parsed] == [h.chunk.id for h in hits[: len(lines)]]  # cut at the end
    assert all(len(p["text"]) == 800 for p in parsed)
    # one more line would not have fitted
    next_line = json.dumps({**parsed[0], "id": hits[len(lines)].chunk.id}, ensure_ascii=False)
    assert len(text) + 1 + len(next_line) > 8_000


@pytest.mark.parametrize("max_chars", [600, 1_000, 2_500])
def test_the_size_limit_is_an_argument(context, max_chars):
    hits = [Hit(_chunk(f"GHSA-aaaa-1111-0001#{n}-0123abc{n}", "y" * 200), 0.9) for n in range(6)]
    tool = retrieval_tool(lambda question, k: hits[:k], max_chars=max_chars)
    text = tool.handler(tool.input_model(question="q", k=6), context)
    assert len(text) <= max_chars
    one = len(json.dumps(json.loads(text.splitlines()[0]), ensure_ascii=False))
    assert len(text.splitlines()) == min(6, (max_chars + 1) // (one + 1))


def test_a_single_hit_over_the_limit_gives_an_empty_result(context):
    hit = Hit(_chunk("GHSA-aaaa-1111-0001#0-0123abcd", "z" * 500), 0.9)
    tool = retrieval_tool(lambda question, k: [hit], max_chars=100)
    assert tool.handler(tool.input_model(question="q"), context) == ""


def test_text_that_is_not_ascii_is_kept_and_counted_in_characters(context):
    hit = Hit(_chunk("GHSA-aaaa-1111-0001#0-0123abcd", "naïve — “quoted”\nsecond line"), 0.5)
    tool = retrieval_tool(lambda question, k: [hit])
    text = tool.handler(tool.input_model(question="q"), context)
    assert "naïve — “quoted”" in text
    assert text.count("\n") == 0  # the line break of the chunk is escaped inside the JSON
    assert json.loads(text)["text"] == "naïve — “quoted”\nsecond line"


def test_an_invalid_question_is_the_tools_ordinary_failure(tool, context):
    for question in ("   ", "q" * 1_001):
        with pytest.raises(ToolError) as caught:
            tool.handler(tool.input_model(question=question), context)
        assert "q" * 50 not in caught.value.message
    assert "1,001 characters" in caught.value.message
    assert "1,000" in caught.value.message


# --- the searcher over an index ---------------------------------------------------------------


def test_the_searcher_reranks_the_candidates_when_given_a_reranker(rag_settings, index):
    class Reversing(FakeReranker):
        def scores(self, question, texts):
            self.seen = len(texts)
            return [float(n) for n in range(len(texts))]  # the last candidate becomes the first

    reranker = Reversing()
    plain = index_searcher(rag_settings, FakeEmbedder())(QUESTION, 3)
    reranked = index_searcher(rag_settings, FakeEmbedder(), reranker)(QUESTION, 3)
    candidates = search(index, FakeEmbedder(), QUESTION, rag_settings.search_k)
    assert reranker.seen == len(candidates) > 3
    assert [h.chunk.id for h in plain] == [h.chunk.id for h in candidates[:3]]
    assert [h.chunk.id for h in reranked] == [h.chunk.id for h in reversed(candidates)][:3]
    assert all(h.rerank_score is None for h in plain)


# --- inside the loop of spec 002 --------------------------------------------------------------


def run(tool, context, model):
    registry = ToolRegistry()
    registry.register(tool)
    trace = Trace()
    result = run_agent(
        "Find the fix version.",
        system="You answer from the corpus. Use the tool.",
        model=model,
        registry=registry,
        limits=RunLimits(),
        context=context,
        policy=default_policy(registry),
        approver=DenyAll(),
        trace=trace,
    )
    return result, trace


def tool_results(model: ScriptedModel, call_number: int) -> list[dict]:
    """The `tool_result` blocks in the messages the model was sent at that call."""
    return [
        block
        for message in model.calls[call_number].messages
        if isinstance(message["content"], list)
        for block in message["content"]
        if block.get("type") == "tool_result"
    ]


def test_a_scripted_run_receives_chunk_ids_of_the_corpus(tool, context, chunk_ids):
    model = ScriptedModel(
        [
            tool_turn(ToolCall("call_1", "search_corpus", {"question": QUESTION, "k": 3})),
            final_turn("It is fixed in 4.17.21."),
        ]
    )
    result, _ = run(tool, context, model)
    assert result.stop_reason == "completed"
    assert result.answer == "It is fixed in 4.17.21."
    assert result.tool_calls == 1
    assert model.call_count == 2
    assert [t["name"] for t in model.calls[0].tools] == ["search_corpus"]

    (block,) = tool_results(model, 1)
    assert block["tool_use_id"] == "call_1"
    assert block["is_error"] is False
    lines = [json.loads(line) for line in block["content"].splitlines()]
    assert len(lines) == 3
    assert {line["id"] for line in lines} <= chunk_ids
    assert any(line["document"] == "GHSA-cccc-3333-0003" for line in lines)


def test_an_over_length_question_is_an_error_result_and_the_run_goes_on(tool, context):
    long_question = "why " * 300  # 1,200 characters
    model = ScriptedModel(
        [
            tool_turn(ToolCall("call_1", "search_corpus", {"question": long_question})),
            tool_turn(ToolCall("call_2", "search_corpus", {"question": QUESTION, "k": 1})),
            final_turn("Done."),
        ]
    )
    result, _ = run(tool, context, model)
    assert result.stop_reason == "completed"
    assert model.call_count == 3
    (first,) = tool_results(model, 1)
    assert first["is_error"] is True
    assert "the limit is 1,000" in first["content"]
    assert "why why" not in first["content"]
    second = tool_results(model, 2)[-1]
    assert second["is_error"] is False
    assert len(second["content"].splitlines()) == 1


def test_a_bad_k_from_the_model_is_an_error_result_and_no_search(context):
    asked = []
    tool = retrieval_tool(lambda question, k: asked.append(k) or [])
    model = ScriptedModel(
        [
            tool_turn(ToolCall("call_1", "search_corpus", {"question": QUESTION, "k": 50})),
            final_turn("Done."),
        ]
    )
    result, _ = run(tool, context, model)
    assert result.stop_reason == "completed"
    assert asked == []
    (block,) = tool_results(model, 1)
    assert block["is_error"] is True


def test_the_searcher_opens_the_index_in_the_thread_that_calls_it(rag_settings, index):
    """The loop runs a handler in its own thread; a connection of another thread would fail."""
    import threading

    searcher = index_searcher(rag_settings, FakeEmbedder())
    box = {}

    def target():
        try:
            box["hits"] = searcher(QUESTION, 2)
        except Exception as error:  # noqa: BLE001 - the test reports whatever was raised
            box["error"] = error

    thread = threading.Thread(target=target)
    thread.start()
    thread.join(10)
    assert "error" not in box, box
    assert [h.chunk.id for h in box["hits"]] == [
        h.chunk.id for h in search(index, FakeEmbedder(), QUESTION, 2)
    ]


def test_a_missing_index_is_a_failure_that_names_no_path(rag_settings, context):
    tool = retrieval_tool(index_searcher(rag_settings, FakeEmbedder()))  # nothing was built
    with pytest.raises(ToolError) as caught:
        tool.handler(tool.input_model(question=QUESTION), context)
    assert caught.value.message == "the search failed (IndexNotBuiltError)"
    assert str(rag_settings.index_dir) not in caught.value.message


def test_a_result_of_exactly_the_limit_is_kept_whole(context):
    hits = [Hit(_chunk(f"GHSA-aaaa-1111-0001#{n}-0123abc{n}", "w" * 120), 0.5) for n in range(3)]
    whole = retrieval_tool(lambda question, k: hits).handler(
        retrieval_tool(lambda question, k: hits).input_model(question="q"), context
    )
    two_lines = "\n".join(whole.splitlines()[:2])
    for max_chars, kept in ((len(two_lines), 2), (len(two_lines) - 1, 1), (len(whole), 3)):
        tool = retrieval_tool(lambda question, k: hits, max_chars=max_chars)
        text = tool.handler(tool.input_model(question="q"), context)
        assert len(text.splitlines()) == kept
