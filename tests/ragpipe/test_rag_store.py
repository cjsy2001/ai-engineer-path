"""The index: one SQLite file with a `vec0` table (FR-008 to FR-011, FR-013; SC-004, SC-005)."""

import dataclasses
import json
import math
import sqlite3
from pathlib import Path

import pytest
import sqlite_vec

from ragpipe.chunk import Chunk, chunk_document, embedding_text
from ragpipe.embed import FakeEmbedder
from ragpipe.errors import (
    IndexCorruptError,
    IndexMismatchError,
    IndexNotBuiltError,
    InvalidFilterError,
    InvalidVectorError,
    RagError,
)
from ragpipe.parse import load_corpus
from ragpipe.store import BATCH_SIZE, FILTER_FIELDS, FORMAT_VERSION, BuildReport, VectorIndex

SIZE = 80
OVERLAP = 10
ALPHA = "GHSA-aaaa-1111-0001"
BETA = "GHSA-bbbb-2222-0002"
ZETA = "GHSA-ffff-6666-0006"


def chunks_of(corpus: Path, strategy: str = "section", size: int = SIZE, overlap: int = OVERLAP):
    documents, skipped = load_corpus(corpus, 1_000_000)
    assert not skipped
    return [c for d in documents for c in chunk_document(d, strategy, size, overlap)]


def raw(path: Path) -> sqlite3.Connection:
    """A second connection to the file, opened the way the store opens it."""
    db = sqlite3.connect(path)
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    return db


def ids_in(path: Path, table: str) -> list[str]:
    db = raw(path)
    try:
        return sorted(row[0] for row in db.execute(f"select chunk_id from {table}"))
    finally:
        db.close()


def rows_in(path: Path) -> dict[str, tuple]:
    db = raw(path)
    try:
        chunk_rows = {row[0]: row for row in db.execute("select * from chunks")}
        vectors = dict(db.execute("select chunk_id, embedding from vectors"))
        return {key: (chunk_rows[key], vectors[key]) for key in chunk_rows}
    finally:
        db.close()


def meta_in(path: Path) -> dict[str, str]:
    db = sqlite3.connect(path)
    try:
        return dict(db.execute("select key, value from meta"))
    finally:
        db.close()


def set_meta(path: Path, key: str, value: str) -> None:
    db = sqlite3.connect(path)
    with db:
        db.execute("update meta set value = ? where key = ?", (value, key))
    db.close()


def cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return 1 - dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


class CountingEmbedder(FakeEmbedder):
    """The fake embedder, counting the texts it was given and failing on a chosen batch."""

    def __init__(self, fail_on_call: int | None = None) -> None:
        super().__init__()
        self.calls: list[int] = []
        self.fail_on_call = fail_on_call

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(len(texts))
        if self.fail_on_call is not None and len(self.calls) == self.fail_on_call:
            raise RuntimeError("the embedder stopped")
        return super().embed_documents(texts)


class FixedVectorEmbedder(FakeEmbedder):
    """Returns the fake vectors with one of them replaced."""

    def __init__(self, bad: list[float] | None, drop: bool = False) -> None:
        super().__init__()
        self.bad = bad
        self.drop = drop

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = super().embed_documents(texts)
        if self.drop:
            return vectors[:-1]
        vectors[1] = self.bad
        return vectors


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "index" / "section.db"


@pytest.fixture
def chunks(corpus_dir: Path) -> list[Chunk]:
    return chunks_of(corpus_dir)


@pytest.fixture
def built(path: Path, chunks: list[Chunk], fake_embedder: FakeEmbedder) -> VectorIndex:
    index = VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP)
    index.sync(chunks, fake_embedder)
    yield index
    index.close()


# --- create and build -------------------------------------------------------------------------


def test_the_fixture_corpus_gives_more_than_two_batches(chunks):
    assert len(chunks) > 2 * BATCH_SIZE
    assert len({c.id for c in chunks}) == len(chunks)


def test_create_writes_the_meta_keys(path, fake_embedder):
    with VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP) as index:
        assert index.count() == 0
    assert meta_in(path) == {
        "format_version": str(FORMAT_VERSION),
        "embedding_model": "fake-64",
        "dimension": "64",
        "strategy": "section",
        "chunk_size": str(SIZE),
        "chunk_overlap": str(OVERLAP),
    }
    assert FORMAT_VERSION == 1


def test_create_makes_the_index_directory(path, fake_embedder):
    assert not path.parent.exists()
    VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP).close()
    assert path.is_file()


def test_create_refuses_a_file_that_is_already_there(path, fake_embedder, built):
    with pytest.raises(FileExistsError):
        VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP)
    assert built.count() > 0


def test_create_refuses_an_unknown_strategy_and_a_bad_dimension(path, fake_embedder):
    with pytest.raises(ValueError):
        VectorIndex.create(path, fake_embedder, "paragraph", SIZE, OVERLAP)
    with pytest.raises(ValueError):
        VectorIndex.create(path, FakeEmbedder(dimension=0), "section", SIZE, OVERLAP)
    assert not path.exists()


def test_the_first_build_adds_every_chunk(path, chunks, fake_embedder):
    with VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP) as index:
        report = index.sync(chunks, fake_embedder)
        assert isinstance(report, BuildReport)
        assert (report.added, report.kept, report.removed) == (len(chunks), 0, 0)
        assert report.documents == 6
        assert report.seconds >= 0
        assert index.count() == len(chunks)
    expected = sorted(c.id for c in chunks)
    assert ids_in(path, "chunks") == expected
    assert ids_in(path, "vectors") == expected


def test_a_chunk_comes_back_as_it_went_in(built, chunks):
    stored = {chunk.id: chunk for chunk in built.chunks()}
    assert stored == {chunk.id: chunk for chunk in chunks}
    assert [c.id for c in built.chunks()] == sorted(stored)
    two_cves = [c for c in chunks if len(c.cve_ids) == 2]
    assert two_cves and isinstance(stored[two_cves[0].id].cve_ids, tuple)


def test_the_stored_vector_is_the_vector_of_the_embedding_text(built, chunks, fake_embedder):
    vectors = dict(built.vectors())
    assert sorted(vectors) == sorted(c.id for c in chunks)
    for chunk in chunks[:10]:
        expected = fake_embedder.embed_documents([embedding_text(chunk)])[0]
        assert vectors[chunk.id] == pytest.approx(expected, abs=1e-6)


def test_the_build_embeds_in_batches_of_32(path, chunks):
    embedder = CountingEmbedder()
    with VectorIndex.create(path, embedder, "section", SIZE, OVERLAP) as index:
        index.sync(chunks, embedder)
    assert BATCH_SIZE == 32
    assert sum(embedder.calls) == len(chunks)
    assert embedder.calls[:-1] == [32] * (len(chunks) // 32)
    assert 0 < embedder.calls[-1] <= 32


def test_a_second_build_adds_nothing_and_embeds_nothing(path, built, chunks):
    before = rows_in(path)
    embedder = CountingEmbedder()
    report = built.sync(chunks, embedder)
    assert (report.added, report.kept, report.removed) == (0, len(chunks), 0)
    assert embedder.calls == []
    assert rows_in(path) == before


def test_a_changed_and_a_removed_document_touch_only_their_own_rows(
    path, built, chunks, corpus_dir, fake_embedder
):
    before = rows_in(path)
    record = json.loads((corpus_dir / f"{ALPHA}.json").read_text(encoding="utf-8"))
    record["details"] = record["details"].replace("## Impact", "## Impact\n\nA new first sentence.")
    (corpus_dir / f"{ALPHA}.json").write_text(json.dumps(record), encoding="utf-8")
    (corpus_dir / f"{ZETA}.json").unlink()
    changed = chunks_of(corpus_dir)

    old_ids, new_ids = {c.id for c in chunks}, {c.id for c in changed}
    assert {c.doc_id for c in chunks if c.id in old_ids - new_ids} == {ALPHA, ZETA}
    assert {c.doc_id for c in changed if c.id in new_ids - old_ids} == {ALPHA}

    embedder = CountingEmbedder()
    report = built.sync(changed, embedder)
    assert report.added == len(new_ids - old_ids) > 0
    assert report.removed == len(old_ids - new_ids) > report.added
    assert report.kept == len(new_ids & old_ids) > 0
    assert report.documents == 5
    assert sum(embedder.calls) == report.added

    after = rows_in(path)
    assert sorted(after) == sorted(new_ids)
    assert ids_in(path, "vectors") == sorted(new_ids)
    for key in new_ids & old_ids:
        assert after[key] == before[key]
    assert built.nearest(fake_embedder.embed_query("proxy"), 50, {"doc_id": ZETA}) == []


def test_changed_chunk_settings_replace_every_chunk_and_rewrite_the_meta(
    path, built, chunks, corpus_dir, fake_embedder
):
    other = chunks_of(corpus_dir, "fixed", 300, 30)
    report = built.sync(other, fake_embedder, strategy="fixed", size=300, overlap=30)
    assert (report.added, report.kept, report.removed) == (len(other), 0, len(chunks))
    assert ids_in(path, "chunks") == sorted(c.id for c in other)
    assert ids_in(path, "vectors") == sorted(c.id for c in other)
    meta = meta_in(path)
    assert (meta["strategy"], meta["chunk_size"], meta["chunk_overlap"]) == ("fixed", "300", "30")
    assert (meta["embedding_model"], meta["dimension"], meta["format_version"]) == (
        "fake-64",
        "64",
        "1",
    )
    assert built.meta()["strategy"] == "fixed"


def test_sync_without_settings_leaves_the_meta_alone(path, built, chunks, fake_embedder):
    before = meta_in(path)
    built.sync(chunks[:5], fake_embedder)
    assert meta_in(path) == before


def test_sync_refuses_two_chunks_with_one_id(path, chunks, fake_embedder):
    with VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP) as index:
        with pytest.raises(ValueError):
            index.sync([chunks[0], chunks[1], chunks[0]], fake_embedder)
        assert index.count() == 0


def test_sync_refuses_an_embedder_that_is_not_the_one_of_the_index(path, built, chunks):
    other = FakeEmbedder()
    other.name = "other-64"
    with pytest.raises(IndexMismatchError) as caught:
        built.sync(chunks, other)
    assert caught.value.key == "embedding_model"
    with pytest.raises(IndexMismatchError) as caught:
        built.sync(chunks, FakeEmbedder(dimension=32))
    assert caught.value.key in ("embedding_model", "dimension")
    assert built.count() == len(chunks)


# --- an interrupted build ---------------------------------------------------------------------


def test_an_interrupted_build_keeps_whole_batches_and_the_next_adds_the_rest(path, chunks):
    failing = CountingEmbedder(fail_on_call=2)
    index = VectorIndex.create(path, failing, "section", SIZE, OVERLAP)
    with pytest.raises(RuntimeError, match="the embedder stopped"):
        index.sync(chunks, failing)
    first_batch = sorted(c.id for c in chunks[:BATCH_SIZE])
    assert ids_in(path, "chunks") == first_batch
    assert ids_in(path, "vectors") == first_batch
    index.close()

    again = CountingEmbedder()
    with VectorIndex.open(path, again) as index:
        report = index.sync(chunks, again)
    assert (report.added, report.kept, report.removed) == (len(chunks) - BATCH_SIZE, BATCH_SIZE, 0)
    assert sum(again.calls) == len(chunks) - BATCH_SIZE
    assert ids_in(path, "chunks") == ids_in(path, "vectors") == sorted(c.id for c in chunks)


def test_a_failure_while_writing_a_batch_rolls_the_whole_batch_back(path, chunks, fake_embedder):
    """A row that cannot be inserted into `vectors` must not leave its batch in `chunks`."""
    index = VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP)
    index.sync(chunks[:BATCH_SIZE], fake_embedder)
    first_batch = sorted(c.id for c in chunks[:BATCH_SIZE])
    # Put a vector row in the way of the last chunk of the second batch.
    blocker = chunks[2 * BATCH_SIZE - 1]
    db = raw(path)
    with db:
        db.execute(
            "insert into vectors (chunk_id, embedding, doc_id, severity, ecosystem) "
            "values (?, ?, 'x', 'x', 'x')",
            (blocker.id, sqlite_vec.serialize_float32([1.0] * 64)),
        )
    db.close()

    with pytest.raises(sqlite3.Error):
        index.sync(chunks, fake_embedder)
    index.close()
    assert ids_in(path, "chunks") == first_batch
    assert ids_in(path, "vectors") == sorted([*first_batch, blocker.id])


# --- vectors that are refused -----------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        [0.0] * 64,
        [0.1] * 63,
        [0.1] * 65,
        [float("nan")] + [0.1] * 63,
        [float("inf")] + [0.1] * 63,
        [],
    ],
    ids=["zero", "short", "long", "nan", "inf", "empty"],
)
def test_a_bad_vector_is_refused_and_nothing_is_written(path, chunks, bad):
    embedder = FixedVectorEmbedder(bad)
    with VectorIndex.create(path, embedder, "section", SIZE, OVERLAP) as index:
        with pytest.raises(InvalidVectorError) as caught:
            index.sync(chunks[:10], embedder)
        assert index.count() == 0
    assert ids_in(path, "chunks") == []
    assert ids_in(path, "vectors") == []
    assert chunks[1].text not in str(caught.value)


def test_a_wrong_number_of_vectors_is_refused(path, chunks):
    embedder = FixedVectorEmbedder(None, drop=True)
    with VectorIndex.create(path, embedder, "section", SIZE, OVERLAP) as index:
        with pytest.raises(InvalidVectorError):
            index.sync(chunks[:10], embedder)
        assert index.count() == 0


@pytest.mark.parametrize(
    "bad", [[0.0] * 64, [0.1] * 10, [float("nan")] * 64], ids=["zero", "short", "nan"]
)
def test_nearest_refuses_a_bad_query_vector(built, bad):
    with pytest.raises(InvalidVectorError):
        built.nearest(bad, 5)


# --- open and its three checks ----------------------------------------------------------------


def test_open_gives_the_built_index(path, built, chunks, fake_embedder):
    built.close()
    with VectorIndex.open(path, fake_embedder) as index:
        assert index.count() == len(chunks)
        assert index.meta()["strategy"] == "section"


def test_a_missing_file_is_not_built_and_is_not_created(path, fake_embedder):
    with pytest.raises(IndexNotBuiltError) as caught:
        VectorIndex.open(path, fake_embedder)
    assert not path.exists()
    assert not path.parent.exists()
    assert "section.db" in str(caught.value)


def test_a_directory_in_place_of_the_file_is_not_built(path, fake_embedder):
    path.mkdir(parents=True)
    with pytest.raises(IndexNotBuiltError):
        VectorIndex.open(path, fake_embedder)


@pytest.mark.parametrize(
    ("key", "value", "configured"),
    [
        ("embedding_model", "BAAI/bge-base-en-v1.5", "fake-64"),
        ("dimension", "768", "64"),
        ("format_version", "2", "1"),
    ],
)
def test_open_names_the_key_that_differs(path, built, fake_embedder, key, value, configured):
    built.close()
    set_meta(path, key, value)
    with pytest.raises(IndexMismatchError) as caught:
        VectorIndex.open(path, fake_embedder)
    error = caught.value
    assert (error.key, error.stored, error.configured) == (key, value, configured)
    assert key in str(error)


def test_open_with_another_embedder_names_the_model(path, built):
    built.close()

    other = FakeEmbedder()
    other.name = "other-model"
    with pytest.raises(IndexMismatchError) as caught:
        VectorIndex.open(path, other)
    assert (caught.value.key, caught.value.stored, caught.value.configured) == (
        "embedding_model",
        "fake-64",
        "other-model",
    )


def test_a_text_file_is_corrupt(path, fake_embedder):
    path.parent.mkdir(parents=True)
    path.write_text("this is not a database\n" * 200, encoding="utf-8")
    with pytest.raises(IndexCorruptError) as caught:
        VectorIndex.open(path, fake_embedder)
    assert "not a database" not in path.read_text(encoding="utf-8")[:0]
    assert "section.db" in str(caught.value)


def test_an_empty_file_is_corrupt(path, fake_embedder):
    path.parent.mkdir(parents=True)
    path.write_bytes(b"")
    with pytest.raises(IndexCorruptError):
        VectorIndex.open(path, fake_embedder)


def test_a_database_with_other_tables_is_corrupt(path, fake_embedder):
    path.parent.mkdir(parents=True)
    db = sqlite3.connect(path)
    with db:
        db.execute("create table notes (id integer primary key, body text)")
        db.execute("insert into notes (body) values ('hello')")
    db.close()
    with pytest.raises(IndexCorruptError) as caught:
        VectorIndex.open(path, fake_embedder)
    assert "no table meta, chunks, vectors" in str(caught.value)


def test_a_database_with_only_a_meta_table_is_corrupt(path, fake_embedder):
    path.parent.mkdir(parents=True)
    db = sqlite3.connect(path)
    with db:
        db.execute("create table meta (key text primary key, value text not null)")
        db.executemany(
            "insert into meta values (?, ?)",
            [("format_version", "1"), ("embedding_model", "fake-64"), ("dimension", "64")],
        )
    db.close()
    with pytest.raises(IndexCorruptError) as caught:
        VectorIndex.open(path, fake_embedder)
    assert "no table chunks, vectors" in str(caught.value)


@pytest.mark.parametrize("key", ["format_version", "embedding_model", "dimension", "strategy"])
def test_a_missing_meta_key_is_corrupt(path, built, fake_embedder, key):
    built.close()
    db = sqlite3.connect(path)
    with db:
        db.execute("delete from meta where key = ?", (key,))
    db.close()
    with pytest.raises(IndexCorruptError) as caught:
        VectorIndex.open(path, fake_embedder)
    assert key in str(caught.value)


def test_a_chunk_without_its_vector_is_corrupt(path, built, chunks, fake_embedder):
    built.close()
    db = raw(path)
    with db:
        db.execute("delete from vectors where chunk_id = ?", (chunks[0].id,))
    db.close()
    with pytest.raises(IndexCorruptError):
        VectorIndex.open(path, fake_embedder)


def test_every_store_error_is_a_rag_error():
    for error in (IndexCorruptError, IndexMismatchError, IndexNotBuiltError, InvalidVectorError):
        assert issubclass(error, RagError)


# --- the connection ---------------------------------------------------------------------------


def test_trusted_schema_is_off_and_no_extension_can_be_loaded(path, built, fake_embedder):
    built.close()
    for index in (
        VectorIndex.open(path, fake_embedder),
        VectorIndex.create(path.with_name("fixed.db"), fake_embedder, "fixed", SIZE, OVERLAP),
    ):
        connection = index._db
        assert connection.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        with pytest.raises(sqlite3.OperationalError, match="not authorized"):
            connection.execute("select load_extension('x')")
        assert connection.execute("select vec_version()").fetchone()[0].startswith("v")
        index.close()


def test_a_closed_index_is_closed(path, built):
    built.close()
    built.close()
    with pytest.raises(sqlite3.ProgrammingError):
        built.count()


# --- nearest ----------------------------------------------------------------------------------


QUESTIONS = [
    "yaml loader runs code from a document",
    "request smuggling in the http client",
    "prototype pollution when merging objects",
    "template injection",
    "which versions fix the proxy",
    "cli and core packages",
]


@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("k", [1, 5, 20])
def test_nearest_is_the_plain_cosine_ranking(built, fake_embedder, question, k):
    query = fake_embedder.embed_query(question)
    vectors = built.vectors()
    ranking = sorted((cosine_distance(query, vector), key) for key, vector in vectors)

    found = built.nearest(query, k)
    assert len(found) == k
    # By the distance sqlite-vec gave, then by chunk id. Two vectors whose cosine is equal on paper
    # can differ in the last float32 bit, so the order is checked on the values as returned.
    assert [(d, c.id) for c, d in found] == sorted((d, c.id) for c, d in found)
    for (chunk, distance), (expected_distance, _) in zip(found, ranking, strict=False):
        assert distance == pytest.approx(expected_distance, abs=1e-5)
        assert isinstance(chunk, Chunk)
    # The same ids, up to rows that tie with the k-th distance.
    cut = ranking[k - 1][0]
    surely_in = {key for distance, key in ranking if distance < cut - 1e-5}
    may_be_in = {key for distance, key in ranking if distance <= cut + 1e-5}
    assert surely_in <= {c.id for c, _ in found} <= may_be_in


def test_nearest_on_distinct_distances_gives_the_same_ids_in_the_same_order(path, fake_embedder):
    """With no two equal distances there is one right answer, and it must be given exactly."""
    made = []
    for n in range(1, 11):
        text = "alpha " * n + "beta"  # cosine to "alpha" is n / sqrt(n * n + 1): rises with n
        made.append(
            Chunk(
                id=f"GHSA-test-0000-{n:04d}#0-{n:08x}",
                doc_id=f"GHSA-test-0000-{n:04d}",
                position=0,
                section="Overview",
                text=text,
                title="t",
                severity="high",
                ecosystem="npm",
                cve_ids=(),
                published="2026-01-01T00:00:00Z",
            )
        )
    with VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP) as index:
        index.sync(made, fake_embedder)
        query = fake_embedder.embed_query("alpha")
        ranking = sorted((cosine_distance(query, vector), key) for key, vector in index.vectors())
        distances = [d for d, _ in ranking]
        assert all(b - a > 1e-4 for a, b in zip(distances, distances[1:], strict=False))
        for k in (1, 3, 10, 25):
            found = index.nearest(query, k)
            assert [c.id for c, _ in found] == [key for _, key in ranking[:k]]


def test_equal_distances_come_back_in_chunk_id_order(path, fake_embedder):
    made = [
        Chunk(
            id=f"GHSA-test-0000-000{n}#0-0000000{n}",
            doc_id=f"GHSA-test-0000-000{n}",
            position=0,
            section="Overview",
            text="the same words in every chunk",
            title="t",
            severity="high",
            ecosystem="npm",
            cve_ids=(),
            published="",
        )
        for n in (5, 3, 9, 1, 7)
    ]
    with VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP) as index:
        index.sync(made, fake_embedder)
        found = index.nearest(fake_embedder.embed_query("same words"), 5)
        assert [c.id for c, _ in found] == sorted(c.id for c in made)
        assert len({round(d, 6) for _, d in found}) == 1


def test_nearest_gives_fewer_than_k_when_the_index_is_small(built, chunks, fake_embedder):
    found = built.nearest(fake_embedder.embed_query("yaml"), len(chunks) + 50)
    assert len(found) == len(chunks)


def test_nearest_on_an_empty_index_is_empty(path, fake_embedder):
    with VectorIndex.create(path, fake_embedder, "section", SIZE, OVERLAP) as index:
        assert index.nearest(fake_embedder.embed_query("yaml"), 5) == []
        assert index.nearest(fake_embedder.embed_query("yaml"), 5, {"severity": "high"}) == []


@pytest.mark.parametrize("k", [0, -1, 5000, 1.5, "5", True])
def test_nearest_refuses_a_k_that_is_not_a_count(built, fake_embedder, k):
    with pytest.raises(ValueError):
        built.nearest(fake_embedder.embed_query("yaml"), k)


# --- the filter -------------------------------------------------------------------------------


def test_the_filter_fields_are_the_three_of_the_data_model():
    assert FILTER_FIELDS == ("severity", "ecosystem", "doc_id")


@pytest.mark.parametrize("field", ["severity", "ecosystem", "doc_id"])
def test_each_filter_field_keeps_only_matching_chunks(built, chunks, fake_embedder, field):
    query = fake_embedder.embed_query("a flaw in the parser lets a request through")
    values = sorted({getattr(c, field) for c in chunks})
    assert len(values) >= 2
    seen = 0
    for value in values:
        expected = {c.id for c in chunks if getattr(c, field) == value}
        found = built.nearest(query, len(chunks), {field: value})
        assert {c.id for c, _ in found} == expected
        seen += len(found)
    assert seen == len(chunks)


def test_two_filter_fields_must_both_match(built, chunks, fake_embedder):
    query = fake_embedder.embed_query("a flaw in the parser")
    severity, ecosystem = chunks[0].severity, chunks[0].ecosystem
    expected = {c.id for c in chunks if c.severity == severity and c.ecosystem == ecosystem}
    found = built.nearest(query, len(chunks), {"severity": severity, "ecosystem": ecosystem})
    assert expected and {c.id for c, _ in found} == expected
    other = next(c.ecosystem for c in chunks if c.ecosystem != ecosystem)
    assert built.nearest(query, 5, {"doc_id": chunks[0].doc_id, "ecosystem": other}) == []


def test_a_filter_keeps_the_k_nearest_of_the_matching_chunks(built, chunks, fake_embedder):
    query = fake_embedder.embed_query("upgrade to the fixed version")
    doc_id = BETA
    vectors = dict(built.vectors())
    ranking = sorted(
        (cosine_distance(query, vectors[c.id]), c.id) for c in chunks if c.doc_id == doc_id
    )
    assert len(ranking) > 3
    found = built.nearest(query, 3, {"doc_id": doc_id})
    assert len(found) == 3
    for (_, distance), (expected, _) in zip(found, ranking, strict=False):
        assert distance == pytest.approx(expected, abs=1e-5)


def test_an_empty_filter_is_no_filter(built, fake_embedder):
    query = fake_embedder.embed_query("yaml")
    assert built.nearest(query, 5, {}) == built.nearest(query, 5) == built.nearest(query, 5, None)


def test_a_value_that_matches_nothing_gives_nothing(built, fake_embedder):
    assert built.nearest(fake_embedder.embed_query("yaml"), 5, {"severity": "catastrophic"}) == []


@pytest.mark.parametrize(
    "value",
    [
        "high' OR '1'='1",
        "high'; DROP TABLE chunks; --",
        'high" OR ""="',
        "x') OR 1=1 --",
        "high' UNION SELECT chunk_id, 0 FROM chunks --",
        "%",
        "",
    ],
)
@pytest.mark.parametrize("field", ["severity", "ecosystem", "doc_id"])
def test_sql_text_in_a_filter_value_matches_nothing_and_changes_nothing(
    path, built, fake_embedder, field, value
):
    before = rows_in(path)
    assert built.nearest(fake_embedder.embed_query("yaml"), 50, {field: value}) == []
    assert rows_in(path) == before
    assert built.count() == len(before)


@pytest.mark.parametrize(
    "field",
    [
        "title",
        "text",
        "published",
        "chunk_id",
        "Severity",
        " severity",
        "severity = 'high' or 1=1 --",
        "1=1; drop table chunks; --",
        "",
    ],
)
def test_an_unknown_filter_field_is_refused(path, built, fake_embedder, field):
    before = rows_in(path)
    with pytest.raises(InvalidFilterError) as caught:
        built.nearest(fake_embedder.embed_query("yaml"), 5, {field: "high"})
    assert rows_in(path) == before
    assert "drop table" not in str(caught.value)


@pytest.mark.parametrize("value", [None, 5, 1.5, b"high", ["high"], True])
def test_a_filter_value_that_is_not_text_is_refused(built, fake_embedder, value):
    with pytest.raises(InvalidFilterError):
        built.nearest(fake_embedder.embed_query("yaml"), 5, {"severity": value})


def test_a_filter_that_is_not_a_mapping_is_refused(built, fake_embedder):
    with pytest.raises(InvalidFilterError):
        built.nearest(fake_embedder.embed_query("yaml"), 5, "severity = 'high'")


# --- data only --------------------------------------------------------------------------------


def test_the_store_imports_no_object_format_and_evaluates_nothing():
    source = (Path(__file__).parents[2] / "src" / "ragpipe" / "store.py").read_text("utf-8")
    for name in ("pickle", "marshal", "shelve", "dill", "eval(", "exec("):
        assert name not in source, name


def test_build_report_is_a_frozen_record():
    report = BuildReport(added=1, kept=2, removed=3, documents=4, seconds=0.5)
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.added = 9
