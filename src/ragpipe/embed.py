"""Embeddings behind one interface: a local model, and a deterministic fake for tests (FR-007).

`fastembed` lives in the `exercises` dependency group. It is imported inside the constructor of
the real embedder, so importing this module, and every offline test, needs neither the library
nor a model download.
"""

import hashlib
import math
import re
from typing import Protocol, runtime_checkable

WORD = re.compile(r"[a-z0-9]+")


@runtime_checkable
class Embedder(Protocol):
    """Turns text into a vector of `dimension` floats. `name` is recorded in the index."""

    name: str
    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FakeEmbedder:
    """Word counts in hashed buckets, normalised to length 1 (A-012).

    The same text gives the same vector on every run and machine, and texts that share words
    are closer. It says nothing about retrieval quality. A text with no word gives the zero
    vector, which the index refuses.
    """

    def __init__(self, dimension: int = 64) -> None:
        if dimension < 1:
            raise ValueError("dimension must be at least 1")
        self.dimension = dimension
        self.name = f"fake-{dimension}"

    def _bucket(self, word: str) -> int:
        digest = hashlib.sha256(word.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big") % self.dimension

    def embed_query(self, text: str) -> list[float]:
        counts = [0.0] * self.dimension
        for word in WORD.findall(text.lower()):
            counts[self._bucket(word)] += 1.0
        length = math.sqrt(sum(value * value for value in counts))
        if length == 0.0:
            return counts
        return [value / length for value in counts]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


class FastembedEmbedder:
    """The local embedding model through fastembed (research.md R-04).

    Questions and chunks are embedded the same way, with `embed`. The model is downloaded by the
    library on first use.
    """

    def __init__(self, model_name: str) -> None:
        from fastembed import TextEmbedding

        self.name = model_name
        self._model = TextEmbedding(model_name)
        self.dimension = int(self._model.embedding_size)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return [[float(value) for value in vector.tolist()] for vector in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
