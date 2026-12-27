"""The retrieval measure: recall at 5 and the mean reciprocal rank on the recall test set.

For each chunking strategy (`fixed`, `section`) the index is built or updated, and every
question of data/rag_recall.jsonl is run three ways: keyword search (top 5), vector search
(top 5), and vector search of 20 candidates reranked to 5. The rank of the first chunk that
holds the row's answer text is recorded. Writes results/rag_recall.json.

Local and not billed: it uses the embedding model and the reranking model through fastembed
and builds no model client, so it runs the same with or without a credential. It does not
decide whether a success criterion is met. Exit code 0 when the file is written, whatever the
figures; 2 when the set or the corpus is invalid.

Run with `make rag-recall`.
"""

import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from exercises import _common
from ragpipe.chunk import STRATEGIES, Chunk, chunk_document
from ragpipe.config import RagSettings
from ragpipe.embed import Embedder, FastembedEmbedder
from ragpipe.errors import RagError
from ragpipe.keyword import keyword_search
from ragpipe.parse import Document, load_corpus
from ragpipe.pipeline import build_index, index_path, retrieve
from ragpipe.rerank import FastembedReranker, Reranker
from ragpipe.search import Hit, search
from ragpipe.store import VectorIndex
from ragpipe.testsets import RecallRow, is_relevant, load_recall_set, rows_without_relevant_chunk

EXERCISE = "rag_recall"
RECALL_FILE = _common.ROOT / "data" / "rag_recall.jsonl"
MIN_ROWS = 40
CONFIGS = ("keyword", "vector", "vector_rerank")
# The two configurations whose hits carry a cosine score, which the floor is checked on.
SCORED = ("vector", "vector_rerank")


def _first_relevant(hits: Sequence[Hit], row: RecallRow) -> int | None:
    """The 1-based place of the first hit whose chunk holds the row's answer text."""
    for place, hit in enumerate(hits, start=1):
        if is_relevant(hit.chunk, row):
            return place
    return None


def _run_config(
    name: str,
    strategy: str,
    rows: Sequence[RecallRow],
    run: Callable[[str], list[Hit]],
    chunks: int,
    no_relevant_chunk: list[str],
) -> tuple[dict, list[dict]]:
    """One configuration over every question: its entry of `configs` and its rows."""
    ranks: list[int | None] = []
    best_scores: list[float] = []
    started = time.perf_counter()
    for row in rows:
        hits = run(row.question)
        ranks.append(_first_relevant(hits, row))
        if hits:
            best_scores.append(max(hit.score for hit in hits))
    elapsed = time.perf_counter() - started

    entry = {
        "strategy": strategy,
        "config": name,
        "chunks": chunks,
        "recall_at_k": round(sum(rank is not None for rank in ranks) / len(rows), 4),
        "mrr": round(sum(1 / rank for rank in ranks if rank is not None) / len(rows), 4),
        "ms_per_question": round(elapsed * 1000 / len(rows), 2),
        "missed": [row.id for row, rank in zip(rows, ranks, strict=True) if rank is None],
        "no_relevant_chunk": list(no_relevant_chunk),
    }
    if name in SCORED:
        # Over the questions, the lowest value of the best cosine score among the hits kept.
        entry["lowest_best_score"] = round(min(best_scores), 4) if best_scores else None
    per_question = [
        {"id": row.id, "strategy": strategy, "config": name, "rank": rank}
        for row, rank in zip(rows, ranks, strict=True)
    ]
    return entry, per_question


def measure(
    rows: Sequence[RecallRow],
    documents: Sequence[Document],
    settings: RagSettings,
    embedder: Embedder,
    reranker: Reranker,
) -> dict:
    """The `metrics` of the result file (data-model.md "Result file").

    `documents` are the parsed documents of `settings.corpus_root`. For each strategy the
    index under `settings.index_dir` is created or brought up to date first.
    """
    k = settings.rerank_n
    configs: list[dict] = []
    per_question: list[dict] = []
    for strategy in STRATEGIES:
        chunks: list[Chunk] = [
            chunk
            for document in documents
            for chunk in chunk_document(
                document, strategy, settings.chunk_size, settings.chunk_overlap
            )
        ]
        no_relevant_chunk = rows_without_relevant_chunk(rows, chunks)
        build_index(settings, embedder, strategy)
        with VectorIndex.open(index_path(settings, strategy), embedder) as index:
            runs: dict[str, Callable[[str], list[Hit]]] = {
                "keyword": lambda q, chunks=chunks: keyword_search(chunks, q, k),
                "vector": lambda q, index=index: search(
                    index, embedder, q, k, max_question_chars=settings.max_question_chars
                ),
                "vector_rerank": lambda q, index=index: retrieve(
                    settings, index, embedder, reranker, q
                ),
            }
            for name in CONFIGS:
                entry, found = _run_config(
                    name, strategy, rows, runs[name], len(chunks), no_relevant_chunk
                )
                configs.append(entry)
                per_question.extend(found)

    return {
        "questions": len(rows),
        "k": k,
        "candidates": settings.search_k,
        "reranker": reranker.name,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        "score_floor": settings.score_floor,
        "corpus_documents": len(documents),
        "configs": configs,
        "rows": per_question,
    }


def _print(metrics: dict) -> None:
    print(
        f"{metrics['questions']} questions, {metrics['corpus_documents']} documents, "
        f"top {metrics['k']} of {metrics['candidates']} candidates, floor "
        f"{metrics['score_floor']:.2f}"
    )
    for entry in metrics["configs"]:
        line = (
            f"{entry['strategy']:<8}{entry['config']:<15}"
            f"recall at {metrics['k']} {entry['recall_at_k']:.4f}  mrr {entry['mrr']:.4f}  "
            f"{entry['ms_per_question']:.2f} ms per question  chunks {entry['chunks']}"
        )
        if "lowest_best_score" in entry:
            lowest = entry["lowest_best_score"]
            shown = "none" if lowest is None else f"{lowest:.4f}"
            line += f"  lowest best score {shown}"
        print(line)
        if entry["missed"]:
            print(f"    missed: {', '.join(entry['missed'])}")
        if entry["no_relevant_chunk"]:
            print(f"    no relevant chunk: {', '.join(entry['no_relevant_chunk'])}")


def main(
    *,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    recall_file: Path = RECALL_FILE,
    results_dir: Path = _common.RESULTS_DIR,
    min_rows: int = MIN_ROWS,
) -> int:
    """Run the measure and write the result file. The two models are built when not passed."""
    try:
        settings = RagSettings()
        documents, skipped = load_corpus(settings.corpus_root, settings.max_file_bytes)
        if skipped:
            names = ", ".join(file.name for file in skipped)
            raise RagError(f"the corpus has {len(skipped)} file(s) that did not parse: {names}")
        rows = load_recall_set(recall_file, documents, min_rows=min_rows)

        embedder = FastembedEmbedder(settings.embedding_model) if embedder is None else embedder
        reranker = FastembedReranker(settings.reranker_model) if reranker is None else reranker
        metrics = measure(rows, documents, settings, embedder, reranker)
    except RagError as error:
        print(f"{EXERCISE}: {error}", file=sys.stderr)
        return 2

    path = _common.write_result(
        EXERCISE,
        model=None,
        variant=None,
        metrics=metrics,
        embedding_model=embedder.name,
        results_dir=results_dir,
    )
    _print(metrics)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
