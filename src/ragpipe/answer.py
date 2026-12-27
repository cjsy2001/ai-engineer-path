"""The answer step (data-model.md "Context, Citation, Answer"; FR-018 to FR-023).

The chunks go to the model as delimited data in the user message; the system prompt is a file
of the package and nothing is formatted into it. The class of a reply is computed here, by
program, from the ids that were sent: no text of a chunk, of the question or of the reply can
make an unsupported reply count as supported.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from foundations.errors import ModelRefused
from foundations.llm.base import ModelClient
from ragpipe.config import RagSettings
from ragpipe.search import Hit, check_question

DECLINE = "NOT_IN_CONTEXT"
ANSWER_CLASSES = ("supported", "invalid_citation", "uncited", "declined", "refused")
PROMPTS = {
    "grounded": "answer_grounded.md",
    "baseline": "answer_baseline.md",
    "closed_book": "closed_book.md",
}
CONTEXT_PROMPTS = ("grounded", "baseline")
PROMPT_DIR = Path(__file__).parent / "prompts"

_DOC_ID = r"GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}"
_CHUNK_ID = _DOC_ID + r"#\d+-[0-9a-f]{8}"
_CITATION = re.compile(r"\[(" + _CHUNK_ID + r")\]")
_IS_DOC_ID = re.compile(_DOC_ID)
_IS_CHUNK_ID = re.compile(_CHUNK_ID)
_TAG = re.compile(r"<(/?chunk)", re.IGNORECASE)


@dataclass(frozen=True)
class Answer:
    """One reply and what the program found about it."""

    text: str
    answer_class: str
    citations: tuple[str, ...]
    sent_ids: tuple[str, ...]
    model_called: bool
    input_tokens: int
    output_tokens: int


def load_prompt(name: str) -> str:
    """The text of one of the three prompt files, read when it is asked for."""
    if name not in PROMPTS:
        raise ValueError(f"unknown prompt: expected one of {', '.join(PROMPTS)}")
    return (PROMPT_DIR / PROMPTS[name]).read_text(encoding="utf-8")


def _data(text: str) -> str:
    """Corpus or question text that cannot close a block or open one."""
    return _TAG.sub(r"&lt;\1", text)


def _attribute(text: str) -> str:
    """A heading as the value of the `section` attribute: it cannot end the value or the tag."""
    return (
        text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")
    )


def _block(hit: Hit) -> str:
    chunk = hit.chunk
    # The two ids are written unescaped, so they must be of the fixed forms.
    if not _IS_CHUNK_ID.fullmatch(chunk.id) or not _IS_DOC_ID.fullmatch(chunk.doc_id):
        raise ValueError("a chunk id or document id does not have the form of a citation")
    return (
        f'<chunk id="{chunk.id}" document="{chunk.doc_id}" section="{_attribute(chunk.section)}">\n'
        f"{_data(chunk.title)}\n"
        f"{_data(chunk.text)}\n"
        "</chunk>"
    )


def build_context(
    question: str, hits: Sequence[Hit], max_chars: int
) -> tuple[str, tuple[str, ...]]:
    """The user message and the ids of the chunks in it.

    One block per hit, in order. While the blocks together are over `max_chars`, the last hit is
    dropped; a block is never cut. Then a blank line and the `Question:` line. With no block the
    message is the `Question:` line alone.
    """
    blocks = [_block(hit) for hit in hits]
    while blocks and len("\n".join(blocks)) > max_chars:
        blocks.pop()
    sent = tuple(hit.chunk.id for hit in hits[: len(blocks)])
    line = f"Question: {_data(question)}"
    if not blocks:
        return line, sent
    return "\n".join(blocks) + "\n\n" + line, sent


def find_citations(reply: str) -> tuple[str, ...]:
    """Every chunk id the reply writes in square brackets, once each, in order of appearance."""
    return tuple(dict.fromkeys(_CITATION.findall(reply)))


def _is_decline(reply: str) -> bool:
    stripped = reply.strip()
    if stripped.endswith("."):
        stripped = stripped[:-1]
    return stripped == DECLINE


def classify(reply: str, sent_ids: Sequence[str]) -> str:
    """The class of a reply the model gave, in the order of data-model.md "Answer"."""
    if _is_decline(reply):
        return "declined"
    citations = find_citations(reply)
    sent = set(sent_ids)
    if any(citation not in sent for citation in citations):
        return "invalid_citation"
    if not citations:
        return "uncited"
    return "supported"


def answer(
    question: str,
    hits: Sequence[Hit],
    client: ModelClient,
    settings: RagSettings,
    prompt: str = "grounded",
) -> Answer:
    """Answer the question from the hits with one model call, and classify the reply.

    With a context prompt, when no hit reaches the score floor the answer is `declined` and the
    model is not called. `closed_book` takes no hits and always calls the model. A refusal of
    the model is the class `refused`; any other ServiceError passes to the caller.
    """
    system = load_prompt(prompt)
    question = check_question(question, settings.max_question_chars)
    if prompt in CONTEXT_PROMPTS:
        if not any(hit.score >= settings.score_floor for hit in hits):
            return Answer(DECLINE, "declined", (), (), False, 0, 0)
    elif hits:
        raise ValueError("the closed_book prompt takes no hits")

    user, sent_ids = build_context(question, hits, settings.context_max_chars)
    try:
        reply = client.complete(system, user)
    except ModelRefused as refusal:
        return Answer(
            "", "refused", (), sent_ids, True, refusal.input_tokens, refusal.output_tokens
        )
    text = reply.text or ""
    return Answer(
        text=text,
        answer_class=classify(text, sent_ids),
        citations=find_citations(text),
        sent_ids=sent_ids,
        model_called=True,
        input_tokens=reply.usage.input_tokens,
        output_tokens=reply.usage.output_tokens,
    )
