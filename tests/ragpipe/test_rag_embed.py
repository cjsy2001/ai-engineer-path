"""The embedder interface and the deterministic fake (FR-007, A-012). No model, no download."""

import math
import subprocess
import sys

import pytest

from ragpipe.embed import Embedder, FakeEmbedder, FastembedEmbedder

# sha256 of each word, first 8 bytes as a big-endian integer, modulo 64.
LOG4J_BUCKETS = {8, 10, 29, 43, 58}  # "remote", "code", "injection", "in", "log4j" in some order


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_the_fake_meets_the_interface():
    fake = FakeEmbedder()

    assert isinstance(fake, Embedder)
    assert fake.dimension == 64
    assert fake.name == "fake-64"
    assert FakeEmbedder(dimension=8).dimension == 8
    assert FakeEmbedder(dimension=8).name == "fake-8"


def test_the_fake_gives_a_fixed_vector_that_does_not_depend_on_the_process():
    # The expected buckets were computed apart from the code under test, so the same text
    # gives this vector in any process and on any machine (no use of `hash()`).
    vector = FakeEmbedder().embed_query("Remote code injection in Log4j")

    assert len(vector) == 64
    assert {i for i, value in enumerate(vector) if value} == LOG4J_BUCKETS
    assert all(vector[i] == pytest.approx(1 / math.sqrt(5)) for i in LOG4J_BUCKETS)


def test_the_fake_gives_the_same_vector_on_every_call():
    fake = FakeEmbedder()
    text = "Prototype Pollution in lodash before 4.17.12"

    assert fake.embed_query(text) == fake.embed_query(text)
    assert fake.embed_documents([text, text]) == [fake.embed_query(text)] * 2
    assert FakeEmbedder().embed_query(text) == fake.embed_query(text)


def test_documents_and_queries_are_embedded_the_same_way_and_in_order():
    fake = FakeEmbedder()
    texts = ["alpha beta", "gamma", "alpha gamma delta"]

    vectors = fake.embed_documents(texts)

    assert vectors == [fake.embed_query(text) for text in texts]
    assert fake.embed_documents([]) == []


@pytest.mark.parametrize(
    "text", ["one", "one two three", "Repeated repeated REPEATED word", "a-b_c.d 1.2.3"]
)
def test_a_vector_has_unit_length_and_the_stated_dimension(text: str):
    vector = FakeEmbedder(dimension=32).embed_query(text)

    assert len(vector) == 32
    assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0)


def test_case_and_punctuation_do_not_change_the_vector():
    fake = FakeEmbedder()

    assert fake.embed_query("Remote CODE, injection!") == fake.embed_query("remote code injection")


def test_a_shared_word_brings_two_texts_closer():
    fake = FakeEmbedder(dimension=256)
    question = fake.embed_query("deserialization flaw in jackson")
    shares_words = fake.embed_query("jackson databind deserialization of untrusted data")
    shares_none = fake.embed_query("prototype pollution through merge")

    assert cosine(question, shares_words) > cosine(question, shares_none)
    assert cosine(question, question) == pytest.approx(1.0)


def test_a_text_with_no_word_gives_the_zero_vector():
    # The index refuses it (InvalidVectorError); the fake does not hide the case.
    assert FakeEmbedder(dimension=8).embed_query("  --- !!! ") == [0.0] * 8


@pytest.mark.parametrize("dimension", [0, -1])
def test_a_dimension_under_one_is_refused(dimension: int):
    with pytest.raises(ValueError, match="dimension"):
        FakeEmbedder(dimension=dimension)


def test_importing_the_module_does_not_import_fastembed():
    code = "import sys, ragpipe.embed; print('fastembed' in sys.modules, 'numpy' in sys.modules)"

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.split() == ["False", "False"]


def test_the_real_embedder_imports_fastembed_only_when_it_is_built(monkeypatch):
    # The offline install has no fastembed: building the real embedder says how to get it.
    monkeypatch.setitem(sys.modules, "fastembed", None)

    with pytest.raises(ImportError):
        FastembedEmbedder("BAAI/bge-base-en-v1.5")


def test_the_real_embedder_wraps_the_library_behind_the_interface(monkeypatch):
    calls: list[tuple[str, list[str]]] = []

    class FakeArray(list):
        def tolist(self):
            return list(self)

    class TextEmbedding:
        embedding_size = 3

        def __init__(self, model_name: str):
            calls.append(("init", [model_name]))

        def embed(self, documents):
            calls.append(("embed", list(documents)))
            return (FakeArray([float(len(text)), 0.0, 1.0]) for text in documents)

    module = type(sys)("fastembed")
    module.TextEmbedding = TextEmbedding
    monkeypatch.setitem(sys.modules, "fastembed", module)

    embedder = FastembedEmbedder("some/model")

    assert isinstance(embedder, Embedder)
    assert (embedder.name, embedder.dimension) == ("some/model", 3)
    assert embedder.embed_documents(["ab", "abc"]) == [[2.0, 0.0, 1.0], [3.0, 0.0, 1.0]]
    assert embedder.embed_query("abcd") == [4.0, 0.0, 1.0]
    assert embedder.embed_documents([]) == []
    assert calls == [("init", ["some/model"]), ("embed", ["ab", "abc"]), ("embed", ["abcd"])]
