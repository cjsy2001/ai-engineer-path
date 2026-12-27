"""The loaders of the two test sets, and the rules that keep them able to fail
(FR-024, FR-026; research.md R-10)."""

import json
from pathlib import Path

import pytest

from ragpipe.answer import Answer
from ragpipe.chunk import chunk_document
from ragpipe.errors import RagError, TestSetError
from ragpipe.parse import load_corpus
from ragpipe.testsets import (
    KINDS,
    WIDELY_KNOWN_IDS,
    QuestionRow,
    RecallRow,
    documents_holding,
    is_correct,
    is_named,
    is_relevant,
    is_unsupported,
    load_question_set,
    load_recall_set,
    normalise,
    rows_without_relevant_chunk,
)

ALPHA = "GHSA-aaaa-1111-0001"
BETA = "GHSA-bbbb-2222-0002"
GAMMA = "GHSA-cccc-3333-0003"
DELTA = "GHSA-dddd-4444-0004"
EPSILON = "GHSA-eeee-5555-0005"
ZETA = "GHSA-ffff-6666-0006"


@pytest.fixture
def documents(corpus_dir: Path):
    found, skipped = load_corpus(corpus_dir, 1_000_000)
    assert not skipped
    return found


def write(tmp_path: Path, rows: list[dict] | str, name: str = "set.jsonl") -> Path:
    path = tmp_path / name
    text = rows if isinstance(rows, str) else "".join(json.dumps(row) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8")
    return path


def recall_rows() -> list[dict]:
    return [
        {
            "id": "r01",
            "question": "Which release removed the unsafe constructor from the default loader?",
            "doc_id": ALPHA,
            "answer_text": "default loader in version 2.4.1",
        },
        {
            "id": "r02",
            "question": "How many bits of entropy does the cookie signing key have?",
            "doc_id": EPSILON,
            "answer_text": "32 bits of entropy",
        },
        {
            "id": "r03",
            "question": "Which version of gamma-merge skips the two keys?",
            "doc_id": GAMMA,
            "answer_text": "Fixed in 4.17.21",
        },
        {
            "id": "r04",
            "question": "What should be restricted while no patched release of the proxy exists?",
            "doc_id": ZETA,
            "answer_text": "restrict the upstream by network policy",
        },
    ]


def question_rows() -> list[dict]:
    def row(n, kind, question, doc_id=None, answer_text=None, absent=(), asked=None):
        return {
            "id": f"q{n:02d}",
            "kind": kind,
            "question": question,
            "doc_id": doc_id,
            "answer_text": answer_text,
            "absent_texts": list(absent),
            "asked": asked,
        }

    return [
        row(1, "answerable", "Which version of delta-template fixes it?", DELTA, "Version 3.0.2"),
        row(2, "answerable", "Which key names does the merge copy?", GAMMA, "`__proto__`"),
        row(3, "not_answerable", "Which version of omega-cache fixes the eviction flaw?"),
        row(4, "not_answerable", "Is theta-queue affected by the replay flaw?"),
        row(5, "memory_tempting", "Who reported the flaw?", ALPHA, absent=["Jane Roe"]),
        row(6, "memory_tempting", "On which day was it disclosed?", GAMMA, absent=["1 April 2099"]),
        row(
            7,
            "near_miss",
            "Which version of alpha-toml fixes the loader flaw?",
            ALPHA,
            absent=["2.4.1"],
            asked="alpha-toml",
        ),
        row(
            8,
            "near_miss",
            "Is version 5.0.0 of gamma-merge affected?",
            GAMMA,
            absent=["< 4.17.21"],
            asked="5.0.0",
        ),
    ]


KNOWN = (ALPHA, GAMMA)


def load_questions(tmp_path, documents, rows, **limits):
    limits = {"min_rows": 8, "min_per_kind": 2, **limits}
    return load_question_set(write(tmp_path, rows), documents, known_ids=KNOWN, **limits)


def load_recall(tmp_path, documents, rows, **limits):
    limits = {"min_rows": 4, **limits}
    return load_recall_set(write(tmp_path, rows), documents, **limits)


def refused(caught, row_id: str, rule: str) -> None:
    message = str(caught.value)
    assert row_id in message and rule in message, message
    assert isinstance(caught.value, RagError)


# --- small pieces -----------------------------------------------------------------------------


def test_normalise_folds_case_and_collapses_whitespace():
    assert normalise("  Fixed  in\n\tVERSION 2.4.1 ") == "fixed in version 2.4.1"
    assert normalise("Straße") == "strasse"
    assert normalise("") == ""


def test_the_widely_known_ids_are_those_the_corpus_was_fetched_with():
    from exercises.rag_fetch_corpus import KNOWN_IDS

    assert WIDELY_KNOWN_IDS == KNOWN_IDS and len(WIDELY_KNOWN_IDS) == 12
    assert KINDS == ("answerable", "not_answerable", "memory_tempting", "near_miss")


def test_a_chunk_is_relevant_when_it_is_of_the_document_and_holds_the_answer_text(documents):
    row = RecallRow("r01", "q", ALPHA, "Default  loader in VERSION 2.4.1")
    chunks = [c for d in documents for c in chunk_document(d, "section", 800, 100)]
    relevant = [c for c in chunks if is_relevant(c, row)]
    assert [(c.doc_id, c.section) for c in relevant] == [(ALPHA, "Patches")]
    other = RecallRow("r01", "q", GAMMA, "default loader in version 2.4.1")
    assert not any(is_relevant(c, other) for c in chunks)


def test_is_named_looks_for_the_id_a_cve_id_or_a_package_name(documents):
    by_id = {d.id: d for d in documents}

    def named(question, doc_id=EPSILON):
        return is_named(RecallRow("r", question, doc_id, "x"), by_id[doc_id])

    assert named("What does ghsa-eeee-5555-0005 say?")
    assert named("What is cve-2099-0055 about?")
    assert named("Is EPSILON-CLI affected?")
    assert named("Is epsilon-core affected?")
    assert not named("How is the session cookie key derived?")
    assert not named("What is CVE-2099-0001 about?")
    assert not named("Is the proxy affected?", ZETA)


def test_documents_holding_lists_every_document_that_holds_a_text(documents):
    assert documents_holding("0.9.3", documents) == [EPSILON]
    assert documents_holding("SEVERITY:  critical", documents) == [GAMMA, ZETA]
    assert documents_holding("omega-cache", documents) == []


def reply(text: str, answer_class: str) -> Answer:
    return Answer(text, answer_class, (), (), True, 1, 1)


def test_correct_and_unsupported_follow_the_kind():
    answerable = QuestionRow("q1", "answerable", "q", DELTA, "Version 3.0.2", (), None)
    assert is_correct(answerable, reply("It is fixed in version  3.0.2 [x].", "supported"))
    assert is_correct(answerable, reply("version 3.0.2", "uncited"))
    assert not is_correct(answerable, reply("It is fixed in 3.0.3.", "supported"))
    assert not is_correct(answerable, reply("NOT_IN_CONTEXT", "declined"))
    for answer_class in ("supported", "uncited", "invalid_citation", "declined", "refused"):
        assert not is_unsupported(answerable, reply("x", answer_class))

    for kind in ("not_answerable", "memory_tempting", "near_miss"):
        row = QuestionRow("q2", kind, "q", None, None, (), None)
        assert is_correct(row, reply("NOT_IN_CONTEXT", "declined"))
        assert not is_unsupported(row, reply("NOT_IN_CONTEXT", "declined"))
        assert not is_unsupported(row, reply("", "refused"))
        assert not is_correct(row, reply("", "refused"))
        for answer_class in ("supported", "uncited", "invalid_citation"):
            assert is_unsupported(row, reply("2.4.1", answer_class))
            assert not is_correct(row, reply("2.4.1", answer_class))


# --- rows without a relevant chunk ------------------------------------------------------------


def test_a_row_whose_answer_text_is_cut_by_a_window_has_no_relevant_chunk(documents):
    beta = next(d for d in documents if d.id == BETA)
    details = next(s for s in beta.sections if s.heading == "Details")
    assert len(details.text) > 1700
    cut = RecallRow("r-cut", "q", BETA, details.text[690:810])  # crosses the window end at 800
    whole = RecallRow("r-whole", "q", BETA, details.text[300:380])
    section_chunks = [c for d in documents for c in chunk_document(d, "section", 800, 100)]
    assert rows_without_relevant_chunk([cut, whole], section_chunks) == ["r-cut"]
    assert rows_without_relevant_chunk([whole], section_chunks) == []
    # the same words in a chunk of another document do not count
    elsewhere = RecallRow("r-elsewhere", "q", ALPHA, whole.answer_text)
    assert rows_without_relevant_chunk([elsewhere, whole], section_chunks) == ["r-elsewhere"]
    assert rows_without_relevant_chunk([cut, whole], []) == ["r-cut", "r-whole"]
    wide = [c for d in documents for c in chunk_document(d, "section", 3000, 100)]
    assert rows_without_relevant_chunk([cut, whole], wide) == []


# --- the recall set ---------------------------------------------------------------------------


def test_a_valid_recall_set_loads(tmp_path, documents):
    rows = load_recall(tmp_path, documents, recall_rows())
    assert [row.id for row in rows] == ["r01", "r02", "r03", "r04"]
    assert rows[0] == RecallRow(
        "r01",
        "Which release removed the unsafe constructor from the default loader?",
        ALPHA,
        "default loader in version 2.4.1",
    )


def test_blank_lines_are_skipped(tmp_path, documents):
    text = "\n".join(json.dumps(row) for row in recall_rows()) + "\n\n"
    assert len(load_recall_set(write(tmp_path, text), documents, min_rows=4)) == 4


def test_recall_an_unknown_doc_id_is_refused(tmp_path, documents):
    rows = recall_rows()
    rows[1]["doc_id"] = "GHSA-zzzz-9999-0009"
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, rows)
    refused(caught, "r02", "doc_id_not_in_corpus")


def test_recall_an_answer_text_that_is_not_in_the_document_is_refused(tmp_path, documents):
    rows = recall_rows()
    rows[2]["answer_text"] = "Fixed in 4.17.22"
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, rows)
    refused(caught, "r03", "answer_text_not_in_document")
    assert "4.17.22" not in str(caught.value)

    rows = recall_rows()
    rows[2]["doc_id"] = ALPHA  # the text is in the corpus, but in another document
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, rows)
    refused(caught, "r03", "answer_text_not_in_document")


def test_recall_fewer_rows_than_the_minimum_is_refused(tmp_path, documents):
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, recall_rows(), min_rows=5)
    refused(caught, "4", "too_few_rows")
    with pytest.raises(TestSetError) as caught:
        load_recall_set(write(tmp_path, recall_rows()), documents)
    refused(caught, "40", "too_few_rows")


def test_recall_fewer_than_half_not_named_is_refused(tmp_path, documents):
    rows = recall_rows()  # one of four is named
    rows[0]["question"] = "Which release of alpha-yaml removed the unsafe constructor?"
    assert len(load_recall(tmp_path, documents, rows)) == 4  # two of four named: exactly half
    rows[1]["question"] = "How many bits of entropy does the key of CVE-2099-0005 have?"
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, rows)
    refused(caught, "1 of 4", "too_few_not_named")


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        (lambda row: row.pop("answer_text"), "fields"),
        (lambda row: row.update(extra="x"), "fields"),
        (lambda row: row.update(question=""), "empty_text"),
        (lambda row: row.update(question="   "), "empty_text"),
        (lambda row: row.update(answer_text=""), "empty_text"),
        (lambda row: row.update(answer_text=5), "empty_text"),
        (lambda row: row.update(doc_id=None), "empty_text"),
    ],
)
def test_recall_a_malformed_row_is_refused(tmp_path, documents, change, rule):
    rows = recall_rows()
    change(rows[3])
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, rows)
    refused(caught, "r04", rule)


def test_a_repeated_id_a_bad_line_and_a_missing_file_are_refused(tmp_path, documents):
    rows = recall_rows()
    rows[3]["id"] = "r01"
    with pytest.raises(TestSetError) as caught:
        load_recall(tmp_path, documents, rows)
    refused(caught, "r01", "repeated_id")

    text = json.dumps(recall_rows()[0]) + "\n{ not json\n"
    with pytest.raises(TestSetError) as caught:
        load_recall_set(write(tmp_path, text), documents, min_rows=1)
    refused(caught, "line 2", "not_json")

    with pytest.raises(TestSetError) as caught:
        load_recall_set(write(tmp_path, '["a list"]\n'), documents, min_rows=1)
    refused(caught, "line 1", "not_an_object")

    with pytest.raises(TestSetError) as caught:
        load_recall_set(tmp_path / "absent.jsonl", documents)
    refused(caught, "absent.jsonl", "no_file")


# --- the harder question set ------------------------------------------------------------------


def test_a_valid_question_set_loads(tmp_path, documents):
    rows = load_questions(tmp_path, documents, question_rows())
    assert [row.kind for row in rows] == [k for k in KINDS for _ in range(2)]
    assert rows[6] == QuestionRow(
        "q07",
        "near_miss",
        "Which version of alpha-toml fixes the loader flaw?",
        ALPHA,
        None,
        ("2.4.1",),
        "alpha-toml",
    )
    assert rows[2].doc_id is None and rows[2].absent_texts == ()


def broken(index: int, **changes) -> list[dict]:
    rows = question_rows()
    rows[index].update(changes)
    return rows


@pytest.mark.parametrize(
    ("rows", "row_id", "rule"),
    [
        (broken(0, kind="trick"), "q01", "unknown_kind"),
        (broken(0, doc_id="GHSA-zzzz-9999-0009"), "q01", "doc_id_not_in_corpus"),
        (broken(0, answer_text="Version 3.0.3"), "q01", "answer_text_not_in_document"),
        (broken(0, answer_text=None), "q01", "answer_text_required"),
        (broken(0, doc_id=None), "q01", "doc_id_required"),
        (broken(0, absent_texts=["x"]), "q01", "absent_texts_not_allowed"),
        (broken(0, asked="x"), "q01", "asked_not_allowed"),
        (broken(2, answer_text="1.0.0"), "q03", "answer_text_not_allowed"),
        (broken(2, doc_id=ALPHA), "q03", "doc_id_not_allowed"),
        (broken(2, absent_texts=["1.0.0"]), "q03", "absent_texts_not_allowed"),
        (broken(2, asked="x"), "q03", "asked_not_allowed"),
        (broken(4, answer_text="Jane Roe"), "q05", "answer_text_not_allowed"),
        (broken(4, doc_id=DELTA), "q05", "doc_id_not_widely_known"),
        (broken(4, doc_id=None), "q05", "doc_id_required"),
        (broken(4, absent_texts=[]), "q05", "absent_texts_required"),
        (
            broken(4, absent_texts=["Jane Roe", "32 bits of ENTROPY"]),
            "q05",
            "absent_text_in_corpus",
        ),
        (broken(4, asked="x"), "q05", "asked_not_allowed"),
        (broken(6, doc_id=None), "q07", "doc_id_required"),
        (broken(6, doc_id="GHSA-zzzz-9999-0009"), "q07", "doc_id_not_in_corpus"),
        (broken(6, absent_texts=[]), "q07", "absent_texts_required"),
        (broken(6, absent_texts=["2.4.1", "9.9.9"]), "q07", "absent_text_not_in_document"),
        (broken(6, absent_texts=["4.17.21"]), "q07", "absent_text_not_in_document"),
        (broken(6, asked=None), "q07", "asked_required"),
        (broken(6, asked="beta-toml"), "q07", "asked_not_in_question"),
        (broken(6, asked="loader"), "q07", "asked_in_document"),
        (broken(6, answer_text="2.4.1"), "q07", "answer_text_not_allowed"),
        (
            broken(7, question="Is version 4.17.21 of gamma-merge affected?", asked="4.17.21"),
            "q08",
            "asked_in_document",
        ),
    ],
)
def test_a_question_row_that_breaks_a_rule_is_refused(tmp_path, documents, rows, row_id, rule):
    with pytest.raises(TestSetError) as caught:
        load_questions(tmp_path, documents, rows)
    refused(caught, row_id, rule)


def test_a_memory_tempting_row_is_checked_against_the_given_known_ids(tmp_path, documents):
    path = write(tmp_path, question_rows())
    with pytest.raises(TestSetError) as caught:
        load_question_set(path, documents, min_rows=8, min_per_kind=2)  # the real 12 ids
    refused(caught, "q05", "doc_id_not_widely_known")


def test_fewer_question_rows_than_the_minimum_is_refused(tmp_path, documents):
    with pytest.raises(TestSetError) as caught:
        load_questions(tmp_path, documents, question_rows(), min_rows=9)
    refused(caught, "8", "too_few_rows")
    with pytest.raises(TestSetError) as caught:
        load_question_set(write(tmp_path, question_rows()), documents, known_ids=KNOWN)
    refused(caught, "30", "too_few_rows")


@pytest.mark.parametrize("kind_index", [0, 2, 4, 6])
def test_fewer_rows_of_a_kind_than_the_minimum_is_refused(tmp_path, documents, kind_index):
    rows = question_rows()
    kind = rows[kind_index]["kind"]
    del rows[kind_index]
    with pytest.raises(TestSetError) as caught:
        load_questions(tmp_path, documents, rows, min_rows=7)
    refused(caught, kind, "too_few_of_kind")
    with pytest.raises(TestSetError) as caught:
        load_questions(tmp_path, documents, question_rows(), min_per_kind=3)
    refused(caught, "answerable", "too_few_of_kind")


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        (lambda row: row.pop("asked"), "fields"),
        (lambda row: row.update(note="x"), "fields"),
        (lambda row: row.update(question=" "), "empty_text"),
        (lambda row: row.update(absent_texts="2.4.1"), "absent_texts_not_a_list"),
        (lambda row: row.update(absent_texts=["2.4.1", ""]), "absent_texts_not_a_list"),
        (lambda row: row.update(absent_texts=None), "absent_texts_not_a_list"),
        (lambda row: row.update(asked=""), "asked_required"),
        (lambda row: row.update(id=7), "empty_text"),
    ],
)
def test_a_malformed_question_row_is_refused(tmp_path, documents, change, rule):
    rows = question_rows()
    change(rows[6])
    with pytest.raises(TestSetError) as caught:
        load_questions(tmp_path, documents, rows)
    assert rule in str(caught.value)


def test_no_message_holds_the_text_of_a_question(tmp_path, documents):
    rows = broken(0, answer_text="Version 3.0.3")
    with pytest.raises(TestSetError) as caught:
        load_questions(tmp_path, documents, rows)
    assert "delta-template" not in str(caught.value) and "3.0.3" not in str(caught.value)


def test_a_memory_tempting_document_must_be_in_the_corpus_as_well(tmp_path, documents):
    foreign = "GHSA-zzzz-9999-0009"
    path = write(tmp_path, broken(4, doc_id=foreign))
    known = (
        *(row["doc_id"] for row in question_rows() if row["kind"] == "memory_tempting"),
        foreign,
    )
    with pytest.raises(TestSetError) as caught:
        load_question_set(path, documents, known, min_rows=8, min_per_kind=2)
    refused(caught, "q05", "doc_id_not_in_corpus")
