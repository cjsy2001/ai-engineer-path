"""Reranking: a second model reorders the candidates of the search (data-model.md "Reranker").

Reranking can only reorder and cut. It never adds a chunk, and a reranker that fails stops the
pipeline: there is no quiet fall back to the search order (FR-016, FR-017).
"""

import math
import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol, runtime_checkable

from ragpipe.chunk import embedding_text
from ragpipe.errors import RerankError
from ragpipe.search import Hit

_WORD = re.compile(r"[a-z0-9]+")


@runtime_checkable
class Reranker(Protocol):
    """Scores each text against the question: a higher score is a better match."""

    name: str

    def scores(self, question: str, texts: list[str]) -> list[float]: ...


class FakeReranker:
    """For tests: the score of a text is the number of distinct question words it holds."""

    name = "fake"

    def scores(self, question: str, texts: list[str]) -> list[float]:
        wanted = set(_WORD.findall(question.lower()))
        return [float(len(wanted & set(_WORD.findall(text.lower())))) for text in texts]


class FastembedReranker:
    """The local cross-encoder through fastembed (research.md R-06)."""

    def __init__(self, model_name: str) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = model_name
        self._model = TextCrossEncoder(model_name)

    def scores(self, question: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(score) for score in self._model.rerank(question, list(texts))]


def _checked_scores(scores: object, expected: int) -> list[float]:
    """The scores as floats, or RerankError: a wrong count, or a score that is not finite."""
    try:
        given = list(scores)  # type: ignore[call-overload]
    except TypeError:
        raise RerankError("the reranker did not return a list of scores") from None
    if len(given) != expected:
        raise RerankError(f"the reranker returned {len(given)} scores for {expected} texts")
    checked = []
    for score in given:
        if isinstance(score, bool | str | bytes):
            raise RerankError("the reranker returned a score that is not a number")
        try:
            value = float(score)
        except (TypeError, ValueError):
            raise RerankError("the reranker returned a score that is not a number") from None
        if not math.isfinite(value):
            raise RerankError("the reranker returned a score that is not finite")
        checked.append(value)
    return checked


def rerank(reranker: Reranker | None, question: str, hits: Sequence[Hit], n: int) -> list[Hit]:
    """The `n` best of `hits` by rerank score, then chunk id. Each keeps its search score.

    With no reranker the first `n` hits are returned in search order. A reranker that raises,
    returns another number of scores than texts, or a score that is not finite, gives
    RerankError and nothing is returned.
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("n must be a whole number of 1 or more")
    if reranker is None:
        return list(hits[:n])
    if not hits:
        return []
    texts = [embedding_text(hit.chunk) for hit in hits]
    try:
        scores = reranker.scores(question, texts)
    except Exception as error:
        # The type only: the message of a foreign error may quote a chunk or the question.
        raise RerankError(f"the reranker raised {type(error).__name__}") from error
    checked = _checked_scores(scores, len(texts))
    scored = [replace(hit, rerank_score=score) for hit, score in zip(hits, checked, strict=True)]
    scored.sort(key=lambda hit: (-hit.rerank_score, hit.chunk.id))
    return scored[:n]
