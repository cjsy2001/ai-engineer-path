"""The index: chunks and their vectors in one SQLite file, through sqlite-vec.

One file per chunking strategy (data-model.md "Index"). It holds SQL tables only: `meta`,
`chunks` and the `vec0` virtual table `vectors`. Every value that comes from the corpus or from
a question is a bound parameter; the only names put into SQL are the three filter fields below.
"""

import json
import math
import sqlite3
import struct
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import sqlite_vec

from ragpipe.chunk import STRATEGIES, Chunk, embedding_text
from ragpipe.embed import Embedder
from ragpipe.errors import (
    IndexCorruptError,
    IndexMismatchError,
    IndexNotBuiltError,
    InvalidFilterError,
    InvalidVectorError,
)

FORMAT_VERSION = 1
BATCH_SIZE = 32
FILTER_FIELDS = ("severity", "ecosystem", "doc_id")
# The checks of `open`, in this order; the first key that differs is the one that is named.
CHECKED_KEYS = ("format_version", "embedding_model", "dimension")
SETTING_KEYS = ("strategy", "chunk_size", "chunk_overlap")
MAX_K = 4096  # the most rows one vec0 KNN query returns

_TABLES = ("meta", "chunks", "vectors")
_CHUNK_COLUMNS = (
    "chunk_id, doc_id, position, section, text, title, severity, ecosystem, cve_ids, published"
)
# One fixed statement per filter field, so that no text is ever joined into SQL at search time.
_FILTER_SQL = {field: f" and {field} = ?" for field in FILTER_FIELDS}


@dataclass(frozen=True)
class BuildReport:
    """What one `sync` did: chunks added, kept and removed, documents given, and the time."""

    added: int
    kept: int
    removed: int
    documents: int
    seconds: float


def _connect(path: Path) -> sqlite3.Connection:
    """A connection with `trusted_schema` off, `vec0` loaded and extension loading off again."""
    db = sqlite3.connect(path, isolation_level=None)  # transactions are opened by hand
    try:
        db.execute("PRAGMA trusted_schema = OFF")
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
    except BaseException:
        db.close()
        raise
    return db


def _checked_vector(vector: Sequence[float], dimension: int, what: str) -> list[float]:
    """The vector as a list of floats, or InvalidVectorError. The message holds no text."""
    try:
        values = [float(value) for value in vector]
    except (TypeError, ValueError) as error:
        raise InvalidVectorError(f"{what}: the vector is not a list of numbers") from error
    if len(values) != dimension:
        raise InvalidVectorError(f"{what}: the vector has {len(values)} values, not {dimension}")
    if not all(math.isfinite(value) for value in values):
        raise InvalidVectorError(f"{what}: the vector holds a value that is not finite")
    if not any(values):
        raise InvalidVectorError(f"{what}: the vector is all zeros and has no cosine distance")
    return values


def _chunk_of(row: tuple) -> Chunk:
    return Chunk(
        id=row[0],
        doc_id=row[1],
        position=row[2],
        section=row[3],
        text=row[4],
        title=row[5],
        severity=row[6],
        ecosystem=row[7],
        cve_ids=tuple(json.loads(row[8])),
        published=row[9],
    )


class VectorIndex:
    """The index file of one chunking strategy. Use `create` or `open`, never the constructor."""

    def __init__(self, db: sqlite3.Connection, path: Path, meta: dict[str, str]) -> None:
        self._db = db
        self._path = path
        self._meta = meta
        self._dimension = int(meta["dimension"])

    # --- making and opening -------------------------------------------------------------------

    @classmethod
    def create(
        cls, path: Path, embedder: Embedder, strategy: str, size: int, overlap: int
    ) -> "VectorIndex":
        """Write a new, empty index file. A file that is already there is never overwritten."""
        path = Path(path)
        dimension = embedder.dimension
        if strategy not in STRATEGIES:
            raise ValueError(f"unknown chunking strategy: expected one of {', '.join(STRATEGIES)}")
        if isinstance(dimension, bool) or not isinstance(dimension, int) or dimension < 1:
            raise ValueError("the embedder's dimension must be a whole number of 1 or more")
        if path.exists():
            raise FileExistsError(f"the index file {path.name} is already there")
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {
            "format_version": str(FORMAT_VERSION),
            "embedding_model": str(embedder.name),
            "dimension": str(dimension),
            "strategy": strategy,
            "chunk_size": str(int(size)),
            "chunk_overlap": str(int(overlap)),
        }
        db = _connect(path)
        try:
            db.execute("BEGIN")
            db.execute("create table meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute(
                "create table chunks (chunk_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL, "
                "position INTEGER NOT NULL, section TEXT NOT NULL, text TEXT NOT NULL, "
                "title TEXT NOT NULL, severity TEXT NOT NULL, ecosystem TEXT NOT NULL, "
                "cve_ids TEXT NOT NULL, published TEXT NOT NULL)"
            )
            # `dimension` is a checked whole number, not text from anywhere.
            db.execute(
                "create virtual table vectors using vec0(chunk_id TEXT PRIMARY KEY, "
                f"embedding float[{dimension}] distance_metric=cosine, "
                "doc_id TEXT, severity TEXT, ecosystem TEXT)"
            )
            db.executemany("insert into meta (key, value) values (?, ?)", list(meta.items()))
            db.execute("COMMIT")
        except BaseException:
            db.close()
            path.unlink(missing_ok=True)
            raise
        return cls(db, path, meta)

    @classmethod
    def open(cls, path: Path, embedder: Embedder) -> "VectorIndex":
        """Open a built index, or raise: not built, corrupt, or built with other values."""
        path = Path(path)
        if not path.is_file():
            raise IndexNotBuiltError(f"no index file {path.name}: build it with `make rag-build`")
        try:
            db = _connect(path)
        except sqlite3.Error as error:
            raise IndexCorruptError(f"{path.name} cannot be opened as a database") from error
        try:
            meta = cls._read_meta(db, path)
            configured = {
                "format_version": str(FORMAT_VERSION),
                "embedding_model": str(embedder.name),
                "dimension": str(embedder.dimension),
            }
            for key in CHECKED_KEYS:
                if meta[key] != configured[key]:
                    raise IndexMismatchError(key, meta[key], configured[key])
        except BaseException:
            db.close()
            raise
        return cls(db, path, meta)

    @staticmethod
    def _read_meta(db: sqlite3.Connection, path: Path) -> dict[str, str]:
        """The `meta` rows of a file that has this layout, or IndexCorruptError."""
        try:
            tables = {row[0] for row in db.execute("select name from sqlite_master")}
            missing = [name for name in _TABLES if name not in tables]
            if missing:
                raise IndexCorruptError(
                    f"{path.name} is not an index: it has no table {', '.join(missing)}"
                )
            meta = {str(key): str(value) for key, value in db.execute("select * from meta")}
            absent = [key for key in (*CHECKED_KEYS, *SETTING_KEYS) if key not in meta]
            if absent:
                raise IndexCorruptError(f"{path.name} has no meta key {', '.join(absent)}")
            if not meta["dimension"].isascii() or not meta["dimension"].isdigit():
                raise IndexCorruptError(f"{path.name} holds a dimension that is not a number")
            chunk_count = db.execute("select count(*) from chunks").fetchone()[0]
            vector_count = db.execute("select count(*) from vectors").fetchone()[0]
            if chunk_count != vector_count:
                raise IndexCorruptError(
                    f"{path.name} holds {chunk_count} chunks and {vector_count} vectors"
                )
        except sqlite3.Error as error:
            raise IndexCorruptError(f"{path.name} is not a database of this layout") from error
        return meta

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "VectorIndex":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- reading ------------------------------------------------------------------------------

    def meta(self) -> dict[str, str]:
        return dict(self._meta)

    def count(self) -> int:
        return self._db.execute("select count(*) from chunks").fetchone()[0]

    def chunks(self) -> list[Chunk]:
        """Every stored chunk, in chunk id order."""
        rows = self._db.execute(f"select {_CHUNK_COLUMNS} from chunks order by chunk_id")
        return [_chunk_of(row) for row in rows]

    def vectors(self) -> list[tuple[str, list[float]]]:
        """Every stored vector with its chunk id, in chunk id order (for the exactness check)."""
        rows = self._db.execute("select chunk_id, embedding from vectors").fetchall()
        unpack = struct.Struct(f"<{self._dimension}f").unpack
        return sorted((chunk_id, list(unpack(blob))) for chunk_id, blob in rows)

    # --- building -----------------------------------------------------------------------------

    def sync(
        self,
        chunks: Iterable[Chunk],
        embedder: Embedder,
        *,
        strategy: str | None = None,
        size: int | None = None,
        overlap: int | None = None,
    ) -> BuildReport:
        """Make the index hold exactly `chunks`: remove what left, embed and add what is new.

        Chunks whose id is already stored are not embedded again. The removal is one transaction;
        each batch of 32 new chunks is one transaction over both tables, so a build that stops
        keeps whole batches. `strategy`, `size` and `overlap` are the build's settings: where one
        differs from the stored value it is rewritten with the removal (the ids differ anyway).
        """
        started = time.monotonic()
        for key, configured in (
            ("embedding_model", embedder.name),
            ("dimension", embedder.dimension),
        ):
            if self._meta[key] != str(configured):
                raise IndexMismatchError(key, self._meta[key], str(configured))
        given = list(chunks)
        new_ids = {chunk.id for chunk in given}
        if len(new_ids) != len(given):
            raise ValueError("two of the chunks have the same id")
        settings = {"strategy": strategy, "chunk_size": size, "chunk_overlap": overlap}
        changed = {
            key: str(value)
            for key, value in settings.items()
            if value is not None and str(value) != self._meta[key]
        }
        if "strategy" in changed and changed["strategy"] not in STRATEGIES:
            raise ValueError(f"unknown chunking strategy: expected one of {', '.join(STRATEGIES)}")

        old_ids = {row[0] for row in self._db.execute("select chunk_id from chunks")}
        gone = [(chunk_id,) for chunk_id in sorted(old_ids - new_ids)]
        if gone or changed:
            with self._transaction():
                self._db.executemany("delete from vectors where chunk_id = ?", gone)
                self._db.executemany("delete from chunks where chunk_id = ?", gone)
                self._db.executemany(
                    "update meta set value = ? where key = ?",
                    [(value, key) for key, value in changed.items()],
                )
            self._meta.update(changed)

        fresh = [chunk for chunk in given if chunk.id not in old_ids]
        for start in range(0, len(fresh), BATCH_SIZE):
            self._add(fresh[start : start + BATCH_SIZE], embedder)

        return BuildReport(
            added=len(fresh),
            kept=len(new_ids & old_ids),
            removed=len(gone),
            documents=len({chunk.doc_id for chunk in given}),
            seconds=time.monotonic() - started,
        )

    def _add(self, batch: list[Chunk], embedder: Embedder) -> None:
        """Embed one batch, check every vector, then write both tables in one transaction."""
        vectors = list(embedder.embed_documents([embedding_text(chunk) for chunk in batch]))
        if len(vectors) != len(batch):
            raise InvalidVectorError(
                f"the embedder gave {len(vectors)} vectors for {len(batch)} chunks"
            )
        checked = [
            _checked_vector(vector, self._dimension, f"chunk {chunk.id}")
            for chunk, vector in zip(batch, vectors, strict=True)
        ]
        with self._transaction():
            self._db.executemany(
                f"insert into chunks ({_CHUNK_COLUMNS}) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        chunk.id,
                        chunk.doc_id,
                        chunk.position,
                        chunk.section,
                        chunk.text,
                        chunk.title,
                        chunk.severity,
                        chunk.ecosystem,
                        json.dumps(list(chunk.cve_ids)),
                        chunk.published,
                    )
                    for chunk in batch
                ],
            )
            self._db.executemany(
                "insert into vectors (chunk_id, embedding, doc_id, severity, ecosystem) "
                "values (?, ?, ?, ?, ?)",
                [
                    (
                        chunk.id,
                        sqlite_vec.serialize_float32(vector),
                        chunk.doc_id,
                        chunk.severity,
                        chunk.ecosystem,
                    )
                    for chunk, vector in zip(batch, checked, strict=True)
                ],
            )

    def _transaction(self) -> "_Transaction":
        return _Transaction(self._db)

    # --- searching ----------------------------------------------------------------------------

    def nearest(
        self,
        vector: Sequence[float],
        k: int,
        filter: Mapping[str, str] | None = None,  # noqa: A002 - the name of the data model
    ) -> list[tuple[Chunk, float]]:
        """The `k` chunks nearest to `vector` by cosine distance, then by chunk id.

        `filter` maps `severity`, `ecosystem` or `doc_id` to the value a chunk must have. sqlite-vec
        allows no second sort key in a KNN query, so rows of equal distance are put in id order
        here (research.md R-03).
        """
        if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= MAX_K:
            raise ValueError(f"k must be a whole number from 1 to {MAX_K}")
        query = _checked_vector(vector, self._dimension, "the query")
        sql = "select chunk_id, distance from vectors where embedding match ? and k = ?"
        parameters: list[object] = [sqlite_vec.serialize_float32(query), k]
        for field, value in self._checked_filter(filter):
            sql += _FILTER_SQL[field]
            parameters.append(value)
        found = self._db.execute(sql, parameters).fetchall()
        if not found:
            return []
        marks = ", ".join("?" * len(found))
        rows = self._db.execute(
            f"select {_CHUNK_COLUMNS} from chunks where chunk_id in ({marks})",
            [chunk_id for chunk_id, _ in found],
        )
        by_id = {row[0]: _chunk_of(row) for row in rows}
        if len(by_id) != len(found) or any(distance is None for _, distance in found):
            raise IndexCorruptError(f"{self._path.name} holds a vector without a usable chunk")
        ordered = sorted(found, key=lambda pair: (pair[1], pair[0]))
        return [(by_id[chunk_id], float(distance)) for chunk_id, distance in ordered]

    @staticmethod
    def _checked_filter(filter: object) -> list[tuple[str, str]]:  # noqa: A002
        if filter is None:
            return []
        if not isinstance(filter, Mapping):
            raise InvalidFilterError("a filter is a mapping of field to value")
        pairs = []
        for field, value in filter.items():
            if not isinstance(field, str) or field not in FILTER_FIELDS:
                raise InvalidFilterError(
                    f"unknown filter field: expected one of {', '.join(FILTER_FIELDS)}"
                )
            if not isinstance(value, str):
                raise InvalidFilterError(f"the value of the filter field {field} must be text")
            pairs.append((field, value))
        return pairs


class _Transaction:
    """`BEGIN IMMEDIATE` ... `COMMIT`, or `ROLLBACK` when the block raises."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def __enter__(self) -> None:
        self._db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind: object, *rest: object) -> None:
        if kind is None:
            self._db.execute("COMMIT")
        else:
            self._db.execute("ROLLBACK")
