"""The keyword baseline: BM25 in plain Python over the embedding text (research.md R-07).

Used only by the retrieval measure, to show what the embedding adds (FR-015). No model, no
library: at a few thousand chunks a plain scan is fast enough.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence

from ragpipe.chunk import Chunk, embedding_text
from ragpipe.search import Hit

K1 = 1.2
B = 0.75
# A version such as `1.9.1` and a package name such as `left-pad` or `socket.io` stay one token.
_TOKEN = re.compile(r"[a-z0-9][a-z0-9._-]*")


def tokens(text: str) -> list[str]:
    """Lower-cased words. Dots, dashes and underscores are kept inside a word, not at its end."""
    found = (match.rstrip("._-") for match in _TOKEN.findall(text.lower()))
    return [word for word in found if word]


def keyword_search(chunks: Sequence[Chunk], question: str, k: int) -> list[Hit]:
    """The `k` chunks with the highest BM25 score, by score descending and then chunk id.

    A chunk that shares no word with the question has score 0 and is still returned, so the
    list always has `k` hits when there are that many chunks.
    """
    if isinstance(k, bool) or not isinstance(k, int) or k < 0:
        raise ValueError("k must be a whole number of 0 or more")
    counts = [Counter(tokens(embedding_text(chunk))) for chunk in chunks]
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / len(lengths) if lengths else 0.0
    terms = list(dict.fromkeys(tokens(question)))

    weights: dict[str, float] = {}
    for term in terms:
        holding = sum(1 for count in counts if term in count)
        if holding:
            weights[term] = math.log(1 + (len(counts) - holding + 0.5) / (holding + 0.5))

    hits = []
    for chunk, count, length in zip(chunks, counts, lengths, strict=True):
        score = 0.0
        for term, weight in weights.items():
            frequency = count[term]
            if frequency:
                norm = K1 * (1 - B + B * length / average)
                score += weight * frequency * (K1 + 1) / (frequency + norm)
        hits.append(Hit(chunk=chunk, score=score))
    hits.sort(key=lambda hit: (-hit.score, hit.chunk.id))
    return hits[:k]
