"""US2, SC-003: fixed windows and sections, with ids that are stable and change with the text
(FR-004, FR-005, FR-006)."""

import dataclasses
import hashlib
from pathlib import Path

import pytest

from ragpipe.chunk import (
    Chunk,
    chunk_document,
    document_text,
    embedding_text,
    fixed_chunks,
    section_chunks,
)
from ragpipe.parse import Document, Section, load_corpus

ALPHA = "GHSA-aaaa-1111-0001"
BETA = "GHSA-bbbb-2222-0002"
SIZES = [(800, 100), (200, 50), (120, 0), (64, 63), (1, 0)]


@pytest.fixture
def documents(corpus_dir: Path) -> dict[str, Document]:
    return {document.id: document for document in load_corpus(corpus_dir, 1_000_000)[0]}


def make_document(*sections: tuple[str, str], doc_id: str = ALPHA) -> Document:
    return Document(
        id=doc_id,
        title="A title",
        sections=tuple(Section(heading, text) for heading, text in sections),
        severity="high",
        ecosystem="pypi",
        packages=("alpha-yaml",),
        cve_ids=("CVE-2099-0001",),
        published="2026-12-01T09:30:00Z",
    )


def rebuilt(chunks: list[Chunk], size: int, overlap: int) -> str:
    """The text that a run of windows stands for: each window adds what is past the overlap."""
    text = chunks[0].text
    for chunk in chunks[1:]:
        text += chunk.text[overlap:]
    return text


# --- the document text of the fixed strategy ---


def test_the_document_text_is_heading_and_text_with_a_blank_line_between_sections():
    document = make_document(("Overview", "One."), ("Impact", "Two.\nThree."))

    assert document_text(document) == "Overview\nOne.\n\nImpact\nTwo.\nThree."


# --- fixed ---


@pytest.mark.parametrize(("size", "overlap"), SIZES)
def test_fixed_every_chunk_is_within_the_size_and_none_is_empty(documents, size, overlap):
    for document in documents.values():
        chunks = fixed_chunks(document, size, overlap)

        assert chunks
        assert all(0 < len(chunk.text) <= size for chunk in chunks)
        assert all(len(chunk.text) == size for chunk in chunks[:-1])


@pytest.mark.parametrize(("size", "overlap"), SIZES)
def test_fixed_neighbours_share_exactly_the_overlap(documents, size, overlap):
    for document in documents.values():
        chunks = fixed_chunks(document, size, overlap)

        for before, after in zip(chunks, chunks[1:], strict=False):
            assert before.text[size - overlap :] == after.text[:overlap]


@pytest.mark.parametrize(("size", "overlap"), SIZES)
def test_fixed_the_windows_give_back_every_character_of_the_document(documents, size, overlap):
    for document in documents.values():
        chunks = fixed_chunks(document, size, overlap)

        assert rebuilt(chunks, size, overlap) == document_text(document)


def test_fixed_windows_start_every_size_minus_overlap_characters(documents):
    text = document_text(documents[BETA])

    chunks = fixed_chunks(documents[BETA], 800, 100)

    assert len(chunks) > 2
    assert all(chunk.text == text[i * 700 : i * 700 + 800] for i, chunk in enumerate(chunks))


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        (800, 1),  # one full window
        (801, 2),  # one character past the first window
        (1500, 2),  # the second window ends exactly at the end
        (1501, 3),
        (850, 2),
        (100, 1),
    ],
)
def test_fixed_no_last_window_lies_inside_the_one_before(length: int, expected: int):
    # "Overview\n" is 9 characters, so the section text fills the rest.
    document = make_document(("Overview", "x" * (length - 9)))
    assert len(document_text(document)) == length

    chunks = fixed_chunks(document, 800, 100)

    assert len(chunks) == expected
    assert rebuilt(chunks, 800, 100) == document_text(document)
    # The last window reaches the end, and the one before it does not.
    assert (len(chunks) - 1) * 700 + len(chunks[-1].text) == length
    if len(chunks) > 1:
        assert (len(chunks) - 2) * 700 + 800 < length


def test_fixed_a_chunk_carries_the_heading_of_the_section_in_which_it_starts():
    document = make_document(("Overview", "a" * 30), ("Impact", "b" * 30), ("Patches", "c" * 30))
    text = document_text(document)

    chunks = fixed_chunks(document, 20, 5)

    starts = {"Overview": 0, "Impact": text.index("Impact"), "Patches": text.index("Patches")}
    for position, chunk in enumerate(chunks):
        start = position * 15
        expected = max((s, heading) for heading, s in starts.items() if s <= start)[1]
        assert chunk.section == expected
    assert {chunk.section for chunk in chunks} == {"Overview", "Impact", "Patches"}


def test_fixed_a_window_can_hold_text_of_two_sections(documents):
    chunks = fixed_chunks(documents[ALPHA], 800, 100)

    assert chunks[0].section == "Overview"
    assert chunks[0].text.startswith("Overview\n")
    assert "\n\nDetails\n" in chunks[0].text


# --- section ---


@pytest.mark.parametrize(("size", "overlap"), SIZES)
def test_section_no_chunk_holds_text_of_two_sections(documents, size, overlap):
    for document in documents.values():
        chunks = section_chunks(document, size, overlap)
        by_heading: dict[str, list[Chunk]] = {}
        for chunk in chunks:
            by_heading.setdefault(chunk.section, []).append(chunk)

        assert list(by_heading) == [section.heading for section in document.sections]
        for section in document.sections:
            pieces = by_heading[section.heading]
            assert all(0 < len(piece.text) <= size for piece in pieces)
            assert all(piece.text in section.text for piece in pieces)
            assert rebuilt(pieces, size, overlap) == section.text


def test_section_a_section_within_the_size_is_one_chunk_with_its_text(documents):
    chunks = section_chunks(documents[ALPHA], 800, 100)

    assert [chunk.section for chunk in chunks] == [
        "Overview",
        "Details",
        "Impact",
        "Patches",
        "Workarounds",
    ]
    assert [chunk.text for chunk in chunks] == [s.text for s in documents[ALPHA].sections]
    assert [chunk.position for chunk in chunks] == [0, 1, 2, 3, 4]


def test_section_a_section_over_the_size_is_cut_into_windows(documents):
    beta = documents[BETA]
    details = beta.sections[1].text
    assert len(details) > 2000

    chunks = [chunk for chunk in section_chunks(beta, 800, 100) if chunk.section == "Details"]

    assert len(chunks) > 1
    assert all(chunk.text == details[i * 700 : i * 700 + 800] for i, chunk in enumerate(chunks))
    assert rebuilt(chunks, 800, 100) == details
    assert all(chunk.section == "Details" for chunk in chunks)


def test_section_two_sections_with_the_same_heading_stay_apart():
    document = make_document(("Overview", "first"), ("Overview", "second"))

    chunks = section_chunks(document, 800, 100)

    assert [(chunk.section, chunk.text) for chunk in chunks] == [
        ("Overview", "first"),
        ("Overview", "second"),
    ]


# --- both: the chunk and its id ---


@pytest.mark.parametrize("strategy", ["fixed", "section"])
def test_a_chunk_carries_its_position_and_the_metadata_of_its_document(documents, strategy):
    document = documents[ALPHA]

    chunks = chunk_document(document, strategy, 200, 20)

    assert [chunk.position for chunk in chunks] == list(range(len(chunks)))
    for chunk in chunks:
        assert chunk.doc_id == ALPHA
        assert chunk.title == document.title
        assert chunk.severity == "high"
        assert chunk.ecosystem == "pypi"
        assert chunk.cve_ids == ("CVE-2099-0001",)
        assert chunk.published == "2026-12-01T09:30:00Z"
        assert chunk.section in [section.heading for section in document.sections]
        with pytest.raises(dataclasses.FrozenInstanceError):
            chunk.text = "changed"


@pytest.mark.parametrize("strategy", ["fixed", "section"])
def test_the_id_is_document_position_and_eight_hex_of_a_hash(documents, strategy):
    chunk = chunk_document(documents[BETA], strategy, 800, 100)[1]

    payload = "\x1f".join([strategy, "800", "100", BETA, "1", chunk.text])
    expected = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]
    assert chunk.id == f"{BETA}#1-{expected}"


@pytest.mark.parametrize("strategy", ["fixed", "section"])
def test_ids_are_equal_on_two_runs(corpus_dir: Path, strategy):
    first = load_corpus(corpus_dir, 1_000_000)[0]
    second = load_corpus(corpus_dir, 1_000_000)[0]

    for one, two in zip(first, second, strict=True):
        assert chunk_document(one, strategy, 800, 100) == chunk_document(two, strategy, 800, 100)


@pytest.mark.parametrize("strategy", ["fixed", "section"])
def test_one_changed_character_changes_the_id_of_its_chunk_only(strategy):
    before = make_document(("Overview", "a" * 50), ("Impact", "b" * 50))
    after = make_document(("Overview", "a" * 50), ("Impact", "b" * 49 + "c"))

    old = chunk_document(before, strategy, 60, 10)
    new = chunk_document(after, strategy, 60, 10)

    assert len(old) == len(new)
    changed = [i for i, (one, two) in enumerate(zip(old, new, strict=True)) if one.id != two.id]
    assert changed == [i for i, (one, two) in enumerate(zip(old, new, strict=True)) if one != two]
    assert changed and changed[-1] == len(old) - 1
    assert old[0].id == new[0].id


def test_the_id_differs_when_the_strategy_the_size_or_the_overlap_changes():
    # One short section: both strategies cut the same text at position 0.
    document = make_document(("Overview", "short text"))
    base = section_chunks(document, 800, 100)[0]

    assert base.text == "short text"
    ids = {
        base.id,
        section_chunks(document, 801, 100)[0].id,
        section_chunks(document, 800, 99)[0].id,
        chunk_document(make_document(("Overview", "short text"), doc_id=BETA), "section", 800, 100)[
            0
        ].id,
    }
    assert len(ids) == 4
    fixed = fixed_chunks(make_document(("", "short text")), 800, 100)[0]
    assert fixed.text == "\nshort text"
    same_text = make_document(("Overview", "\nshort text"))
    assert section_chunks(same_text, 800, 100)[0].id != fixed.id


@pytest.mark.parametrize("strategy", ["fixed", "section"])
def test_ids_are_unique_within_a_document_that_repeats_a_paragraph(strategy):
    # 70 characters, six times: with windows of 70 the same text comes back at several places.
    paragraph = "The same paragraph, word for word, repeated with nothing between them."
    assert len(paragraph) == 70
    document = make_document(("Overview", paragraph * 6))

    chunks = chunk_document(document, strategy, 70, 0)

    assert len({chunk.text for chunk in chunks}) < len(chunks)
    assert len({chunk.id for chunk in chunks}) == len(chunks)


def test_ids_are_unique_across_the_corpus(documents):
    for strategy in ("fixed", "section"):
        ids = [
            chunk.id
            for document in documents.values()
            for chunk in chunk_document(document, strategy, 800, 100)
        ]

        assert len(ids) == len(set(ids))


def test_chunk_document_picks_the_strategy(documents):
    document = documents[BETA]

    assert chunk_document(document, "fixed", 800, 100) == fixed_chunks(document, 800, 100)
    assert chunk_document(document, "section", 800, 100) == section_chunks(document, 800, 100)
    assert fixed_chunks(document, 800, 100) != section_chunks(document, 800, 100)


def test_an_unknown_strategy_is_refused(documents):
    with pytest.raises(ValueError, match="strategy"):
        chunk_document(documents[ALPHA], "sentence", 800, 100)


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (100, 100), (100, 101), (100, -1), (-5, -6)])
def test_a_size_that_is_not_over_the_overlap_is_refused(documents, size, overlap):
    for strategy in ("fixed", "section"):
        with pytest.raises(ValueError, match="size"):
            chunk_document(documents[ALPHA], strategy, size, overlap)


def test_the_embedding_text_is_title_heading_and_text(documents):
    chunk = section_chunks(documents[ALPHA], 800, 100)[3]

    assert embedding_text(chunk) == (
        "Arbitrary code execution in alpha-yaml through load_all\n"
        "Patches\n"
        "The unsafe constructor was removed from the default loader in version 2.4.1."
    )
