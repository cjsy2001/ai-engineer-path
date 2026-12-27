"""Search by meaning (data-model.md "Search result"; FR-012, FR-013, FR-014)."""

from collections.abc import Mapping
from dataclasses import dataclass

from ragpipe.chunk import Chunk
from ragpipe.embed import Embedder
from ragpipe.errors import InvalidQuestionError
from ragpipe.store import VectorIndex

DEFAULT_MAX_QUESTION_CHARS = 1_000


@dataclass(frozen=True)
class Hit:
    """A chunk that was found. `score` is the cosine similarity: 1 minus the cosine distance."""

    chunk: Chunk
    score: float
    rerank_score: float | None = None


def check_question(question: object, max_chars: int = DEFAULT_MAX_QUESTION_CHARS) -> str:
    """The question without its outer spaces, or InvalidQuestionError. The message holds no text."""
    if not isinstance(question, str):
        raise InvalidQuestionError("the question is not text")
    stripped = question.strip()
    if not stripped:
        raise InvalidQuestionError("the question is blank")
    if len(stripped) > max_chars:
        raise InvalidQuestionError(
            f"the question has {len(stripped):,} characters; the limit is {max_chars:,}"
        )
    return stripped


def search(
    index: VectorIndex,
    embedder: Embedder,
    question: str,
    k: int,
    filter: Mapping[str, str] | None = None,  # noqa: A002 - the name of the data model
    *,
    max_question_chars: int = DEFAULT_MAX_QUESTION_CHARS,
) -> list[Hit]:
    """The `k` chunks nearest to the question, by score descending and then chunk id.

    A blank or too long question is refused before anything is embedded. The filter maps
    `severity`, `ecosystem` or `doc_id` to the value a chunk must have.
    """
    question = check_question(question, max_question_chars)
    found = index.nearest(embedder.embed_query(question), k, filter)
    hits = [Hit(chunk=chunk, score=1.0 - distance) for chunk, distance in found]
    hits.sort(key=lambda hit: (-hit.score, hit.chunk.id))
    return hits
