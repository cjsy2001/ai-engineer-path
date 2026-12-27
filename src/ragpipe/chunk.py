"""Cut a parsed document into chunks, two ways (FR-004, FR-005, FR-006).

Sizes are in characters. Both strategies are pure functions of the document and the settings:
the same input gives the same chunks and the same ids on any machine.
"""

import hashlib
from dataclasses import dataclass

from ragpipe.parse import Document

STRATEGIES = ("fixed", "section")
UNIT_SEPARATOR = "\x1f"
SECTION_GAP = "\n\n"


@dataclass(frozen=True)
class Chunk:
    """One piece of a document: the unit that is embedded, searched, reranked, sent and cited."""

    id: str
    doc_id: str
    position: int
    section: str
    text: str
    title: str
    severity: str
    ecosystem: str
    cve_ids: tuple[str, ...]
    published: str


def document_text(document: Document) -> str:
    """The sections as `heading\\ntext`, with a blank line between sections."""
    return SECTION_GAP.join(f"{section.heading}\n{section.text}" for section in document.sections)


def embedding_text(chunk: Chunk) -> str:
    """What is embedded, reranked and searched by keyword: title, heading and text."""
    return f"{chunk.title}\n{chunk.section}\n{chunk.text}"


def chunk_id(strategy: str, size: int, overlap: int, doc_id: str, position: int, text: str) -> str:
    """`<doc_id>#<position>-<8 hex>`: the hash covers the settings, the place and the text."""
    payload = UNIT_SEPARATOR.join([strategy, str(size), str(overlap), doc_id, str(position), text])
    return f"{doc_id}#{position}-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:8]}"


def _check(size: int, overlap: int) -> None:
    if not size > overlap >= 0:
        raise ValueError("the chunk size must be greater than the overlap, which must be 0 or more")


def _windows(text: str, size: int, overlap: int) -> list[tuple[int, str]]:
    """Windows of `size` characters that start every `size - overlap` characters.

    A last window that would lie wholly inside the one before it is not produced.
    """
    windows: list[tuple[int, str]] = []
    start = 0
    while start < len(text):
        windows.append((start, text[start : start + size]))
        if start + size >= len(text):
            break
        start += size - overlap
    return windows


def _chunk(
    document: Document,
    strategy: str,
    size: int,
    overlap: int,
    position: int,
    section: str,
    text: str,
) -> Chunk:
    return Chunk(
        id=chunk_id(strategy, size, overlap, document.id, position, text),
        doc_id=document.id,
        position=position,
        section=section,
        text=text,
        title=document.title,
        severity=document.severity,
        ecosystem=document.ecosystem,
        cve_ids=document.cve_ids,
        published=document.published,
    )


def fixed_chunks(document: Document, size: int, overlap: int) -> list[Chunk]:
    """Windows over the whole document text. A chunk's section is the one its window starts in."""
    _check(size, overlap)
    starts: list[tuple[int, str]] = []
    offset = 0
    for section in document.sections:
        starts.append((offset, section.heading))
        offset += len(section.heading) + 1 + len(section.text) + len(SECTION_GAP)

    chunks: list[Chunk] = []
    current = 0
    for position, (start, text) in enumerate(_windows(document_text(document), size, overlap)):
        while current + 1 < len(starts) and starts[current + 1][0] <= start:
            current += 1
        chunks.append(_chunk(document, "fixed", size, overlap, position, starts[current][1], text))
    return chunks


def section_chunks(document: Document, size: int, overlap: int) -> list[Chunk]:
    """Each section alone: one chunk when it fits, windows inside it when it does not."""
    _check(size, overlap)
    chunks: list[Chunk] = []
    for section in document.sections:
        for _, text in _windows(section.text, size, overlap):
            chunks.append(
                _chunk(document, "section", size, overlap, len(chunks), section.heading, text)
            )
    return chunks


def chunk_document(document: Document, strategy: str, size: int, overlap: int) -> list[Chunk]:
    if strategy == "fixed":
        return fixed_chunks(document, size, overlap)
    if strategy == "section":
        return section_chunks(document, size, overlap)
    raise ValueError(f"unknown chunking strategy: expected one of {', '.join(STRATEGIES)}")
