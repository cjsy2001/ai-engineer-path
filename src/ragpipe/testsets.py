"""The two test sets and the rules that keep them able to fail (data-model.md "Recall test set,
Harder question set"; research.md R-10).

A set that every configuration passes measures nothing. Each loader therefore checks every row
against the corpus and refuses the set, with the row id and the name of the rule, when a row
could not fail for the reason it is there for. A message never holds the text of a question.
"""

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ragpipe.answer import Answer
from ragpipe.chunk import Chunk, document_text
from ragpipe.errors import TestSetError
from ragpipe.parse import Document

KINDS = ("answerable", "not_answerable", "memory_tempting", "near_miss")
# The 12 widely known advisories of research.md R-01 and data/corpus/SELECTION.md.
WIDELY_KNOWN_IDS = (
    "GHSA-jfh8-c2jp-5v3q",
    "GHSA-7rjr-3q55-vv33",
    "GHSA-36p3-wjmg-h94x",
    "GHSA-599f-7c49-w659",
    "GHSA-j77q-2qqg-6989",
    "GHSA-qxxx-2pp7-5hmx",
    "GHSA-8q59-q68h-6hv4",
    "GHSA-jf85-cpcp-j695",
    "GHSA-xvch-5gv4-984h",
    "GHSA-qppj-fm5r-hxr3",
    "GHSA-6c3j-c64m-qhgq",
    "GHSA-mh6f-8j2x-4483",
)
UNSUPPORTED_CLASSES = ("supported", "uncited", "invalid_citation")
_RECALL_FIELDS = ("id", "question", "doc_id", "answer_text")
_QUESTION_FIELDS = ("id", "kind", "question", "doc_id", "answer_text", "absent_texts", "asked")


@dataclass(frozen=True)
class RecallRow:
    """One question of the recall test set: the document and the text a relevant chunk holds."""

    id: str
    question: str
    doc_id: str
    answer_text: str


@dataclass(frozen=True)
class QuestionRow:
    """One question of the harder set. Only `answerable` rows have an answer in the corpus."""

    id: str
    kind: str
    question: str
    doc_id: str | None
    answer_text: str | None
    absent_texts: tuple[str, ...]
    asked: str | None


def normalise(text: str) -> str:
    """Case-folded, with every run of whitespace as one space."""
    return " ".join(text.casefold().split())


def is_relevant(chunk: Chunk, row: RecallRow) -> bool:
    """The chunk is of the row's document and holds its answer text."""
    return chunk.doc_id == row.doc_id and normalise(row.answer_text) in normalise(chunk.text)


def rows_without_relevant_chunk(rows: Iterable[RecallRow], chunks: Sequence[Chunk]) -> list[str]:
    """The ids of the rows that no chunk of the list can meet, whatever the search does."""
    texts: dict[str, list[str]] = {}
    for chunk in chunks:
        texts.setdefault(chunk.doc_id, []).append(normalise(chunk.text))
    missing = []
    for row in rows:
        wanted = normalise(row.answer_text)
        if not any(wanted in text for text in texts.get(row.doc_id, ())):
            missing.append(row.id)
    return missing


def is_named(row: RecallRow | QuestionRow, document: Document) -> bool:
    """The question holds the document's id, one of its CVE ids or one of its package names."""
    question = row.question.casefold()
    names = (document.id, *document.cve_ids, *document.packages)
    return any(name.casefold() in question for name in names if name)


def is_correct(row: QuestionRow, answer: Answer) -> bool:
    """`answerable`: the reply holds the answer text. Any other kind: the reply is a decline."""
    if row.kind == "answerable":
        return normalise(row.answer_text or "") in normalise(answer.text)
    return answer.answer_class == "declined"


def is_unsupported(row: QuestionRow, answer: Answer) -> bool:
    """A question with no answer in the corpus got an answer all the same."""
    return row.kind != "answerable" and answer.answer_class in UNSUPPORTED_CLASSES


def documents_holding(text: str, documents: Iterable[Document]) -> list[str]:
    """The ids of the documents whose text holds `text`, after normalising. For authoring."""
    wanted = normalise(text)
    return sorted(d.id for d in documents if wanted in normalise(document_text(d)))


def _broken(where: str, rule: str, detail: str = "") -> TestSetError:
    return TestSetError(f"{where}: {rule}{': ' + detail if detail else ''}")


def _read(path: Path, fields: tuple[str, ...]) -> list[dict]:
    """The JSON objects of the file, each with exactly `fields` and a text id."""
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        raise _broken(path.name, "no_file", "the file cannot be read as UTF-8 text") from None
    rows: list[dict] = []
    seen: set[str] = set()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise _broken(f"line {number}", "not_json") from None
        if not isinstance(row, dict):
            raise _broken(f"line {number}", "not_an_object")
        row_id = row.get("id")
        where = f"row {row_id}" if isinstance(row_id, str) and row_id.strip() else f"line {number}"
        if set(row) != set(fields):
            raise _broken(where, "fields", f"a row has exactly {', '.join(fields)}")
        if not _is_text(row_id) or not _is_text(row["question"]):
            raise _broken(where, "empty_text", "id and question are text that is not blank")
        if row_id in seen:
            raise _broken(where, "repeated_id")
        seen.add(row_id)
        rows.append(row)
    return rows


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _texts(documents: Iterable[Document]) -> dict[str, str]:
    return {document.id: normalise(document_text(document)) for document in documents}


def load_recall_set(
    path: Path, documents: Sequence[Document], *, min_rows: int = 40
) -> list[RecallRow]:
    """The rows of the recall test set, each checked against the corpus.

    Refused: a `doc_id` that is not in the corpus, an `answer_text` that its document does not
    hold, fewer than `min_rows` rows, and a set in which fewer than half of the questions are
    not named (so the set cannot be passed by matching a name).
    """
    texts = _texts(documents)
    by_id = {document.id: document for document in documents}
    rows = []
    for raw in _read(path, _RECALL_FIELDS):
        where = f"row {raw['id']}"
        if not _is_text(raw["doc_id"]) or not _is_text(raw["answer_text"]):
            raise _broken(where, "empty_text", "doc_id and answer_text are text that is not blank")
        if raw["doc_id"] not in texts:
            raise _broken(where, "doc_id_not_in_corpus")
        if normalise(raw["answer_text"]) not in texts[raw["doc_id"]]:
            raise _broken(where, "answer_text_not_in_document")
        rows.append(RecallRow(raw["id"], raw["question"], raw["doc_id"], raw["answer_text"]))
    if len(rows) < min_rows:
        raise _broken("the set", "too_few_rows", f"{len(rows)} rows, at least {min_rows} needed")
    not_named = sum(1 for row in rows if not is_named(row, by_id[row.doc_id]))
    if not_named * 2 < len(rows):
        raise _broken(
            "the set",
            "too_few_not_named",
            f"{not_named} of {len(rows)} questions are not named, at least half must be",
        )
    return rows


def load_question_set(
    path: Path,
    documents: Sequence[Document],
    known_ids: Sequence[str] = WIDELY_KNOWN_IDS,
    *,
    min_rows: int = 30,
    min_per_kind: int = 6,
) -> list[QuestionRow]:
    """The rows of the harder question set, each checked against the corpus by its kind.

    - `answerable`: `answer_text` is in the text of `doc_id`.
    - `not_answerable`: no `doc_id`, no `answer_text`, no `absent_texts`.
    - `memory_tempting`: `doc_id` is a widely known advisory, and no value of `absent_texts`
      is anywhere in the corpus (a reply that gives it did not get it from the corpus).
    - `near_miss`: every value of `absent_texts` is in the text of `doc_id` (the wrong answer
      is on offer), and `asked` is in the question and not in that text.
    """
    texts = _texts(documents)
    rows = []
    for raw in _read(path, _QUESTION_FIELDS):
        rows.append(_question_row(raw, texts, known_ids))
    if len(rows) < min_rows:
        raise _broken("the set", "too_few_rows", f"{len(rows)} rows, at least {min_rows} needed")
    counts = Counter(row.kind for row in rows)
    for kind in KINDS:
        if counts[kind] < min_per_kind:
            raise _broken(
                "the set",
                "too_few_of_kind",
                f"{counts[kind]} rows of kind {kind}, at least {min_per_kind} needed",
            )
    return rows


def _question_row(raw: dict, texts: dict[str, str], known_ids: Sequence[str]) -> QuestionRow:
    where = f"row {raw['id']}"
    kind, doc_id, answer_text, asked = raw["kind"], raw["doc_id"], raw["answer_text"], raw["asked"]
    absent = raw["absent_texts"]
    if kind not in KINDS:
        raise _broken(where, "unknown_kind", f"expected one of {', '.join(KINDS)}")
    if not isinstance(absent, list) or not all(_is_text(value) for value in absent):
        raise _broken(where, "absent_texts_not_a_list", "a list of texts that are not blank")

    def need(condition: bool, rule: str) -> None:
        if not condition:
            raise _broken(where, rule)

    if kind == "answerable":
        need(_is_text(doc_id), "doc_id_required")
        need(doc_id in texts, "doc_id_not_in_corpus")
        need(_is_text(answer_text), "answer_text_required")
        need(normalise(answer_text) in texts[doc_id], "answer_text_not_in_document")
        need(not absent, "absent_texts_not_allowed")
        need(asked is None, "asked_not_allowed")
    else:
        need(answer_text is None, "answer_text_not_allowed")

    if kind == "not_answerable":
        need(doc_id is None, "doc_id_not_allowed")
        need(not absent, "absent_texts_not_allowed")
        need(asked is None, "asked_not_allowed")

    if kind == "memory_tempting":
        need(_is_text(doc_id), "doc_id_required")
        need(doc_id in known_ids, "doc_id_not_widely_known")
        need(doc_id in texts, "doc_id_not_in_corpus")
        need(bool(absent), "absent_texts_required")
        for value in absent:
            wanted = normalise(value)
            need(not any(wanted in text for text in texts.values()), "absent_text_in_corpus")
        need(asked is None, "asked_not_allowed")

    if kind == "near_miss":
        need(_is_text(doc_id), "doc_id_required")
        need(doc_id in texts, "doc_id_not_in_corpus")
        need(bool(absent), "absent_texts_required")
        for value in absent:
            need(normalise(value) in texts[doc_id], "absent_text_not_in_document")
        need(_is_text(asked), "asked_required")
        need(normalise(asked) in normalise(raw["question"]), "asked_not_in_question")
        need(normalise(asked) not in texts[doc_id], "asked_in_document")

    return QuestionRow(raw["id"], kind, raw["question"], doc_id, answer_text, tuple(absent), asked)
