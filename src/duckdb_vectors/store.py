"""The vector store: one DuckDB file is one index.

Exposes a simplified, S3-Vectors-flavored surface (``put_vectors`` /
``query_vectors``) plus chunk-first conveniences (``add_texts`` / ``query``).
Search is hybrid by default: a brute-force cosine scan and a BM25 full-text
scan are fused with Reciprocal Rank Fusion into one ranked list.

The schema is HNSW-ready — the embedding is a fixed-size ``FLOAT[dim]`` ARRAY
column — but no index is created, so the store needs no experimental
persistence flag. Brute-force cosine is sub-10ms at the few- to
tens-of-thousands-of-chunks scale this component targets.
"""

import datetime
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

import duckdb

from duckdb_vectors import extensions, fragments, provenance, schema
from duckdb_vectors import locator as locators
from duckdb_vectors.attribute_stats import (
    ATTRIBUTES_DDL,
    VOCABULARY_DDL,
)
from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.base import Embedder, embed_queries
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.filters import GROUP, attribute_rows, compile_filters
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.models import Chunk, DocumentText, SearchResult
from duckdb_vectors.notes import is_note
from duckdb_vectors.provenance import EmbeddingMismatchError, EmbeddingRecord
from duckdb_vectors.tagging import (
    TagField,
    parse_tag_fields,
    project_many,
    project_placed,
    projected_text,
    render_block,
)
from duckdb_vectors.views import (
    PROJECTION_KEY,
    VIEWS_KEY,
    VIEWS_VERSION,
    ensure_temporary_views,
    install_views,
    remove_views,
)

RRF_K = 60

# Built-in ranking templates. Each returns ``chunk_id`` best-first; the store
# collects the ids and applies Reciprocal Rank Fusion. A caller may override
# either template (via Settings or per-call) to add a WHERE for in-scope
# filtering or reshape the ORDER BY for metadata-driven decay. Substituted
# tokens: {table}, {distance} (vector only), {bm25} (text only), {top_k}.
# Bound named parameters available to templates: $embedding (query vector),
# $q (search text), $top_k.
# ``chunk_id`` breaks ties, so that a repeated query gives the same ranks. DuckDB
# adds the BM25 term scores in no fixed order, which changes the last bits of the
# sum: the score is rounded, or equal rows would not tie.
DEFAULT_VECTOR_SQL = """
SELECT chunk_id
FROM {table}
ORDER BY {distance}, chunk_id
LIMIT {top_k}
"""

DEFAULT_TEXT_SQL = """
SELECT chunk_id FROM (
    SELECT chunk_id, {bm25} AS score
    FROM {table}
)
WHERE score IS NOT NULL
ORDER BY round(score, 10) DESC, chunk_id
LIMIT {top_k}
"""


# Rows per set-based write statement; bounds statement size for huge batches.
_WRITE_BATCH = 5_000
_KEYWORD_INDEX_KEY = "keyword_index"
_GRAPH_KEY = "graph"
_GRAPH_NAMESPACE_KEY = "graph_namespace"
GRAPH_PREFIXES_KEY = "graph_prefixes"
GRAPH_TABLES = {
    "concepts": "iri TEXT, label TEXT, definition TEXT, scheme TEXT",
    "concept_edges": "from_iri TEXT, to_iri TEXT, kind TEXT",
    "chunk_subjects": "chunk_id TEXT, iri TEXT",
}
_STALE = "stale"
_CURRENT = "current"
_KEYWORD_FIELDS_KEY = "keyword_fields"
# How the locators of the notes start: a reader that has only the file, such as a
# web page, leaves out the replaced notes with it (#203).
MEMORY_PREFIX_KEY = "memory_prefix"
# What separates two tokens of the keyword index, besides spaces: the default of
# ``create_fts_index`` without its digits, or "E404" would be the token "e". Every
# other character belongs to a token, whatever its script. The quote is written
# four times: it is in a SQL string, which DuckDB copies into another one.
_TOKEN_SEPARATORS = r"""[!@#$%^&*()_+={}\[\]:;<>,.?~\\/\|''''"`-]+"""
# What helps to find a note of the memory, in its vector and by exact word.
NOTE_FIELDS = parse_tag_fields(
    [
        "context: $.memory.context",
        "keywords: $.memory.keywords[*]",
        "tags: $.memory.tags[*]",
    ]
)
_KEYWORD_LOCKS: dict[str, threading.RLock] = {}
_KEYWORD_LOCKS_GUARD = threading.Lock()


def _keyword_lock(db_path: str) -> threading.RLock:
    """Return the process-wide lock serializing keyword-index work on a file.

    Threads of one process share DuckDB's instance, so two of them writing the
    full-text index or its state row at once hit a write-write conflict. The
    lock covers rebuilds, the stale marker and keyword rankings; it is
    reentrant because a rebuild runs inside the check that decides it.
    """
    key = os.path.abspath(db_path)
    with _KEYWORD_LOCKS_GUARD:
        return _KEYWORD_LOCKS.setdefault(key, threading.RLock())


_LOCK_CONFLICT = "Could not set lock"
_CANNOT_OPEN = "Cannot open file"
# What DuckDB says when this process holds the file read-only and a writable
# connection is asked for, or the other way around.
_CONFIGURATION_CONFLICT = "different configuration than existing connections"
# What it says while :func:`schema.create_file` has the new file attached.
_ATTACHED_CONFLICT = "Unique file handle conflict"
_WINDOWS = os.name == "nt"
_FIRST_RETRY_DELAY = 0.05
_MAX_RETRY_DELAY = 0.5


def _is_lock_conflict(message: str, path: str, windows: bool = _WINDOWS) -> bool:
    """Whether DuckDB refused ``path`` because another connection holds it.

    On Linux and macOS DuckDB says so in its own words. On Windows it reports a
    sharing violation as ``Cannot open file`` followed by the words of the
    system, in the language of the system, so any refusal to open a file that
    exists counts as a lock there; a missing folder still fails at once. In
    this process, a read-only connection and a writable one refuse each other
    until the first one closes, and a file that is being created refuses both.
    """
    held = (_LOCK_CONFLICT, _CONFIGURATION_CONFLICT, _ATTACHED_CONFLICT)
    if any(words in message for words in held):
        return True
    return windows and _CANNOT_OPEN in message and os.path.exists(path)


def _clip(text: str, cap: int) -> str:
    """At most ``cap`` bytes of ``text``, never splitting a UTF-8 character."""
    data = text.encode("utf-8")
    if len(data) <= cap:
        return text
    return data[:cap].decode("utf-8", errors="ignore")


class DatabaseLockedError(TimeoutError):
    """Raised when another connection holds the database file past the timeout."""


class ReadOnlyDatabaseError(PermissionError):
    """Raised when an operation must write a database file that is read-only."""


class _WaitingWriters:
    """The writers of this process that wait for its own readers of a file.

    Readers share the file, so readers that overlap would keep a writer out for
    as long as they come. A new reader lets the waiting writers go first.
    """

    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._counts: dict[str, int] = {}

    def add(self, key: str) -> None:
        with self._changed:
            self._counts[key] = self._counts.get(key, 0) + 1

    def remove(self, key: str) -> None:
        with self._changed:
            self._counts[key] -= 1
            if not self._counts[key]:
                del self._counts[key]
                self._changed.notify_all()

    def let_pass(self, key: str, timeout: float) -> None:
        """Wait until no writer waits for the file, or for ``timeout`` seconds."""
        with self._changed:
            self._changed.wait_for(lambda: key not in self._counts, max(timeout, 0))


_WAITING_WRITERS = _WaitingWriters()


def open_when_free[T](
    open_: Callable[[], T], path: str, timeout: float, read_only: bool = False
) -> T:
    """Call ``open_`` until DuckDB stops refusing ``path`` as locked.

    Another process may hold the file, or this process may hold it in the other
    mode, read-only or writable. Opening retries with a short backoff for up to
    ``timeout`` seconds, then raises :class:`DatabaseLockedError`. Any other
    error is raised at once.

    Set ``read_only`` when ``open_`` opens the file read-only: it then lets the
    writers of this process that wait for its readers go first. A writer that
    waits for another process holds no reader back.
    """
    key = os.path.abspath(path)
    deadline = time.monotonic() + timeout
    delay = _FIRST_RETRY_DELAY
    waiting = False
    try:
        while True:
            if read_only:
                _WAITING_WRITERS.let_pass(key, deadline - time.monotonic())
            try:
                return open_()
            except duckdb.Error as error:
                remaining = deadline - time.monotonic()
                if not _is_lock_conflict(str(error), path, windows=_WINDOWS):
                    raise
                if remaining <= 0:
                    raise DatabaseLockedError(
                        f"{path} is locked by another process or connection; "
                        f"gave up after {timeout:g}s (raise lock_timeout or "
                        f"DUCKDB_VECTORS_LOCK_TIMEOUT to wait longer): {error}"
                    ) from error
                refused = not read_only and _CONFIGURATION_CONFLICT in str(error)
                if refused and not waiting:
                    _WAITING_WRITERS.add(key)
                elif waiting and not refused:
                    _WAITING_WRITERS.remove(key)
                waiting = refused
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, _MAX_RETRY_DELAY)
    finally:
        if waiting:
            _WAITING_WRITERS.remove(key)


class VectorStore:
    """A DuckDB-backed vector index with hybrid search.

    Open with an embeddings spec (``"local"``, ``"hashing"``, ``"bedrock:titan"``)
    and an optional manifest, or an explicit :class:`Embedder`. The store opens
    writable and ensures its schema, so the same file serves reads and accepts
    updates (indexing and re-indexing) in one mode. A file that the process may
    not write, such as an index baked into a container image, is opened
    read-only instead: searches and reads work, and a write raises
    :class:`ReadOnlyDatabaseError`.

    The connection is opened lazily, on first database use, so building a store
    and preparing work that needs no database (such as chunking a folder) holds
    no file lock. DuckDB lets one process write a file at a time; when another
    process holds it, opening retries with a short backoff for up to
    ``settings.lock_timeout`` seconds, then raises :class:`DatabaseLockedError`.

    Threads can search with one store: each gets its own DuckDB connection to
    the open file. Close the store once they are done.
    """

    def __init__(
        self,
        db_path: str | None = None,
        backend: str | None = None,
        embedder: Embedder | None = None,
        settings: Settings | None = None,
        embeddings: str | None = None,
        manifest: Manifest | str | os.PathLike[str] | None = None,
    ) -> None:
        self.settings = settings or Settings(
            db_path=db_path, backend=backend, embeddings=embeddings, manifest=manifest
        )
        if embedder is None:
            attributes = self.settings.embedder_attributes
            embedder = (
                resolve_embedder(self.settings.backend, attributes)
                if attributes
                else resolve_embedder(self.settings.backend)
            )
        self.embedder = embedder
        self._dimensions = self.embedder.dimensions
        self._vector_sql = self.settings.vector_sql
        self._text_sql = self.settings.text_sql
        self._connection: duckdb.DuckDBPyConnection | None = None
        # True once the schema is checked: another thread waits for it.
        self._ready = False
        # The thread that opened the file uses the connection itself; any other
        # thread uses a cursor of its own, kept with the connection it is for.
        self._owner = 0
        self._cursors = threading.local()
        # The locator → fragment slug registry, cached until the next write.
        self._slugs: dict[str, str] | None = None
        # True once this store marked keyword indexing stale and has not yet
        # rebuilt it; close() then rebuilds before releasing the file.
        self._keyword_dirty = False
        self._read_only = False

    @property
    def _con(self) -> duckdb.DuckDBPyConnection:
        """This thread's connection, opening the file on first use.

        DuckDB keeps one pending result per connection, so two threads on the
        same one would read each other's rows.
        """
        connection = self._connection
        if connection is None or not self._ready:
            connection = self._open()
        if threading.get_ident() == self._owner:
            return connection
        if getattr(self._cursors, "parent", None) is not connection:
            cursor = connection.cursor()
            if self._read_only:
                # Temporary views belong to one connection.
                ensure_temporary_views(cursor)
            self._cursors.parent = connection
            self._cursors.cursor = cursor
        return self._cursors.cursor

    def _open(self) -> duckdb.DuckDBPyConnection:
        """Connect and ensure the schema, once for all the threads."""
        # The index job and an MCP tool can open the same file from two
        # threads of one process; serialize catalog creation, which DuckDB
        # does not lock across those connections.
        with _keyword_lock(self.settings.db_path):
            if self._connection is None:
                self._connection = self._connect()
                self._owner = threading.get_ident()
                try:
                    schema.require_supported(self._connection, self.settings.db_path)
                    if self._read_only:
                        self._check_read_only_schema()
                    else:
                        self._ensure_schema()
                except BaseException:
                    # Or the next use would find it open, and not checked.
                    self.release()
                    raise
                self._ready = True
            return self._connection

    @property
    def read_only(self) -> bool:
        """True when the database file cannot be written; opens the database."""
        _ = self._con
        return self._read_only

    def require_writable(self) -> None:
        """Refuse a write to a read-only file, before any work is done for it.

        Raises:
            ReadOnlyDatabaseError: the database file cannot be written.
        """
        if self.read_only:
            raise ReadOnlyDatabaseError(
                f"{self.settings.db_path} is read-only: it can be searched, not "
                "changed. Make the file writable, or index into another database"
            )

    def _connect(self) -> duckdb.DuckDBPyConnection:
        """Open the database file, waiting out a lock held by another connection.

        The folder of the file is created first, so a server can point at a
        per-user path that does not exist yet.
        """
        if self.settings.db_path != ":memory:":
            folder = os.path.dirname(self.settings.db_path)
            if folder:
                os.makedirs(folder, exist_ok=True)
        path = self.settings.db_path
        # Ask for the permission rather than trying to open the file: on Linux
        # and macOS, closing a second descriptor of the file would drop the
        # lock that another connection of this process holds on it.
        # The folder counts too: DuckDB commits through a log file next to it.
        self._read_only = os.path.isfile(path) and not (
            os.access(path, os.W_OK)
            and os.access(os.path.dirname(path) or os.curdir, os.W_OK)
        )
        mode = {"read_only": True} if self._read_only else {}

        def open_() -> duckdb.DuckDBPyConnection:
            schema.create_file(path)
            return extensions.connect(path, **mode)

        return open_when_free(
            open_, path, self.settings.lock_timeout, read_only=self._read_only
        )

    def _check_read_only_schema(self) -> None:
        """Check that a read-only file has the current schema, and add the views.

        The migrations of :meth:`_ensure_schema` need to write, so a file of an
        older release is refused with the way out. The views are temporary.
        """
        path = self.settings.db_path
        columns = {
            (table, column)
            for table, column in self._con.execute(
                "SELECT table_name, column_name FROM duckdb_columns() "
                "WHERE schema_name = 'main'"
            ).fetchall()
        }
        if ("chunks", "chunk_id") not in columns:
            raise ReadOnlyDatabaseError(
                f"{path} is read-only and holds no index: index a folder into a "
                "writable file first"
            )
        needed = {
            ("chunks", "locator"),
            ("index_state", "key"),
            ("chunk_attributes", "path"),
        }
        if needed - columns:
            raise ReadOnlyDatabaseError(
                f"{path} was written by an older release, and it is read-only: "
                "open it once from a writable place, for example with "
                "`duckdb-vectors status`, to update its schema"
            )
        ensure_temporary_views(self._con)

    def _ensure_schema(self) -> None:
        """Create the schema once, retrying a catalog write-write conflict.

        Another connection of this process, such as the background indexing job,
        can hold the catalog write lock while this one runs ``CREATE ... IF NOT
        EXISTS``. DuckDB reports that as a transaction conflict rather than
        waiting, so retry briefly instead of failing a report or a search.
        """
        for attempt in range(5):
            try:
                self._ensure_schema_once()
                return
            except duckdb.TransactionException as error:
                if "write-write conflict" not in str(error) or attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _ensure_schema_once(self) -> None:
        self._con.execute(
            f"""
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id    TEXT NOT NULL,
                text        TEXT NOT NULL,
                locator      TEXT NOT NULL DEFAULT '',
                position    INTEGER NOT NULL DEFAULT 0,
                title       TEXT NOT NULL DEFAULT '',
                metadata    JSON NOT NULL DEFAULT '{{}}',
                etag        TEXT NOT NULL DEFAULT '',
                stamped_at  TIMESTAMP,
                embedding   FLOAT[{self._dimensions}],
                tags        TEXT NOT NULL DEFAULT '',
                note_tags   TEXT NOT NULL DEFAULT ''
            )
            """
        )
        # Databases written before tagged retrieval have no ``tags`` column.
        self._con.execute(
            "ALTER TABLE chunks ADD COLUMN IF NOT EXISTS tags TEXT DEFAULT ''"
        )
        # Nor a ``note_tags`` column before the memory. A reader can ignore it.
        self._con.execute(
            "ALTER TABLE chunks ADD COLUMN IF NOT EXISTS note_tags TEXT DEFAULT ''"
        )
        self._con.execute(
            "CREATE TABLE IF NOT EXISTS index_state "
            "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        # Before the indexes: DuckDB refuses to rename a column of a table
        # that indexes depend on.
        self._locator_column()
        self._metadata_as_json()
        self._con.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunks_chunk_id ON chunks (chunk_id)"
        )
        self._con.execute("CREATE INDEX IF NOT EXISTS idx_chunks_etag ON chunks (etag)")
        self._con.execute(
            """CREATE TABLE IF NOT EXISTS chunk_attributes (
                chunk_id TEXT NOT NULL,
                path TEXT NOT NULL,
                value TEXT NOT NULL,
                num DOUBLE NOT NULL,
                flag BOOLEAN NOT NULL,
                type TEXT NOT NULL
            )"""
        )
        self._con.execute(
            "CREATE INDEX IF NOT EXISTS idx_attributes_path_value "
            "ON chunk_attributes (path, value)"
        )
        self._con.execute(
            "CREATE INDEX IF NOT EXISTS idx_attributes_chunk "
            "ON chunk_attributes (chunk_id)"
        )
        self._con.execute(ATTRIBUTES_DDL)
        self._con.execute(VOCABULARY_DDL)
        if self._state(VIEWS_KEY) != VIEWS_VERSION:
            install_views(self._con)
            self._con.execute(
                "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
                [VIEWS_KEY, VIEWS_VERSION],
            )
        # Last: a migration that fails leaves the former version.
        current = str(schema.SCHEMA_VERSION)
        if schema.recorded(self._con) != current:
            self._con.execute(
                "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
                [schema.SCHEMA_KEY, current],
            )

    def _metadata_as_json(self) -> None:
        """Convert a ``metadata`` column written as TEXT to the JSON type.

        Databases written before the JSON type kept the same JSON text in a
        TEXT column. DuckDB refuses to change the type of a column while the
        table has indexes, so they are dropped first; the caller creates them
        again. An empty value, which older writers could leave, becomes ``{}``.
        """
        row = self._con.execute(
            "SELECT data_type FROM duckdb_columns() WHERE schema_name = 'main' "
            "AND table_name = 'chunks' AND column_name = 'metadata'"
        ).fetchone()
        if row is None or row[0] == "JSON":
            return
        self._con.execute("BEGIN TRANSACTION")
        try:
            self._con.execute("UPDATE chunks SET metadata = '{}' WHERE metadata = ''")
            self._con.execute("DROP INDEX IF EXISTS idx_chunks_chunk_id")
            self._con.execute("DROP INDEX IF EXISTS idx_chunks_etag")
            self._con.execute("ALTER TABLE chunks ALTER metadata SET DATA TYPE JSON")
            self._con.execute("COMMIT")
        except BaseException:
            self._con.execute("ROLLBACK")
            raise

    def _locator_column(self) -> None:
        """Migrate a legacy ``source`` column to a scheme-prefixed ``locator``.

        Databases written before the locator change name the document column
        ``source`` and hold a bare path. A path that is still a file under the
        pages folder becomes ``file://``; anything else becomes
        ``memory://legacy/``, so a folder run cannot prune content it never
        wrote. Chunk ids are left untouched: they are durable keys that
        cursors and fragments reference.
        """
        columns = {
            row[0]
            for row in self._con.execute(
                "SELECT column_name FROM duckdb_columns() "
                "WHERE schema_name = 'main' AND table_name = 'chunks'"
            ).fetchall()
        }
        if "source" not in columns:
            return
        if "locator" in columns:
            raise ValueError(
                "the database has both a source and a locator column; "
                "rebuild the index with `duckdb-vectors index`"
            )
        try:
            # Indexes depend on the table and block a column rename; the
            # caller creates them again after the migrations.
            self._con.execute("DROP INDEX IF EXISTS idx_chunks_chunk_id")
            self._con.execute("DROP INDEX IF EXISTS idx_chunks_etag")
            remove_views(self._con)
            self._con.execute("ALTER TABLE chunks RENAME COLUMN source TO locator")
            rows = self._con.execute("SELECT chunk_id, locator FROM chunks").fetchall()
            root = self.settings.pages
            updates = [
                [self._legacy_locator(value, chunk_id, root), chunk_id]
                for chunk_id, value in rows
            ]
            self._con.executemany(
                "UPDATE chunks SET locator = ? WHERE chunk_id = ?", updates
            )
        except duckdb.Error as error:
            raise ValueError(
                "cannot migrate the legacy source column to locator; make the "
                "database writable, or rebuild the index"
            ) from error

    @staticmethod
    def _legacy_locator(value: str, chunk_id: str, root: Path) -> str:
        """The locator of a pre-locator row, from its bare source path."""
        if value and not Path(value).is_absolute() and (root / value).is_file():
            return f"{locators.FILE_SCHEME}://{value}"
        for candidate in (value, chunk_id):
            try:
                return str(
                    locators.parse(
                        f"{locators.MEMORY_SCHEME}://legacy/{candidate.lstrip('/')}"
                    )
                )
            except locators.LocatorError:
                continue
        digest = hashlib.sha256(chunk_id.encode()).hexdigest()[:16]
        return f"{locators.MEMORY_SCHEME}://legacy/{digest}"

    def _mark_stale(self) -> None:
        """Record in the file that keyword indexing is out of date.

        Called before the first row change of a batch of writes, so a writer
        that crashes mid-batch leaves the marker stale and the next keyword
        search in any process repairs the index. Persisted once per open
        connection: while this store holds the file, no other process can
        rebuild it and clear the marker.
        """
        if self._keyword_dirty:
            return
        with _keyword_lock(self.settings.db_path):
            self._con.execute(
                "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
                [_KEYWORD_INDEX_KEY, _STALE],
            )
        self._keyword_dirty = True

    def _keyword_index_is_stale(self) -> bool:
        """True when the full-text index does not reflect the stored chunks.

        The persisted marker decides when present. A database written before
        the marker existed has no row and was rebuilt after every write, so it
        counts as current, unless it holds chunks but no full-text index at all.
        """
        row = self._con.execute(
            "SELECT value FROM index_state WHERE key = ?", [_KEYWORD_INDEX_KEY]
        ).fetchone()
        if row is not None and row[0] == _STALE:
            return True
        has_index = self._con.execute(
            "SELECT count(*) FROM duckdb_tables() "
            "WHERE schema_name = 'fts_main_chunks' AND table_name = 'docs'"
        ).fetchone()
        return not (has_index and has_index[0]) and self.count() > 0

    def _keyword_fields(self) -> list[str]:
        """The chunk columns the full-text index covers, in index order.

        The attributes of notes have a column of their own, covered as soon as
        there is a note, whatever ``bm25`` says. The file answers, not the
        manifest: a process without it must not build an index without them.
        """
        fields = ["text", "title"]
        if self.settings.bm25:
            fields.append("tags")
        noted = self._con.execute(
            "SELECT 1 FROM chunks WHERE note_tags <> '' LIMIT 1"
        ).fetchall()
        if noted:
            fields.append("note_tags")
        return fields

    def keyword_fields_changed(self) -> bool:
        """True when this store's fields differ from those of the built index.

        Only a writer acts on it (the folder indexer rebuilds); a reader keeps
        whatever index the file holds, so processes with different settings do
        not rebuild each other's index.
        """
        return self.count() > 0 and (
            self._stored_keyword_fields() != self._keyword_fields()
        )

    def _keyword_tokens_changed(self) -> bool:
        """True when an older release built the index, without the digits.

        The index itself answers, not a value recorded beside it: an older
        release that writes to the file would leave that value wrong. As with
        :meth:`keyword_fields_changed`, only a writer acts on it. A search cuts
        its question with the tokenizer stored in the index, so the older index
        still answers, as it did.
        """
        try:
            row = self._con.execute("SELECT fts_main_chunks.tokenize('0')").fetchone()
        except duckdb.CatalogException:
            return False  # No index: the next keyword search builds it.
        return row is not None and "0" not in row[0]

    def _stored_keyword_fields(self) -> list[str]:
        """The columns the persisted index was built over.

        A database that never recorded them predates tagged retrieval, so its
        index covers the text and the title.
        """
        row = self._con.execute(
            "SELECT value FROM index_state WHERE key = ?", [_KEYWORD_FIELDS_KEY]
        ).fetchone()
        return row[0].split(",") if row else ["text", "title"]

    def _ensure_keyword_index(self) -> None:
        """Rebuild the full-text index first if it is stale.

        Runs before every keyword ranking. Threads of one process share
        DuckDB's instance, so the check-and-rebuild is serialized per database
        file and a second thread re-checks after waiting instead of rebuilding
        again.
        """
        if not self._keyword_index_is_stale():
            return
        if self._read_only:
            raise ReadOnlyDatabaseError(
                f"the keyword index of {self.settings.db_path} is out of date, and "
                "the file is read-only: index the folder again where the file is "
                "writable, or search the vectors only (hybrid=False)"
            )
        with _keyword_lock(self.settings.db_path):
            if self._keyword_index_is_stale():
                self._rebuild_fts()

    @property
    def dimensions(self) -> int:
        """Embedding dimensionality of this index."""
        return self._dimensions

    def close(self) -> None:
        """Close the underlying connection, releasing the file lock.

        If this store wrote or deleted chunks since the last full-text rebuild,
        it rebuilds first, so readers of the file rarely pay for it. If that
        rebuild fails the marker stays stale and the next search repairs it.
        """
        if self._connection is None:
            return
        try:
            if self._keyword_dirty:
                self._rebuild_fts()
        finally:
            self._connection.close()
            self._connection = None
            self._ready = False
            self._keyword_dirty = False

    def release(self) -> None:
        """Close the connection without rebuilding the keyword index.

        A long writer, such as the folder indexer between two batches, lets
        other processes open the file without paying for a rebuild each time.
        The stale marker stays in the file, so the next keyword search repairs
        the index, or the writer rebuilds it when it is done.
        """
        if self._connection is None:
            return
        self._connection.close()
        self._connection = None
        self._ready = False
        self._keyword_dirty = False

    def writing(self) -> threading.RLock:
        """The lock to hold while changing rows, shared by threads of a file.

        Holding it from the stale marker to the commit keeps a keyword rebuild
        in another thread from marking the index current in between.

        Raises:
            ReadOnlyDatabaseError: the database file cannot be written.
        """
        self.require_writable()
        return _keyword_lock(self.settings.db_path)

    def __enter__(self) -> "VectorStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _row_to_chunk(self, row: tuple) -> Chunk:
        return Chunk(
            chunk_id=row[0],
            text=row[1],
            locator=row[2],
            position=row[3],
            title=row[4],
            metadata=json.loads(row[5]) if row[5] else {},
            etag=row[6],
        )

    @staticmethod
    def _require_locators(chunks: list[Chunk]) -> None:
        """Reject chunks without a locator, naming the first offender.

        The locator is the document identity behind the fragment alias, so every
        written chunk must carry one. ``Chunk`` keeps its default so rows
        written before this rule stay readable.

        Raises:
            ValueError: a chunk has an empty locator.
        """
        missing = next((chunk.chunk_id for chunk in chunks if not chunk.locator), None)
        if missing is not None:
            raise ValueError(
                f"chunk {missing!r} has no locator; set the document locator "
                "of every chunk"
            )
        for chunk in chunks:
            try:
                locators.validate(chunk.locator)
            except locators.LocatorError as error:
                raise ValueError(
                    f"chunk {chunk.chunk_id!r} has an invalid locator "
                    f"{chunk.locator!r}: {error}"
                ) from error

    def put_vectors(self, chunks: list[Chunk]) -> None:
        """Upsert chunks, embedding their text.

        Each chunk's etag is computed from its text and the embedder identity.
        Existing rows with the same ``chunk_id`` are replaced. Every chunk must
        carry a ``locator``, the document identity. The full-text index is not
        rebuilt here: it is marked stale and rebuilt once, at ``close()`` or
        before the next keyword search, so many small batches cost one rebuild
        instead of one each.

        Raises:
            ReadOnlyDatabaseError: the database file cannot be written.
            EmbeddingMismatchError: another model built the stored vectors.
        """
        if not chunks:
            return
        self._require_locators(chunks)
        self.require_writable()
        self.check_embedding_model()
        texts = self.embedded_texts(chunks)
        vectors = self.embedder.embed(texts)
        rows = [
            (
                chunk,
                chunk.etag
                or compute_etag(text, self.embedder.model_identifier, self._dimensions),
                vector,
            )
            for chunk, text, vector in zip(chunks, texts, vectors, strict=True)
        ]
        self._write_rows(rows, datetime.datetime.now(datetime.UTC))

    def embedded_texts(self, chunks: list[Chunk]) -> list[str]:
        """Return the text to embed for each chunk, in order.

        With no ``settings.prefix_fields`` nor ``settings.suffix_fields`` this
        is the raw chunk text. Otherwise each chunk's fields, projected out of
        its metadata, are put before and after its text (see
        :mod:`duckdb_vectors.tagging`). The stored text and the text returned
        by a search stay raw; only the embedding and the etag see the blocks.

        A note of the memory also gets its context, its keywords and its tags
        before its text, except those that a field of the settings gives already.
        """
        prefix, suffix = self._fields()
        given = {field.path.removesuffix("[*]") for field in (*prefix, *suffix)}
        own = [f for f in NOTE_FIELDS if f.path.removesuffix("[*]") not in given]
        notes = self._note_tags(chunks, own)
        if not prefix and not suffix and not any(notes):
            return [chunk.text for chunk in chunks]
        heads, tails = project_placed(
            [chunk.metadata for chunk in chunks], prefix, suffix
        )
        return [
            projected_text(chunk.text, [*head, *note], tail)
            for chunk, head, note, tail in zip(chunks, heads, notes, tails, strict=True)
        ]

    def _note_tags(
        self, chunks: list[Chunk], fields: list[TagField]
    ) -> list[list[tuple[str, str]]]:
        """The attributes of each note, and nothing for each document.

        Without a memory in the manifest there is no note: a page that has the
        same front matter keeps the vector and the words that it had.
        """
        if self.settings.memory_folder is None:
            return [[] for _ in chunks]
        noted = [i for i, chunk in enumerate(chunks) if is_note(chunk.metadata)]
        found: list[list[tuple[str, str]]] = [[] for _ in chunks]
        projected = project_many([chunks[i].metadata for i in noted], fields)
        for i, tags in zip(noted, projected, strict=True):
            found[i] = tags
        return found

    def _fields(self) -> tuple[list[TagField], list[TagField]]:
        return (
            parse_tag_fields(self.settings.prefix_fields),
            parse_tag_fields(self.settings.suffix_fields),
        )

    def tag_blocks(self, chunks: list[Chunk]) -> list[str]:
        """Return each chunk's prefix and suffix lines (empty with no fields).

        Stored in the ``tags`` column so the keyword index can match them when
        ``settings.bm25`` is on.
        """
        prefix, suffix = self._fields()
        if not prefix and not suffix:
            return ["" for _ in chunks]
        heads, tails = project_placed(
            [chunk.metadata for chunk in chunks], prefix, suffix
        )
        return [
            "\n".join(block for block in (render_block(h), render_block(t)) if block)
            for h, t in zip(heads, tails, strict=True)
        ]

    def _write_rows(
        self,
        rows: list[tuple[Chunk, str, list[float]]],
        stamp: datetime.datetime,
    ) -> None:
        """Upsert ``(chunk, etag, vector)`` rows with set-based statements.

        Shared by :meth:`put_vectors` and the folder indexer. Each sub-batch is
        one ``DELETE ... IN`` and one ``INSERT ... SELECT unnest(...)`` instead
        of two statements per row, about 6x faster, and the whole call runs in
        one transaction, so a failure leaves no partial batch. An id repeated
        within the call keeps its last occurrence, as row-by-row upserts did.
        ``stamp`` is stored in UTC: the column has no time zone, and DuckDB
        would convert an aware time to the zone of the machine.
        """
        latest: dict[str, tuple[Chunk, str, list[float]]] = {}
        for row in rows:
            latest[row[0].chunk_id] = row
        unique = list(latest.values())
        if not unique:
            return
        if stamp.tzinfo is not None:
            stamp = stamp.astimezone(datetime.UTC).replace(tzinfo=None)
        self._require_locators([row[0] for row in unique])
        prefixes = self.tag_blocks([row[0] for row in unique])
        with self.writing():
            self._mark_stale()  # committed before the transaction, see _mark_stale
            self._con.execute("BEGIN TRANSACTION")
            try:
                self._record_embedding_model()
                for start in range(0, len(unique), _WRITE_BATCH):
                    end = start + _WRITE_BATCH
                    self._write_sub_batch(unique[start:end], prefixes[start:end], stamp)
                self._record_projection()
                self._con.execute("COMMIT")
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            self._slugs = None

    def check_embedding_model(self) -> None:
        """Refuse to compare or mix vectors of two embedding models.

        An empty database fits any model.

        Raises:
            EmbeddingMismatchError: another model built the stored vectors.
        """
        difference = provenance.mismatch(
            provenance.read(self._con),
            provenance.stored_dimensions(self._con),
            self.embedder.model_identifier,
            self._dimensions,
        )
        if difference is None:
            return
        self.check_dimensions()
        if self.count():
            raise EmbeddingMismatchError(
                f"{self.settings.db_path} was {difference}. Set the embeddings to "
                "the model that built it, or index the folder again to embed "
                "every document with the configured one"
            )

    def check_dimensions(self) -> None:
        """Refuse a model whose vectors do not fit the embedding column.

        The column of an empty database takes the width of the model instead.

        Raises:
            EmbeddingMismatchError: the widths differ.
        """
        stored = provenance.stored_dimensions(self._con)
        if stored is None or stored == self._dimensions:
            return
        if not self._read_only and self.count() == 0:
            self._resize_embedding_column()
            return
        difference = provenance.mismatch(
            provenance.read(self._con),
            stored,
            self.embedder.model_identifier,
            self._dimensions,
        )
        raise EmbeddingMismatchError(
            f"{self.settings.db_path} was {difference}. Set the embeddings to the "
            "model that built it. To change the model, delete the file, or name "
            "another database, then index again"
        )

    def _resize_embedding_column(self) -> None:
        """Give the embedding column of an empty table the width of the model."""
        with self.writing():
            # DuckDB refuses to change a column while the table has indexes.
            self._con.execute("DROP INDEX IF EXISTS idx_chunks_chunk_id")
            self._con.execute("DROP INDEX IF EXISTS idx_chunks_etag")
            self._con.execute(
                "ALTER TABLE chunks ALTER embedding "
                f"SET DATA TYPE FLOAT[{self._dimensions}]"
            )
            self._ensure_schema()  # creates the indexes again

    def _write_embedding_record(self, record: EmbeddingRecord) -> None:
        self.write_state(provenance.EMBEDDING_MODEL_KEY, record.model_dump_json())

    def _record_embedding_model(self) -> None:
        """Record the model of the rows being written, in their transaction.

        Rows of unknown origin stay so: only a folder run, which embeds every
        document that changed, vouches for a database that has no record.
        """
        model = self.embedder.model_identifier
        record = provenance.read(self._con)
        if record is not None and record.model == model:
            return
        empty = self.count() == 0
        if record is None and not empty:
            return
        self._write_embedding_record(
            EmbeddingRecord(
                model=model,
                dimensions=self._dimensions,
                previous=None if empty or record is None else record.model,
            )
        )

    def changing_embedding_model(self) -> bool:
        """True while vectors of a previous model may remain in the database."""
        record = provenance.read(self._con)
        return record is not None and (
            record.previous is not None
            or record.model != self.embedder.model_identifier
        )

    def settle_embedding_model(self) -> None:
        """Record that every stored vector comes from the configured model."""
        record = EmbeddingRecord(
            model=self.embedder.model_identifier, dimensions=self._dimensions
        )
        if provenance.read(self._con) != record:
            self._write_embedding_record(record)

    def _record_memory(self) -> None:
        """Record where the notes are, or forget it without a memory."""
        prefix = self.settings.memory_prefix
        if self.read_state(MEMORY_PREFIX_KEY) == prefix:
            return
        if prefix is None:
            self._con.execute(
                "DELETE FROM index_state WHERE key = ?", [MEMORY_PREFIX_KEY]
            )
        else:
            self.write_state(MEMORY_PREFIX_KEY, prefix)

    def _record_projection(self) -> None:
        """Record the fields the stored rows were embedded with, for SQL.

        The ``kb_projection`` view reads it, so a quality gate can compare the
        projection of the index with the one the manifest declares now.
        """
        prefix, suffix = self._fields()
        fields = [
            {"placement": placement, "label": field.label, "path": field.path}
            for placement, group in (("prefix", prefix), ("suffix", suffix))
            for field in group
        ]
        projection: dict = {"fields": fields, "bm25": bool(self.settings.bm25)}
        if self.settings.memory_folder is not None:
            projection["note_fields"] = [field.model_dump() for field in NOTE_FIELDS]
        value = json.dumps(projection)
        self._con.execute(
            "INSERT OR REPLACE INTO index_state VALUES (?, ?)", [PROJECTION_KEY, value]
        )

    def _write_sub_batch(
        self,
        rows: list[tuple[Chunk, str, list[float]]],
        prefixes: list[str],
        stamp: datetime.datetime,
    ) -> None:
        ids = [chunk.chunk_id for chunk, _, _ in rows]
        noted = self._note_tags([chunk for chunk, _, _ in rows], NOTE_FIELDS)
        self._con.execute(
            "DELETE FROM chunks WHERE chunk_id IN (SELECT unnest(?))", [ids]
        )
        self._con.execute(
            f"""
            INSERT INTO chunks
                (chunk_id, text, locator, position, title, metadata,
                 etag, stamped_at, embedding, tags, note_tags)
            SELECT unnest($ids), unnest($texts), unnest($locators),
                   unnest($positions), unnest($titles), unnest($metadatas),
                   unnest($etags), unnest($stamps),
                   unnest($embeddings)::FLOAT[{self._dimensions}],
                   unnest($tags), unnest($note_tags)
            """,
            {
                "ids": ids,
                "texts": [chunk.text for chunk, _, _ in rows],
                "locators": [chunk.locator for chunk, _, _ in rows],
                "positions": [chunk.position for chunk, _, _ in rows],
                "titles": [chunk.title for chunk, _, _ in rows],
                "metadatas": [json.dumps(chunk.metadata) for chunk, _, _ in rows],
                "etags": [etag for _, etag, _ in rows],
                "stamps": [stamp] * len(rows),
                "embeddings": [vector for _, _, vector in rows],
                "tags": prefixes,
                "note_tags": [render_block(tags) for tags in noted],
            },
        )
        self.sync_attributes([chunk for chunk, _, _ in rows])

    def sync_attributes(self, chunks: list[Chunk]) -> None:
        """Replace the derived attribute rows of the given chunks.

        Called inside the write transaction, so rows and their chunks commit
        together. One row is written per scalar metadata leaf and per array
        element; paths match the ``kb_annotations`` view.
        """
        ids = [chunk.chunk_id for chunk in chunks]
        if not ids:
            return
        self._con.execute(
            "DELETE FROM chunk_attributes WHERE chunk_id IN (SELECT unnest(?))",
            [ids],
        )
        rows = [
            (chunk.chunk_id, *row)
            for chunk in chunks
            for row in attribute_rows(chunk.metadata)
        ]
        if rows:
            self._con.executemany(
                "INSERT INTO chunk_attributes "
                "(chunk_id, path, value, num, flag, type) VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )

    def merge_metadata(self, updates: dict[str, dict]) -> None:
        """Merge keys into the metadata of existing chunks, without re-embedding.

        ``updates`` maps a chunk id to the keys to merge; a key whose value is
        ``None`` is removed instead. The JSON column and the derived attribute
        rows change in one transaction, and chunks absent from the index are
        ignored. The keyword index is untouched: metadata is not indexed text.
        """
        if not updates:
            return
        rows = self._con.execute(
            "SELECT chunk_id, metadata FROM chunks "
            "WHERE chunk_id IN (SELECT unnest(?))",
            [list(updates)],
        ).fetchall()
        chunks = []
        for chunk_id, metadata in rows:
            merged = dict(json.loads(metadata))
            for key, value in updates[chunk_id].items():
                if value is None:
                    merged.pop(key, None)
                else:
                    merged[key] = value
            chunks.append(Chunk(chunk_id=chunk_id, text="", metadata=merged))
        if not chunks:
            return
        with self.writing():
            self._con.execute("BEGIN TRANSACTION")
            try:
                self._con.executemany(
                    "UPDATE chunks SET metadata = ? WHERE chunk_id = ?",
                    [(json.dumps(chunk.metadata), chunk.chunk_id) for chunk in chunks],
                )
                self.sync_attributes(chunks)
                self._con.execute("COMMIT")
            except BaseException:
                self._con.execute("ROLLBACK")
                raise

    def delete_attributes(self, chunk_ids: list[str]) -> None:
        """Remove derived rows for deleted chunks, in the caller's transaction."""
        if chunk_ids:
            self._con.execute(
                "DELETE FROM chunk_attributes WHERE chunk_id IN (SELECT unnest(?))",
                [chunk_ids],
            )

    def add_texts(
        self,
        ids: list[str],
        texts: list[str],
        metadatas: list[dict] | None = None,
        titles: list[str] | None = None,
        locator: str | None = None,
        source: str | None = None,
    ) -> None:
        """Chunk-first convenience: upsert raw texts with ids and metadata.

        ``locator`` names the document of the batch. When it is omitted, each
        item falls back to the ``locator`` key of its metadata, then to the
        deprecated ``source`` key. ``source`` is the deprecated name of
        ``locator``, kept for one release. A chunk with no locator is
        rejected by :meth:`put_vectors`.
        """
        locator = locator or source
        metadatas = metadatas or [{} for _ in texts]
        titles = titles or ["" for _ in texts]
        chunks = [
            Chunk(
                chunk_id=chunk_id,
                text=text,
                locator=locators.as_locator(
                    locator or metadata.get("locator") or metadata.get("source", "")
                ),
                title=title,
                metadata=metadata,
            )
            for chunk_id, text, metadata, title in zip(
                ids, texts, metadatas, titles, strict=True
            )
        ]
        self.put_vectors(chunks)

    def get_vectors(self, chunk_ids: list[str]) -> list[Chunk]:
        """Fetch chunks by id, in the order the ids were given."""
        if not chunk_ids:
            return []
        placeholders = ", ".join(["?"] * len(chunk_ids))
        rows = self._con.execute(
            f"""
            SELECT chunk_id, text, locator, position, title, metadata, etag
            FROM chunks WHERE chunk_id IN ({placeholders})
            """,
            chunk_ids,
        ).fetchall()
        by_id = {row[0]: self._row_to_chunk(row) for row in rows}
        return [by_id[cid] for cid in chunk_ids if cid in by_id]

    def list_vectors(self, limit: int | None = None) -> list[Chunk]:
        """List stored chunks, ordered by locator then position."""
        sql = (
            "SELECT chunk_id, text, locator, position, title, metadata, etag "
            "FROM chunks ORDER BY locator, position"
        )
        params: list = []
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self._con.execute(sql, params).fetchall()
        return [self._row_to_chunk(row) for row in rows]

    def locator_slugs(self) -> dict[str, str]:
        """The fragment slug of every document locator, cached until a write.

        Two locators that normalize to the same slug are disambiguated by a
        short hash of the locator.
        """
        if self._slugs is None:
            self._slugs = fragments.locator_slugs(self._con)
        return self._slugs

    def chunks_of_locator(self, locator: str) -> list[Chunk]:
        """The chunks of one document, in fragment order (position, then id)."""
        rows = self._con.execute(
            "SELECT chunk_id, text, locator, position, title, metadata, etag "
            "FROM chunks WHERE locator = ? ORDER BY position, chunk_id",
            [locator],
        ).fetchall()
        return [self._row_to_chunk(row) for row in rows]

    def source_slugs(self) -> dict[str, str]:
        """Deprecated name of :meth:`locator_slugs`, kept for one release."""
        return self.locator_slugs()

    def chunks_of_source(self, source: str) -> list[Chunk]:
        """Deprecated name of :meth:`chunks_of_locator`, kept for one release."""
        return self.chunks_of_locator(source)

    def _assign_fragments(self, results: list[SearchResult]) -> None:
        """Fill ``fragment`` on each hit from the index's slugs and ordinals."""
        if not results:
            return
        slugs = self.locator_slugs()
        numbers = fragments.chunk_ordinals(
            self._con, {result.chunk.locator for result in results}
        )
        for result in results:
            slug = slugs[result.chunk.locator]
            result.fragment = fragments.fragment_of(
                slug, numbers[result.chunk.chunk_id]
            )

    def get_document(
        self,
        reference: str,
        from_line: int | None = None,
        max_lines: int | None = None,
        max_bytes: int | None = None,
        line_numbers: bool = True,
    ) -> DocumentText:
        """Read one document by reference, with line numbers and a cap.

        ``reference`` is a locator path, a slug, a fragment (``slug#N``) or an
        exact chunk id (``locator:position``, or the PDF ``locator#pN:M``), as
        :func:`duckdb_vectors.fragments.resolve_reference` parses them. A
        fragment or chunk id sets the first line to that chunk's first line;
        ``from_line`` overrides it. The text is read from the file under the
        pages folder when it still exists, and reassembled from the stored
        chunks otherwise.

        ``max_bytes`` defaults to ``settings.get_max_bytes`` and is clamped to
        ``settings.get_hard_max_bytes``. Truncation always cuts at a line
        boundary and is reported in ``truncated``, ``truncation_reason`` and
        ``next_from_line``; one line longer than the cap is clipped at a
        UTF-8 character boundary rather than dropped, so the document stays
        reachable.

        Raises:
            ValueError: a line bound is below 1.
            duckdb_vectors.fragments.ReferenceError: the reference does not
                resolve to one document, or the locator is binary or outside
                the pages folder.
        """
        for name, value in (
            ("from_line", from_line),
            ("max_lines", max_lines),
            ("max_bytes", max_bytes),
        ):
            if value is not None and value < 1:
                raise ValueError(f"{name} must be at least 1, got {value}")
        slugs = self.locator_slugs()
        resolved = fragments.resolve_reference(reference, slugs, slugs)
        chunks = self.chunks_of_locator(resolved.locator)
        if not chunks:
            raise fragments.ReferenceError(f"no chunks for {resolved.locator!r}")
        start_chunk = self._start_chunk(chunks, resolved, slugs)
        text, reassembled, stale = self._document_text(resolved.locator, chunks)
        lines = text.splitlines()
        if from_line is None and start_chunk == 0:
            start = 1
        else:
            starts = fragments.start_lines(text, [chunk.text for chunk in chunks])
            start = starts[start_chunk] if from_line is None else from_line
        available = lines[start - 1 :]
        chosen, reason = self._read_bounded(available, start, max_lines, max_bytes)
        truncated = len(chosen) < len(available)
        rendered = "\n".join(
            f"{number:>6}  {line}" if line_numbers else line for number, line in chosen
        )
        number = start_chunk + 1
        if from_line is not None:
            # The last chunk that starts at this line or before.
            number = max(1, sum(line <= from_line for line in starts))
        return DocumentText(
            locator=resolved.locator,
            slug=slugs[resolved.locator],
            fragment=fragments.fragment_of(slugs[resolved.locator], number),
            text=rendered,
            total_lines=len(lines),
            lines_returned=len(chosen),
            next_from_line=chosen[-1][0] + 1 if truncated and chosen else len(lines),
            truncated=truncated,
            truncation_reason=reason if truncated else "",
            reassembled=reassembled,
            stale=stale,
        )

    def _start_chunk(
        self, chunks: list[Chunk], resolved: fragments.Reference, slugs: dict[str, str]
    ) -> int:
        """The 0-based index of the chunk a reference starts at."""
        if resolved.chunk_id is not None:
            ids = [chunk.chunk_id for chunk in chunks]
            if resolved.chunk_id not in ids:
                raise fragments.ReferenceError(
                    f"no chunk {resolved.chunk_id!r} in {resolved.locator!r}"
                )
            return ids.index(resolved.chunk_id)
        if resolved.number is not None:
            if resolved.number > len(chunks):
                raise fragments.ReferenceError(
                    f"no chunk {slugs[resolved.locator]}#{resolved.number}; "
                    f"the document has {len(chunks)} chunks "
                    f"(1-{len(chunks)})"
                )
            return resolved.number - 1
        return 0

    def _document_text(
        self, locator: str, chunks: list[Chunk]
    ) -> tuple[str, bool, bool | None]:
        """The full text of a document, its reassembled flag and its staleness.

        Reads the file under the pages folder when it is still there, so the
        returned text is the true one, with its line endings normalized to
        ``\n`` so a CRLF file still matches the stored chunk texts; otherwise
        joins the stored chunks in order. That join is lossless for text and
        Markdown at the default zero overlap, and loses what the PDF chunker
        drops (running lines) and any stripped frontmatter, as the chunkers
        reference documents.
        """
        root = self.settings.pages
        path = self._file_path(locator)
        if path is not None:
            try:
                path.resolve().relative_to(root.resolve())
            except ValueError:
                raise fragments.ReferenceError(
                    f"{locator!r} is outside the pages folder {str(root)!r}"
                ) from None
            if path.is_file():
                data = path.read_bytes()
                if b"\x00" in data:
                    raise fragments.ReferenceError(
                        f"{locator!r} is not a text document"
                    )
                database = Path(self.settings.db_path)
                stale: bool | None = None
                newer = (
                    database.exists()
                    and path.stat().st_mtime > database.stat().st_mtime
                )
                if newer:
                    stale = True
                text = data.decode("utf-8", errors="replace")
                return "\n".join(text.splitlines()), False, stale
        return "\n".join(chunk.text for chunk in chunks), True, None

    def _file_path(self, locator: str) -> Path | None:
        """The file behind a ``file://`` locator, or None when there is none.

        A legacy value without a scheme is read as a path, during the
        transition from the bare source.
        """
        try:
            parsed = locators.parse(locator)
        except locators.LocatorError:
            return self.settings.pages / locator
        if parsed.scheme != locators.FILE_SCHEME:
            return None
        return self.settings.pages / parsed.path

    def _read_bounded(
        self,
        lines: list[str],
        start: int,
        max_lines: int | None,
        max_bytes: int | None,
    ) -> tuple[list[tuple[int, str]], str]:
        """Take whole lines under both caps; return them and the stopping reason.

        ``lines`` are the available lines from ``start``. A first line longer
        than the byte cap is clipped to fit, so a caller always gets text.
        """
        cap = min(
            max_bytes if max_bytes is not None else self.settings.get_max_bytes,
            self.settings.get_hard_max_bytes,
        )
        chosen: list[tuple[int, str]] = []
        used = 0
        for offset, line in enumerate(lines):
            size = len(line.encode("utf-8")) + 1
            if max_lines is not None and len(chosen) >= max_lines:
                return chosen, "max_lines"
            if used + size > cap:
                if not chosen:
                    chosen.append((start + offset, _clip(line, cap)))
                return chosen, "max_bytes"
            chosen.append((start + offset, line))
            used += size
        return chosen, ""

    def delete_vectors(self, chunk_ids: list[str]) -> int:
        """Delete chunks by id; returns the number of rows removed."""
        if not chunk_ids:
            return 0
        placeholders = ", ".join(["?"] * len(chunk_ids))
        with self.writing():
            self._mark_stale()
            removed = self._con.execute(
                f"""
                DELETE FROM chunks WHERE chunk_id IN ({placeholders})
                RETURNING chunk_id
                """,
                chunk_ids,
            ).fetchall()
            self.delete_attributes(chunk_ids)
            self._slugs = None
        return len(removed)

    def refresh_graph(
        self,
        rows: dict[str, list[tuple[str, ...]]] | None,
        namespace: str = "",
        prefixes: dict[str, str] | None = None,
    ) -> bool:
        """Write the graph tables of a SKOS scheme; returns whether they changed.

        ``rows`` maps ``concepts``, ``concept_edges`` and ``chunk_subjects`` to
        their rows (see :func:`duckdb_vectors.skos.graph_rows`), or is ``None``
        when no scheme is set, which drops the tables. ``prefixes`` maps the
        prefixes of the scheme to their namespaces: chunks store the prefixed
        name of a concept, and the tables its IRI. The tables are rewritten
        only when the fingerprint of their rows differs from the stored one, so
        an unchanged knowledge base writes nothing.
        """
        stored = self._state(_GRAPH_KEY)
        if rows is None:
            if stored is None:
                return False
            for table in GRAPH_TABLES:
                self._con.execute(f"DROP TABLE IF EXISTS {table}")
            self._con.execute(
                "DELETE FROM index_state WHERE key IN (?, ?, ?)",
                [_GRAPH_KEY, _GRAPH_NAMESPACE_KEY, GRAPH_PREFIXES_KEY],
            )
            return True
        payload = json.dumps([namespace, prefixes, rows], sort_keys=True)
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        if fingerprint == stored:
            return False
        self._con.execute("BEGIN TRANSACTION")
        try:
            for table, columns in GRAPH_TABLES.items():
                self._con.execute(f"CREATE OR REPLACE TABLE {table} ({columns})")
                if rows[table]:
                    marks = ", ".join(["?"] * len(rows[table][0]))
                    self._con.executemany(
                        f"INSERT INTO {table} VALUES ({marks})",
                        [list(row) for row in rows[table]],
                    )
            self._con.executemany(
                "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
                [
                    [_GRAPH_KEY, fingerprint],
                    [_GRAPH_NAMESPACE_KEY, namespace],
                    [GRAPH_PREFIXES_KEY, json.dumps(prefixes or {})],
                ],
            )
            self._con.execute("COMMIT")
        except BaseException:
            self._con.execute("ROLLBACK")
            raise
        return True

    def graph_namespace(self) -> str | None:
        """The namespace of the scheme behind the graph tables, or ``None``."""
        return self._state(_GRAPH_NAMESPACE_KEY)

    def _state(self, key: str) -> str | None:
        row = self._con.execute(
            "SELECT value FROM index_state WHERE key = ?", [key]
        ).fetchone()
        return str(row[0]) if row else None

    def read_state(self, key: str) -> str | None:
        """Return the value stored under ``key`` in ``index_state``, or ``None``."""
        return self._state(key)

    def write_state(self, key: str, value: str) -> None:
        """Store ``value`` under ``key`` in ``index_state``, replacing any value."""
        self.require_writable()
        self._con.execute(
            "INSERT OR REPLACE INTO index_state VALUES (?, ?)", [key, value]
        )

    def count(self) -> int:
        """Return the number of stored chunks."""
        row = self._con.execute("SELECT COUNT(*) FROM chunks").fetchone()
        return int(row[0]) if row else 0

    def attribute_paths(self) -> list[str]:
        """Return the metadata paths of the stored chunks, sorted.

        A list attribute ends with ``[*]``, for example ``$.topics[*]``.
        """
        rows = self._con.execute(
            "SELECT DISTINCT path FROM chunk_attributes ORDER BY path"
        ).fetchall()
        return [row[0] for row in rows]

    def _metadata_clause(
        self,
        filter: dict | None,
        fields: bool = False,
        concepts: Mapping[str, str] | None = None,
        groups: Iterable[str] | None = None,
        hidden: str = "",
    ) -> tuple[str, dict]:
        """Build a named-parameter WHERE clause for the convenience filter.

        Returns the SQL fragment and the named-parameter values. Keys are
        namespaced (``f0``, ``f1``) to avoid colliding with the reserved
        ``embedding`` / ``q`` / ``top_k`` names. A list attribute matches with
        or without ``[*]``; an attribute that no chunk carries is absent, not
        an error. ``fields`` and ``concepts`` are those of :meth:`query`.
        ``groups`` are read from the saved drafts when they are not given.
        ``hidden`` is the condition of the chunks to leave out.
        """
        conditions = [f"NOT ({hidden})"] if hidden else []
        if filter is not None:
            if groups is None and GROUP in filter:
                # The catalog imports this module.
                from duckdb_vectors.catalog import group_ids

                groups = group_ids(self._con)
            predicate = compile_filters(
                filter,
                self.attribute_paths(),
                strict=False,
                fields=fields,
                concepts=concepts,
                groups=groups,
            )
            conditions += [predicate] if predicate else []
        return (" WHERE " + " AND ".join(conditions) if conditions else ""), {}

    def _replaced_notes(self) -> str:
        """The SQL condition of a note that is superseded or retired.

        Empty without a memory. A page outside of its folder is never a note,
        even with an attribute ``memory.status`` of its own.
        """
        prefix = self.settings.memory_prefix
        if prefix is None:
            return ""
        quoted = prefix.replace("'", "''")
        return (
            f"starts_with(locator, '{quoted}') AND coalesce(json_extract_string("
            "metadata, '$.memory.status') IN ('superseded', 'retired'), false)"
        )

    def _distance_expr(self) -> str:
        return (
            f"array_cosine_distance(embedding, $embedding::FLOAT[{self._dimensions}])"
        )

    def _render(self, template: str, **tokens: str) -> str:
        """Substitute ``{token}`` placeholders in a ranking template."""
        rendered = template
        for name, value in tokens.items():
            rendered = rendered.replace("{" + name + "}", value)
        return rendered

    def _vector_ranking(
        self,
        embedding: list[float],
        top_k: int,
        filter: dict | None,
        vector_sql: str | None,
        fields: bool = False,
        concepts: Mapping[str, str] | None = None,
        groups: Iterable[str] | None = None,
        hidden: str = "",
    ) -> list[str]:
        template = vector_sql or self._vector_sql
        params: dict = {"embedding": embedding, "top_k": top_k}
        if template is None:
            # Default path keeps the convenience ``filter`` dict active.
            where, where_params = self._metadata_clause(
                filter, fields, concepts, groups, hidden
            )
            params.update(where_params)
            table = f"chunks{where}"
        else:
            # A custom SELECT owns its WHERE; the ``filter`` dict is ignored.
            table = "chunks"
        sql = self._render(
            template or DEFAULT_VECTOR_SQL,
            table=table,
            distance=self._distance_expr(),
            top_k="$top_k",
        )
        rows = self._con.execute(sql, params).fetchall()
        return [row[0] for row in rows]

    def _text_ranking(
        self,
        text: str,
        top_k: int,
        filter: dict | None,
        text_sql: str | None,
        fields: bool = False,
        concepts: Mapping[str, str] | None = None,
        groups: Iterable[str] | None = None,
        hidden: str = "",
    ) -> list[str]:
        bm25 = "fts_main_chunks.match_bm25(chunk_id, $q)"
        template = text_sql or self._text_sql
        if "{distance}" in (template or ""):
            raise ValueError(
                "text_sql uses {distance}, which only vector_sql can use: rank with "
                "{bm25} instead"
            )
        params: dict = {"q": text, "top_k": top_k}
        if template is None:
            where, where_params = self._metadata_clause(
                filter, fields, concepts, groups, hidden
            )
            params.update(where_params)
            table = f"chunks{where}"
        else:
            table = "chunks"
        sql = self._render(
            template or DEFAULT_TEXT_SQL,
            table=table,
            bm25=bm25,
            top_k="$top_k",
        )
        # A custom SELECT may ignore a parameter, and DuckDB refuses unused ones.
        params = {name: value for name, value in params.items() if f"${name}" in sql}
        with _keyword_lock(self.settings.db_path):
            self._ensure_keyword_index()
            try:
                rows = self._con.execute(sql, params).fetchall()
            except duckdb.CatalogException:
                # An empty store has no FTS index. Any other failure is raised:
                # a vector-only answer would look like a complete one.
                if self.count() == 0:
                    return []
                raise
        return [row[0] for row in rows]

    def query_vectors(
        self,
        embedding: list[float],
        top_k: int | None = None,
        filter: dict | None = None,
        vector_sql: str | None = None,
    ) -> list[SearchResult]:
        """Pure vector search by a precomputed query embedding.

        ``vector_sql`` overrides the ranking SELECT for this call (precedence:
        per-call > ``Settings`` > built-in default). A custom SELECT owns its
        own WHERE and supersedes the ``filter`` dict.

        Raises:
            EmbeddingMismatchError: the stored vectors have another width.
        """
        top_k = self.settings.top_k if top_k is None else top_k
        self.check_dimensions()
        ranking = self._vector_ranking(embedding, top_k, filter, vector_sql)
        results = []
        for rank, chunk_id in enumerate(ranking, start=1):
            chunk = self.get_vectors([chunk_id])[0]
            results.append(
                SearchResult(
                    chunk=chunk,
                    score=1.0 / (RRF_K + rank),
                    vector_rank=rank,
                )
            )
        self._assign_fragments(results)
        return results

    def query(
        self,
        text: str,
        top_k: int | None = None,
        filter: dict | None = None,
        hybrid: bool = True,
        vector_sql: str | None = None,
        text_sql: str | None = None,
        fields: bool = False,
        concepts: Mapping[str, str] | None = None,
        groups: Iterable[str] | None = None,
        current_notes: bool = False,
    ) -> list[SearchResult]:
        """Hybrid search from a query string (embeds internally).

        Fuses the vector ranking and the BM25 ranking with Reciprocal Rank
        Fusion. Set ``hybrid=False`` for vector-only search. ``top_k`` defaults to
        ``settings.top_k`` (20).

        ``vector_sql`` / ``text_sql`` override each ranking SELECT for this
        call (precedence: per-call > ``Settings`` > built-in default). A custom
        SELECT owns its own WHERE and supersedes the ``filter`` dict for that
        signal. Templates may reference the search text as the bound parameter
        ``$q`` and use the tokens ``{table}``, ``{distance}``, ``{bm25}``,
        ``{top_k}``.

        With ``fields``, the names ``locator``, ``title``, ``position`` and
        ``indexed_at`` of ``filter`` are the built-in fields of a chunk, and
        ``$.title`` is the attribute. ``concepts`` maps the concept ids to their
        IRIs, for the operator ``under``.

        ``cluster_group`` in ``filter`` is a group of a saved draft, with or
        without ``fields``; ``$.cluster_group`` is the attribute. ``groups``
        holds the ids that it may name, read from the drafts by default.

        ``current_notes`` leaves out the notes of the memory that are superseded
        or retired. Documents are never concerned.

        Raises:
            EmbeddingMismatchError: another model built the stored vectors.
            FilterError: an invalid filter, or an unknown group.
            ReadOnlyDatabaseError: the keyword index is out of date and the
                file cannot be written to rebuild it.
        """
        top_k = self.settings.top_k if top_k is None else top_k
        self.check_embedding_model()
        embedding = embed_queries(self.embedder, [text])[0]
        fetch = max(top_k * 4, top_k)
        hidden = self._replaced_notes() if current_notes else ""
        vector_ranking = self._vector_ranking(
            embedding, fetch, filter, vector_sql, fields, concepts, groups, hidden
        )
        text_ranking = (
            self._text_ranking(
                text, fetch, filter, text_sql, fields, concepts, groups, hidden
            )
            if hybrid
            else []
        )
        custom = vector_sql or text_sql or self._vector_sql or self._text_sql
        if hidden and custom:
            # A custom SELECT owns its WHERE, so its ranking may still hold some.
            rows = self._con.execute(f"SELECT chunk_id FROM chunks WHERE {hidden}")
            replaced = {row[0] for row in rows.fetchall()}
            vector_ranking = [cid for cid in vector_ranking if cid not in replaced]
            text_ranking = [cid for cid in text_ranking if cid not in replaced]

        vector_rank = {cid: i + 1 for i, cid in enumerate(vector_ranking)}
        text_rank = {cid: i + 1 for i, cid in enumerate(text_ranking)}

        fused: dict[str, float] = {}
        for cid, rank in vector_rank.items():
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)
        for cid, rank in text_rank.items():
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)

        ordered = sorted(fused.items(), key=lambda item: item[1], reverse=True)
        ordered = ordered[:top_k]

        results = []
        for cid, score in ordered:
            chunk = self.get_vectors([cid])[0]
            results.append(
                SearchResult(
                    chunk=chunk,
                    score=score,
                    vector_rank=vector_rank.get(cid),
                    text_rank=text_rank.get(cid),
                )
            )
        self._assign_fragments(results)
        return results

    def _rebuild_fts(self) -> None:
        """Rebuild the BM25 index over the chunk text and title.

        With ``settings.bm25`` the tag lines are indexed too (the ``tags``
        column), so a query token that only a tag carries still matches. So are
        the attributes of notes, with any setting (the ``note_tags`` column).

        The index is built with ``stemmer='none'`` and ``stopwords='none'`` on
        purpose. Semantic (vector) search already covers meaning and synonyms
        across languages; the lexical signal is kept only for what vectors miss
        — exact short tokens such as acronyms, codes, and single-keyword
        queries. Stemming and stopword removal would tie this to one language
        and blur exact tokens without improving relevance, so BM25 here is a
        language-agnostic exact-token match. Digits are part of the tokens: see
        ``_TOKEN_SEPARATORS``.
        """
        with _keyword_lock(self.settings.db_path):
            self._rebuild_fts_locked()

    def _rebuild_fts_locked(self) -> None:
        con = self._con
        with extensions.required("fts"):
            con.execute("INSTALL fts")
            con.execute("LOAD fts")
        if self.count() == 0:
            try:
                self._con.execute("PRAGMA drop_fts_index('chunks')")
            except duckdb.Error:
                pass
        else:
            columns = ", ".join(f"'{field}'" for field in self._keyword_fields())
            self._con.execute(
                f"""
                PRAGMA create_fts_index(
                    'chunks', 'chunk_id', {columns},
                    stemmer = 'none', stopwords = 'none',
                    ignore = '{_TOKEN_SEPARATORS}', overwrite = 1
                )
                """
            )
        # Only a completed rebuild clears the marker.
        self._con.execute(
            "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
            [_KEYWORD_FIELDS_KEY, ",".join(self._keyword_fields())],
        )
        self._con.execute(
            "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
            [_KEYWORD_INDEX_KEY, _CURRENT],
        )
        self._keyword_dirty = False
