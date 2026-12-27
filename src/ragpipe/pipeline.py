"""The stages in order (plan.md "Components"). This module holds no logic of its own stage."""

from collections.abc import Mapping
from pathlib import Path

from foundations.llm.base import ModelClient
from ragpipe.answer import Answer, answer
from ragpipe.chunk import STRATEGIES, chunk_document
from ragpipe.config import RagSettings
from ragpipe.embed import Embedder
from ragpipe.errors import IndexCorruptError
from ragpipe.parse import SkippedFile, load_corpus
from ragpipe.rerank import Reranker, rerank
from ragpipe.search import Hit, check_question, search
from ragpipe.store import BuildReport, VectorIndex


def index_path(settings: RagSettings, strategy: str) -> Path:
    """`<index_dir>/<strategy>.db`. The strategy is one of the fixed names, never free text."""
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown chunking strategy: expected one of {', '.join(STRATEGIES)}")
    return Path(settings.index_dir) / f"{strategy}.db"


def build_index(
    settings: RagSettings,
    embedder: Embedder,
    strategy: str | None = None,
    rebuild: bool = False,
) -> tuple[BuildReport, list[SkippedFile]]:
    """Parse, chunk, then create or update the index of one strategy.

    Returns what the build did and the files that were skipped; the documents that parsed are
    built either way, and the caller decides what a skipped file means. `rebuild` deletes that
    one index file first and nothing else.
    """
    strategy = settings.chunk_strategy if strategy is None else strategy
    path = index_path(settings, strategy)
    size, overlap = settings.chunk_size, settings.chunk_overlap
    documents, skipped = load_corpus(settings.corpus_root, settings.max_file_bytes)
    chunks = [
        chunk
        for document in documents
        for chunk in chunk_document(document, strategy, size, overlap)
    ]

    if path.exists() and not path.is_file():
        raise IndexCorruptError(f"{path.name} in the index directory is not a file")
    if rebuild:
        path.unlink(missing_ok=True)
    if path.is_file():
        index = VectorIndex.open(path, embedder)
    else:
        index = VectorIndex.create(path, embedder, strategy, size, overlap)
    with index:
        report = index.sync(chunks, embedder, strategy=strategy, size=size, overlap=overlap)
    return report, skipped


def retrieve(
    settings: RagSettings,
    index: VectorIndex,
    embedder: Embedder,
    reranker: Reranker | None,
    question: str,
    filter: Mapping[str, str] | None = None,  # noqa: A002 - the name of the data model
) -> list[Hit]:
    """Search `search_k` candidates, then keep the `rerank_n` best. No reranker: search order."""
    question = check_question(question, settings.max_question_chars)
    candidates = search(
        index,
        embedder,
        question,
        settings.search_k,
        filter,
        max_question_chars=settings.max_question_chars,
    )
    return rerank(reranker, question, candidates, settings.rerank_n)


def ask_with_hits(
    settings: RagSettings,
    question: str,
    *,
    embedder: Embedder,
    reranker: Reranker | None,
    client: ModelClient,
    filter: Mapping[str, str] | None = None,  # noqa: A002 - the name of the data model
) -> tuple[Answer, list[Hit]]:
    """`ask`, and the hits that were kept, for a caller that shows the cited chunks."""
    path = index_path(settings, settings.chunk_strategy)
    with VectorIndex.open(path, embedder) as index:
        chosen = reranker if settings.rerank == "on" else None
        hits = retrieve(settings, index, embedder, chosen, question, filter)
    return answer(question, hits, client, settings), hits


def ask(
    settings: RagSettings,
    question: str,
    *,
    embedder: Embedder,
    reranker: Reranker | None,
    client: ModelClient,
    filter: Mapping[str, str] | None = None,  # noqa: A002 - the name of the data model
) -> Answer:
    """Open the index of the configured strategy, retrieve, and answer with the grounded prompt.

    With `RAG_RERANK=off` the reranker is not used, whether one was passed or not.
    """
    return ask_with_hits(
        settings, question, embedder=embedder, reranker=reranker, client=client, filter=filter
    )[0]
