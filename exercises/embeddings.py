"""T027: a local embedding model ranks the related sentence of a query first.

    uv run --group exercises python -m exercises.embeddings

The input is data/sentences.json:

    {
      "pairs": [{"id": "q01", "query": "<sentence>", "related": "<sentence>"}, ...],
      "distractors": ["<sentence>", ...]
    }

`related` is the one sentence known to mean the same as `query`. Every query is ranked against
the same candidates: the `related` sentences of all pairs plus the distractors, by cosine
similarity. A pair counts as ranked first only when its related sentence scores higher than
every other candidate, so a tie does not count.

The model, BAAI/bge-base-en-v1.5, runs on this machine through fastembed (decision D-012, recorded
in research.md R-09; it replaced the smaller bge-small-en-v1.5) and is downloaded on the first run,
about 219 MB, so the load time of that run includes the download. Queries and candidates are
embedded the same way, with no query instruction. There is no billed call and no
credential, and .env is not read. Writes results/embeddings.json.

Exit codes: 0 when at least 8 pairs are ranked first, 1 otherwise.
"""

import json
import math
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from exercises import _common

MODEL_NAME = "BAAI/bge-base-en-v1.5"
DATA = _common.ROOT / "data" / "sentences.json"
REQUIRED_RANKED_FIRST = 8
TOP_SHOWN = 3

Embedder = Callable[[list[str]], list[list[float]]]


@dataclass(frozen=True)
class Ranking:
    """How the candidates rank for one query."""

    id: str
    query: str
    related: str
    related_rank: int
    ranked: list[tuple[str, float]]  # every candidate with its score, highest first


def cosine_similarity(left: list[float], right: list[float]) -> float:
    """Cosine of the angle between two vectors; 0 when either has no direction (all zeros)."""
    norms = math.hypot(*left) * math.hypot(*right)
    if norms == 0:
        return 0.0
    return math.sumprod(left, right) / norms


def rank(query: list[float], candidates: list[list[float]]) -> list[tuple[int, float]]:
    """(candidate index, score) for every candidate, highest score first."""
    scores = [(index, cosine_similarity(query, vector)) for index, vector in enumerate(candidates)]
    return sorted(scores, key=lambda item: item[1], reverse=True)


def rank_pairs(sentences: dict, embed: Embedder) -> list[Ranking]:
    pairs = sentences["pairs"]
    candidates = [pair["related"] for pair in pairs] + sentences["distractors"]
    queries = [pair["query"] for pair in pairs]
    vectors = embed(queries + candidates)
    query_vectors, candidate_vectors = vectors[: len(queries)], vectors[len(queries) :]

    rankings = []
    for position, (pair, vector) in enumerate(zip(pairs, query_vectors, strict=True)):
        ranked = rank(vector, candidate_vectors)
        related_score = dict(ranked)[position]
        others = (score for index, score in ranked if index != position)
        rankings.append(
            Ranking(
                id=pair["id"],
                query=pair["query"],
                related=pair["related"],
                related_rank=1 + sum(score >= related_score for score in others),
                ranked=[(candidates[index], score) for index, score in ranked],
            )
        )
    return rankings


def count_ranked_first(rankings: list[Ranking]) -> int:
    return sum(ranking.related_rank == 1 for ranking in rankings)


def model_cache_dir() -> Path:
    """Where fastembed keeps downloaded models: FASTEMBED_CACHE_PATH, else the temp directory."""
    default = Path(tempfile.gettempdir()) / "fastembed_cache"
    return Path(os.environ.get("FASTEMBED_CACHE_PATH", default))


def model_size_bytes(cache_dir: Path) -> int | None:
    """Bytes of this model's files in the cache, or None when none are found."""
    name = MODEL_NAME.split("/")[-1]
    # The model folder links to its files, some in a store outside it: follow the links, and
    # count each target once.
    files = {
        path.resolve()
        for model_dir in cache_dir.glob(f"*{name}*")
        for path in model_dir.rglob("*")
        if path.is_file()
    }
    return sum(path.stat().st_size for path in files) if files else None


def build_embedder(cache_dir: Path) -> Embedder:
    # The model is public: never send a Hugging Face token stored on this machine, nor telemetry.
    # Both are read when huggingface_hub is imported, so they are set before fastembed.
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from fastembed import TextEmbedding

    model = TextEmbedding(model_name=MODEL_NAME, cache_dir=str(cache_dir))

    def embed(texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in model.embed(texts)]

    return embed


def main(
    *, embed: Embedder | None = None, data: Path = DATA, results_dir: Path = _common.RESULTS_DIR
) -> int:
    sentences = json.loads(data.read_text(encoding="utf-8"))

    load_seconds = size = None
    if embed is None:
        cache_dir = model_cache_dir()
        started = time.perf_counter()
        embed = build_embedder(cache_dir)
        load_seconds = round(time.perf_counter() - started, 3)
        size = model_size_bytes(cache_dir)
        print(f"model {MODEL_NAME}")
        print(f"model load time {load_seconds:.3f} s")
        if size is None:
            print(f"model size unknown: no files found in {cache_dir}")
        else:
            print(f"model files {size} bytes ({size / 1_000_000:.1f} MB) in {cache_dir}")

    rankings = rank_pairs(sentences, embed)
    for ranking in rankings:
        first = ranking.related_rank == 1
        verdict = "yes" if first else f"no (rank {ranking.related_rank})"
        print(f"\n{ranking.id} {ranking.query}")
        for place, (sentence, score) in enumerate(ranking.ranked[:TOP_SHOWN], start=1):
            marker = "*" if sentence == ranking.related else " "
            print(f"  {place}. {score:.4f} {marker} {sentence}")
        print(f"  related sentence ranked first: {verdict}")

    ranked_first = count_ranked_first(rankings)
    print(f"\n{ranked_first} of {len(rankings)} pairs ranked first")

    path = _common.write_result(
        "embeddings",
        model=None,
        embedding_model=MODEL_NAME,
        variant=None,
        metrics={
            "pairs_ranked_first": ranked_first,
            "pairs": len(rankings),
            "candidates": len(rankings) + len(sentences["distractors"]),
            "related_rank": {ranking.id: ranking.related_rank for ranking in rankings},
            "model_load_seconds": load_seconds,
            "model_size_bytes": size,
        },
        results_dir=results_dir,
    )
    print(f"wrote {path}")
    return 0 if ranked_first >= REQUIRED_RANKED_FIRST else 1


if __name__ == "__main__":
    sys.exit(main())
