"""The keyword baseline: BM25 in plain Python, no embedding (FR-015; research.md R-07)."""

import math
from pathlib import Path

import pytest

from ragpipe.chunk import Chunk, chunk_document, embedding_text
from ragpipe.keyword import K1, B, keyword_search, tokens
from ragpipe.parse import load_corpus
from ragpipe.search import Hit


def make(n: int, text: str, title: str = "advisory", section: str = "details") -> Chunk:
    return Chunk(
        id=f"GHSA-test-0000-{n:04d}#0-{n:08x}",
        doc_id=f"GHSA-test-0000-{n:04d}",
        position=0,
        section=section,
        text=text,
        title=title,
        severity="high",
        ecosystem="npm",
        cve_ids=(),
        published="2026-01-01T00:00:00Z",
    )


CHUNKS = [
    make(1, "the parser reads a header and the parser fails"),
    make(2, "a crafted header reaches the proxy"),
    make(3, "upgrade to 1.9.1 or later"),
    make(4, "upgrade to 1.9.10 or later"),
    make(5, "the package left-pad and the package socket.io are affected"),
    make(6, "the zeppelin component is affected"),
    make(7, "nothing in common"),
]


def ids(hits: list[Hit]) -> list[int]:
    return [int(hit.chunk.doc_id[-4:]) for hit in hits]


def bm25(question: str, chunks: list[Chunk]) -> dict[str, float]:
    """BM25 written out a second time, straight from the formula of research.md R-07."""
    docs = {chunk.id: tokens(embedding_text(chunk)) for chunk in chunks}
    average = sum(len(words) for words in docs.values()) / len(docs)
    scores = {}
    for key, words in docs.items():
        score = 0.0
        for term in dict.fromkeys(tokens(question)):
            n = sum(1 for other in docs.values() if term in other)
            if n == 0:
                continue
            idf = math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
            f = words.count(term)
            score += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * len(words) / average))
        scores[key] = score
    return scores


def test_the_constants_are_those_of_the_research():
    assert (K1, B) == (1.2, 0.75)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Upgrade to 1.9.1.", ["upgrade", "to", "1.9.1"]),
        ("left-pad, socket.io and my_pkg", ["left-pad", "socket.io", "and", "my_pkg"]),
        ("Fixed in v2.4.1 (see CVE-2099-0001)", ["fixed", "in", "v2.4.1", "see", "cve-2099-0001"]),
        ("@scope/name-of.pkg", ["scope", "name-of.pkg"]),
        ("end of sentence. Next", ["end", "of", "sentence", "next"]),
        ("a -- b ... c", ["a", "b", "c"]),
        ("", []),
        ("?!", []),
    ],
)
def test_tokens_keep_a_version_and_a_package_name_whole(text, expected):
    assert tokens(text) == expected


def test_the_chunk_with_a_rare_word_ranks_first():
    hits = keyword_search(CHUNKS, "is the zeppelin component affected", 3)
    assert ids(hits)[0] == 6
    assert hits[0].score > hits[1].score > 0
    assert all(isinstance(hit, Hit) and hit.rerank_score is None for hit in hits)


def test_a_version_is_one_token():
    assert ids(keyword_search(CHUNKS, "1.9.1", 7))[0] == 3
    hits = keyword_search(CHUNKS, "1.9.1", 7)
    assert hits[0].score > 0 and all(hit.score == 0 for hit in hits[1:])
    assert ids(keyword_search(CHUNKS, "1.9.10", 1)) == [4]
    assert all(hit.score == 0 for hit in keyword_search(CHUNKS, "1.9", 7))
    assert all(hit.score == 0 for hit in keyword_search(CHUNKS, "9", 7))


def test_a_package_name_with_a_dash_or_a_dot_is_one_token():
    assert ids(keyword_search(CHUNKS, "left-pad", 1)) == [5]
    assert ids(keyword_search(CHUNKS, "socket.io", 1)) == [5]
    for part in ("left", "pad", "socket", "io"):
        assert all(hit.score == 0 for hit in keyword_search(CHUNKS, part, 7)), part


def test_a_question_with_no_known_word_gives_score_0_in_id_order():
    hits = keyword_search(list(reversed(CHUNKS)), "quokka xylophone", 7)
    assert [hit.score for hit in hits] == [0.0] * 7
    assert ids(hits) == [1, 2, 3, 4, 5, 6, 7]
    assert ids(keyword_search(CHUNKS, "?!", 3)) == [1, 2, 3]
    assert ids(keyword_search(CHUNKS, "", 2)) == [1, 2]


def test_k_larger_than_the_chunk_count_gives_every_chunk():
    hits = keyword_search(CHUNKS, "header", 50)
    assert len(hits) == 7
    assert sorted(ids(hits[:2])) == [1, 2] and all(hit.score == 0 for hit in hits[2:])
    assert ids(hits[2:]) == [3, 4, 5, 6, 7]


def test_k_cuts_from_the_top():
    assert ids(keyword_search(CHUNKS, "header", 1)) == ids(keyword_search(CHUNKS, "header", 7))[:1]
    assert keyword_search(CHUNKS, "header", 0) == []
    assert keyword_search([], "header", 5) == []


@pytest.mark.parametrize("k", [-1, 1.5, "5", None, True])
def test_k_must_be_a_count(k):
    with pytest.raises(ValueError):
        keyword_search(CHUNKS, "header", k)


@pytest.mark.parametrize(
    "question",
    [
        "the parser fails on a header",
        "upgrade to 1.9.1",
        "is the package socket.io affected",
        "header header header",
        "the the the",
        "zeppelin",
    ],
)
def test_the_scores_are_those_of_the_formula(question):
    expected = bm25(question, CHUNKS)
    hits = keyword_search(CHUNKS, question, 7)
    assert len(hits) == 7
    for hit in hits:
        assert hit.score == pytest.approx(expected[hit.chunk.id], abs=1e-9)
    assert [(-hit.score, hit.chunk.id) for hit in hits] == sorted(
        (-hit.score, hit.chunk.id) for hit in hits
    )


def test_more_of_a_word_scores_higher_and_a_longer_chunk_scores_lower():
    scores = {int(h.chunk.doc_id[-4:]): h.score for h in keyword_search(CHUNKS, "parser", 7)}
    assert scores[1] > 0 and scores[2] == 0
    short = make(8, "the proxy")
    long = make(9, "the proxy " + "and many other words that say little " * 5)
    hits = keyword_search([short, long], "proxy", 2)
    assert ids(hits) == [8, 9] and hits[0].score > hits[1].score > 0


def test_equal_scores_are_ordered_by_chunk_id():
    same = [make(n, "identical words here") for n in (5, 2, 8)]
    hits = keyword_search(same, "identical", 3)
    assert ids(hits) == [2, 5, 8] and len({hit.score for hit in hits}) == 1


def test_the_title_and_the_heading_are_searched_too():
    chunks = [
        make(1, "plain text", title="Deserialization in gadget-lib"),
        make(2, "plain text", section="Workarounds"),
        make(3, "plain text"),
    ]
    assert ids(keyword_search(chunks, "gadget-lib", 1)) == [1]
    assert ids(keyword_search(chunks, "workarounds", 1)) == [2]


def test_the_question_is_matched_without_regard_to_case():
    assert ids(keyword_search(CHUNKS, "ZEPPELIN", 1)) == [6]


def test_the_same_question_gives_the_same_result_twice_on_the_fixture_corpus(corpus_dir: Path):
    documents, _ = load_corpus(corpus_dir, 1_000_000)
    chunks = [c for d in documents for c in chunk_document(d, "section", 200, 20)]
    first = keyword_search(chunks, "which release of alpha-yaml fixes the loader", 20)
    second = keyword_search(
        list(reversed(chunks)), "which release of alpha-yaml fixes the loader", 20
    )
    assert first == second and len(first) == 20
    assert first[0].chunk.doc_id == "GHSA-aaaa-1111-0001"
    assert all(a.score >= b.score for a, b in zip(first, first[1:], strict=False))


def test_the_baseline_imports_no_embedding_and_no_library():
    source = (Path(__file__).parents[2] / "src" / "ragpipe" / "keyword.py").read_text("utf-8")
    imports = [line for line in source.splitlines() if line.startswith(("import ", "from "))]
    allowed = (
        "import math",
        "import re",
        "from collections",
        "from ragpipe.chunk",
        "from ragpipe.search",
    )
    assert all(line.startswith(allowed) for line in imports), imports
