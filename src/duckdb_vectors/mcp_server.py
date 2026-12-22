"""MCP server exposing duckdb-vectors retrieval as tools, over stdio or HTTP.

Any MCP client (Docker Agent, Claude Desktop, Claude Code, Cursor) can spawn
``duckdb-vectors mcp`` as a subprocess and call the ``search`` tool, or reach
the same tools over Streamable HTTP with ``duckdb-vectors mcp --http``. The
server is built on the official ``mcp`` SDK.

Note on the import path: in the ``mcp`` 2.x SDK the server class formerly named
``FastMCP`` is ``MCPServer`` (``from mcp.server.mcpserver import MCPServer``);
its ``.run(transport="stdio")`` serves over stdio, matching the subprocess
model MCP clients use.

Every tool opens a :class:`VectorStore` on the resolved :class:`Settings` for
each call, sharing one embedder for the server's lifetime so the model loads
once. The store opens writable (its single mode) and ensures its schema,
so a call can create the database file and its tables when they are missing.
``search``, ``report`` and every discovery tool never add, change, or delete
indexed chunks. ``schema``, ``stat``, ``find``, ``count`` and ``vocabulary``
open the file read-only instead, locked down so no statement reaches the file
system or the network, for one call only.
When a folder is configured, the ``index`` tool re-indexes that folder, and
only that folder, in a background job. No tool ever changes the documents.
"""

import base64
import datetime
import hashlib
import json
import os
import sys
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _dist_version
from pathlib import Path
from typing import Annotated, Any, Literal

import duckdb
import pydantic_core
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import CallToolResult, ContentBlock, TextContent, ToolAnnotations
from pydantic import BaseModel, Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from duckdb_vectors import catalog
from duckdb_vectors import locator as locators
from duckdb_vectors.attribute_stats import (
    ATTRIBUTES_TABLE,
    STATS_KEY,
    VOCABULARY_TABLE,
)
from duckdb_vectors.catalog import CatalogError
from duckdb_vectors.chunkers.base import Chunker
from duckdb_vectors.clustering import (
    NOISE,
    STATE_KEY,
    ClusteringError,
    group_rows,
    has_groups,
    parse_state,
)
from duckdb_vectors.clustering import run as cluster_documents
from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.base import Embedder
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.filters import FilterError, compile_filters
from duckdb_vectors.formatting import format_context
from duckdb_vectors.fragments import chunk_ordinals, fragment_of, locator_slugs
from duckdb_vectors.indexer import (
    IndexProgress,
    index_folder,
    read_index_job,
    settle_index_job,
    settled,
)
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.provenance import EmbeddingMismatchError
from duckdb_vectors.skos import load_scheme
from duckdb_vectors.statements import connect_locked
from duckdb_vectors.store import ReadOnlyDatabaseError, VectorStore

_SERVER_DESCRIPTION = (
    "A local, embedded knowledge base over a DuckDB index: hybrid semantic "
    "(vector) and exact-token (keyword) retrieval, with typed filters over "
    "chunk metadata for search, enumeration and counting."
)

_SERVER_INSTRUCTIONS = (
    "This server fronts a local document knowledge base. Reach for it when a "
    "request needs grounding beyond your general knowledge, or contains "
    "acronyms, product codes, identifiers, or other keywords to match literally. "
    "Call `report` first to see whether the index covers the topic and what its "
    "sources are. Call `schema` for the attributes you can filter on, `stat` "
    "for their values and distributions, and `vocabulary` for canonical SKOS "
    "subjects and their hierarchy. Use `search` with a text question to find "
    "the most relevant chunks; add `filters` when you know attributes. Use "
    "`find` with filters when you need every matching chunk, paged with an "
    "opaque cursor, and `count` with the same filters to get a number or a "
    "grouping. `find` orders by `stamp` (most recent change first) by default, "
    "or by `locator`, `title` or `chunk_id` when you ask; a cursor must be "
    "reused with the same order. Use `get` with a locator, a slug, a "
    "fragment or a chunk id to read a whole document, numbered by line and "
    "capped by bytes and lines. `search` returns one "
    "ranked set and may return fewer chunks than requested under a selective "
    "filter. When `report` shows the indexing job running, the index is still "
    "being built: searches return what is indexed so far, so results may be "
    "incomplete; call `report` again later to see the progress. When the server "
    "has an `index` tool and the user says documents were added or changed, "
    "call `index` to refresh the index in the background, then `report` until "
    "the job is `idle`. When the user wants the archive grouped or a cluster "
    "map, call `cluster` after the index and read the groups with `clusters`: "
    "an index invalidates them, only the latest parameters are kept, and a "
    "group id may change. The tools return JSON and never change your documents: "
    "they only read the index, and opening it for `search` or `report` can "
    "create an empty database file if none exists. `get` also reads the "
    "indexed source files under the pages folder; no tool writes them, and no "
    "tool reaches the network. `search` embeds your query with the configured "
    "backend, which runs locally by default."
)


# Bounds for discovery and enumeration results: enough to be useful, not enough
# to flood an agent's context.
_MAX_FIND = 100
_MAX_SCHEMA = 500
_MAX_STAT = 10
_MAX_GROUPS = 20

# Sort tuple of a paged grouped count: count first, then the stored text and
# its type, so two values with the same text but different types stay distinct.
_GROUP_ORDER: tuple[tuple[str, str], ...] = (
    ("n", "DESC"),
    ("value", "ASC"),
    ("type", "ASC"),
)

# Sort tuples for `find`: column and direction, in keyset order. `stamp` keeps
# its original mixed direction; every other order reads forward, so the whole
# tuple is the cursor's tiebreaker chain.
_FIND_ORDERS: dict[str, tuple[tuple[str, str], ...]] = {
    "stamp": (("stamped_at", "DESC"), ("chunk_id", "ASC")),
    "locator": (("locator", "ASC"), ("position", "ASC"), ("chunk_id", "ASC")),
    "title": (
        ("title", "ASC"),
        ("locator", "ASC"),
        ("position", "ASC"),
        ("chunk_id", "ASC"),
    ),
    "chunk_id": (("chunk_id", "ASC"),),
}
_FIND_ROW_INDEX = {
    "chunk_id": 0,
    "locator": 2,
    "position": 3,
    "title": 4,
    "stamped_at": 6,
}


def _order_sql(order: str) -> tuple[str, str]:
    """Return the ORDER BY clause and keyset predicate for one `find` order."""
    columns = _FIND_ORDERS[order]
    order_by = ", ".join(f"{name} {direction}" for name, direction in columns)
    terms = []
    for index, (name, direction) in enumerate(columns):
        comparator = "<" if direction == "DESC" else ">"
        preceding = " AND ".join(f"{key} = ?" for key, _ in columns[:index])
        term = f"{name} {comparator} ?"
        terms.append(f"({preceding} AND {term})" if preceding else term)
    return order_by, " OR ".join(terms)


def _find_last(row: tuple, order: str) -> list:
    """Read the full sort tuple of a row for the cursor's `last` field."""
    last = []
    for name, _ in _FIND_ORDERS[order]:
        value = row[_FIND_ROW_INDEX[name]]
        last.append(value.isoformat() if hasattr(value, "isoformat") else value)
    return last


def _typed_group(value: str, type_name: str) -> object:
    """Return a group value with the type recorded at indexing time."""
    if type_name == "number":
        number = float(value)
        return int(number) if number.is_integer() else number
    if type_name == "boolean":
        return value.lower() == "true"
    return value


def _in_subtree(item: dict, root: str, concepts: list[dict]) -> bool:
    """Whether ``item`` is ``root`` or reachable through broader/narrower."""
    if item["iri"] == root:
        return True
    by_iri = {concept["iri"]: concept for concept in concepts}
    seen: set[str] = set()
    pending = [item]
    while pending:
        current = pending.pop()
        relations = current["broader"] + current["narrower"]
        for iri in relations:
            if iri == root:
                return True
            if iri not in seen and iri in by_iri:
                seen.add(iri)
                pending.append(by_iri[iri])
    return False


_BUILDING_NOTICE = (
    "The index is being built: these results cover only the documents indexed "
    "so far and may be incomplete. Call `report` to see the progress."
)


# What the tools of the data surface declare: they only read, and they reach
# nothing but the knowledge base.
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


class NoIndexError(ToolError):
    """The database is missing, or nothing was ever written to it."""

    def __init__(self) -> None:
        super().__init__("there is no index yet: no document was indexed")


@contextmanager
def open_catalog(settings: Settings) -> Iterator[duckdb.DuckDBPyConnection]:
    """A locked read-only connection for one tool call.

    Raises:
        ToolError: for an invalid request, a missing index or a database that
            does not open, with a message for the agent.
    """
    try:
        con = connect_locked(settings.db_path, settings.lock_timeout)
    except (FileNotFoundError, duckdb.CatalogException) as error:
        raise NoIndexError from error
    except (TimeoutError, duckdb.Error) as error:
        raise ToolError(f"cannot open {settings.db_path}: {error}") from error
    try:
        yield con
    except (CatalogError, FilterError) as error:
        raise ToolError(str(error)) from error
    finally:
        con.close()


class _StateOf:
    """The ``index_state`` of a locked connection, as a ``StateReader``."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def read_state(self, key: str) -> str | None:
        return catalog.read_state(self._con, key)


def _title_of(settings: Settings, folder: str | None) -> str:
    """The title of the manifest, else the name of the pages folder.

    A server that knows neither takes the name of its database file.
    """
    manifest = settings.manifest
    if manifest is not None and manifest.title:
        return manifest.title
    if folder is None and manifest is not None:
        folder = str(settings.pages)
    if folder is not None:
        return Path(folder).resolve().name
    return Path(settings.db_path).stem


def flagged(answer: dict[str, Any], building: bool) -> dict[str, Any]:
    """``answer``, saying that it may be incomplete while the index is built."""
    return {**answer, "indexing": "running"} if building else answer


def _resolve_version() -> str:
    """Return the installed package version, or ``""`` in a source checkout.

    The version is read from the distribution metadata so an MCP client sees the
    real ``vYYMMDD``-derived version at ``initialize``. An editable or source
    checkout without installed metadata has no version; fall back to an empty
    string so the server always builds.
    """
    try:
        return _dist_version("duckdb-vectors")
    except PackageNotFoundError:
        return ""


class _SharedEmbedder:
    """One embedder for the server's lifetime, loaded once under a lock.

    Building a fresh embedder per tool call reloaded the model on every search
    (about 1.15 s with the default backend). The server keeps a single instance
    instead, while each call still opens and closes its own store, so the
    database file lock stays as short as before. Tools run in worker threads,
    so the first load is serialized: concurrent first calls load the model
    once. Later calls skip the lock; ONNX Runtime and boto3 clients are
    thread-safe, and the hashing embedder is stateless.
    """

    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._lock = threading.Lock()
        self._dimensions_known = False
        self._loaded = False

    def for_store(self) -> Embedder:
        """Return the embedder with its dimension resolved.

        Backends whose dimension is not known up front probe it with a real
        embed, which loads the model; that probe runs once, under the lock.
        """
        if not self._dimensions_known:
            with self._lock:
                if not self._dimensions_known:
                    _ = self._embedder.dimensions
                    self._dimensions_known = True
        return self._embedder

    def for_query(self) -> Embedder:
        """Return the embedder with its model loaded, loading it once."""
        if not self._loaded:
            with self._lock:
                if not self._loaded:
                    self._embedder.embed(["warm-up"])
                    self._dimensions_known = True
                    self._loaded = True
        return self._embedder


class IndexingState(BaseModel):
    """The state of the indexing job, as the ``report`` tool returns it."""

    state: Literal["idle", "running", "failed"] = "idle"
    folder: str | None = None
    files_done: int = 0
    files_total: int = 0
    chunks: int = 0
    embedded: int = 0
    reused: int = 0
    started_at: str | None = None
    ended_at: str | None = None
    error: str | None = None


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


class _IndexingJob:
    """The one indexing job of a server, run in the foreground or in a thread.

    The job indexes with the server's shared embedder, loading the model under
    the same lock as the first search, so the two never load it twice. Its
    state is read by ``report`` and ``search`` from other threads, under a lock.
    """

    def __init__(
        self,
        settings: Settings,
        shared: "_SharedEmbedder",
        chunker: Chunker | None = None,
        exclude: Iterable[str | Path] = (),
    ) -> None:
        self._settings = settings
        self._shared = shared
        self._chunker = chunker
        self._exclude = tuple(exclude)
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._state = IndexingState()

    def snapshot(self) -> IndexingState:
        with self._lock:
            return self._state.model_copy()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._state.state == "running"

    def start(self, folder: str, recursive: bool, workers: int = 16) -> IndexingState:
        """Index ``folder`` in a daemon thread, unless a job is running.

        Returns the state of the job: the one started, or the running one. The
        check and the start are made under the lock, so concurrent calls start
        one job only.
        """
        with self._lock:
            if self._state.state == "running":
                return self._state.model_copy()
            self._begin(folder)
            started = self._state.model_copy()
        threading.Thread(
            target=self._run,
            args=(folder, recursive, False, workers),
            name="duckdb-vectors-indexing",
            daemon=True,
        ).start()
        return started

    def run(self, folder: str, recursive: bool, workers: int = 16) -> None:
        """Index ``folder`` now; an error is recorded, then raised."""
        with self._lock:
            self._begin(folder)
        self._run(folder, recursive, True, workers)

    def _begin(self, folder: str) -> None:
        """Mark the job running on ``folder``; the caller holds the lock."""
        self._cancel.clear()
        self._state = IndexingState(state="running", folder=folder, started_at=_now())

    def cancel(self) -> None:
        """Ask the running job to stop at its next batch boundary."""
        self._cancel.set()

    def _progress(self, progress: IndexProgress) -> bool:
        with self._lock:
            self._state = self._state.model_copy(update=progress.model_dump())
            cancelled = self._cancel.is_set()
        return not cancelled

    def _run(
        self, folder: str, recursive: bool, raise_errors: bool, workers: int = 16
    ) -> None:
        try:
            # Resolve the dimension before loading the model, so that `report`,
            # which needs only the dimension, does not wait for the load.
            self._shared.for_store()
            store = VectorStore(
                settings=self._settings, embedder=self._shared.for_query()
            )
            try:
                manifest = self._settings.manifest
                report = index_folder(
                    store,
                    folder,
                    chunker=self._chunker,
                    recursive=recursive,
                    exclude=self._exclude,
                    rules=manifest.indexing.rules() if manifest is not None else None,
                    progress=self._progress,
                    workers=workers,
                )
            finally:
                store.close()
        except Exception as error:
            message = f"{type(error).__name__}: {error}"
            with self._lock:
                self._state = self._state.model_copy(
                    update={"state": "failed", "error": message, "ended_at": _now()}
                )
            print(f"Indexing {folder} failed: {message}", file=sys.stderr, flush=True)
            if raise_errors:
                raise
            return
        with self._lock:
            self._state = self._state.model_copy(
                update={
                    "state": "idle",
                    "files_done": report.files,
                    "files_total": max(self._state.files_total, report.files),
                    "chunks": report.chunks,
                    "embedded": report.embedded,
                    "reused": report.reused,
                    "ended_at": _now(),
                }
            )
        print(
            f"Indexed {report.files} files, {report.chunks} chunks "
            f"({report.embedded} embedded, {report.reused} reused, "
            f"{report.written} written, {report.pruned} pruned) from {folder}.",
            file=sys.stderr,
            flush=True,
        )


def _resolve(settings: Settings) -> Embedder:
    """Resolve the embedder of ``settings``, with the attributes of its manifest."""
    if settings.embedder_attributes:
        return resolve_embedder(settings.backend, settings.embedder_attributes)
    return resolve_embedder(settings.backend)


def build_server(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    index_folder: str | None = None,
    recursive: bool | None = None,
    foreground: bool = False,
    pages: str | None = None,
    chunker: Chunker | None = None,
    exclude: Iterable[str | Path] = (),
    sql_folder: Path | None = None,
) -> MCPServer:
    """Build the MCP server and register its tools.

    A single :class:`Settings` is resolved once (honoring the
    ``DUCKDB_VECTORS_*`` environment variables and any ``db``/``backend`` passed
    from the CLI verb) and reused by every tool call. One embedder is resolved
    once too (or taken from ``embedder``) and shared by every call, so the
    model loads on the first search and stays loaded; each call still opens its
    own :class:`VectorStore` and closes it when done.

    The server carries a ``description`` and an ``instructions`` block so an MCP
    client gets whole-server framing (scope with ``report``, ground with
    ``search``, refresh with ``index``; documents never changed; JSON results)
    at the ``initialize`` handshake, not only the per-tool docstrings, plus the
    installed package ``version``.

    With ``index_folder``, the server indexes that folder into its database.
    By default the job runs in a background thread and this function returns
    at once, so the server answers the client while it indexes; ``report``
    shows the job and ``search`` flags results taken from a partial index.
    With ``foreground``, the folder is indexed before this function returns,
    and an indexing error is raised.

    The configured folder is ``index_folder``, else ``pages``, which gives the
    ``index`` tool without indexing at start-up. With a configured folder, the
    server registers an ``index`` tool that re-indexes it, and only it, in the
    background. Every job indexes with ``chunker`` and skips ``exclude``, as
    ``duckdb-vectors index`` does with the same manifest.

    ``sql_folder`` is accepted for CLI compatibility; SQL has no MCP tool.
    Discovery tools read the attribute and vocabulary tables produced by the
    last indexing job.
    """
    resolved = settings or Settings()
    if recursive is None:
        manifest = resolved.manifest
        recursive = manifest.recursive if manifest is not None else True
    shared = _SharedEmbedder(embedder or _resolve(resolved))
    job = _IndexingJob(resolved, shared, chunker=chunker, exclude=exclude)
    folder = index_folder if index_folder is not None else pages
    title = _title_of(resolved, folder)
    about = resolved.manifest.description if resolved.manifest is not None else None
    introduction = f"Knowledge base: {title}." + (f"\n{about}" if about else "")
    server: MCPServer = MCPServer(
        name="duckdb-vectors",
        title=title,
        description=_SERVER_DESCRIPTION,
        instructions=f"{introduction}\n\n{_SERVER_INSTRUCTIONS}",
        version=_resolve_version(),
    )

    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        """Answer a liveness probe without touching the knowledge base."""
        return JSONResponse({"status": "ok"})

    @server.tool()
    def search(
        query: str,
        top_k: int = resolved.top_k,
        filters: dict | None = None,
        format: Literal["json", "context"] = "json",
    ) -> Annotated[CallToolResult, list[dict] | str]:
        """Search the knowledge base for passages relevant to a query.

        Runs hybrid retrieval over a local document index — semantic (vector)
        search for meaning plus exact-token (keyword) search for literal
        strings — and fuses the two rankings with Reciprocal Rank Fusion.
        Reach for it to ground a request that goes beyond the agent's general
        knowledge, or one that contains acronyms, product codes, identifiers,
        or other keywords that must match literally.

        Args:
            query: The natural-language question or keyword phrase to match.
                Both its meaning (via the embedding) and its literal tokens
                (via keyword search) are used, so plain questions and exact
                identifiers both work.
            top_k: The maximum number of chunks to return, best first
                (default 20, the server's ``top_k`` setting). A selective
                filter may return fewer; this is a cap, not a quota.
            filters: Optional attribute constraints, AND-combined. Call
                ``schema`` and ``stat`` for valid attribute paths and values.
                Every returned chunk satisfies every constraint. The reserved
                ``document.path`` and ``document.title`` keys are always
                present, so ``{"document.path": {"prefix": "src/"}}`` scopes a
                search to one part of a repository.
            format: ``"json"`` (the default) returns one JSON object per hit.
                ``"context"`` returns one numbered text block, ready to paste
                into a prompt, with each passage's id, file, title, text and a
                citation instruction.

        Returns the top-ranked chunks, best first. In the default JSON form,
        it is an array of objects with these fields:

        - ``chunk_id`` (str): stable identifier of the chunk, derived from its
          locator and position at index time. Re-indexing the same position
          reuses the same id, so it is safe to use for de-duplication or to
          refer back to a passage.
        - ``fragment`` (str): readable alias of the chunk,
          ``document-slug#N``, where N is the 1-based rank of the chunk in
          its document. It is easy to quote in a chat or an issue comment,
          but a re-chunked document or a renamed document changes it: keep
          ``chunk_id`` for a durable key.
        - ``text`` (str): the chunk's text — the passage itself, to read or
          quote as grounding. This is the only field carrying the retrieved
          content.
        - ``locator`` (str): where the chunk came from, a scheme-prefixed
          string: ``file://`` plus the folder-relative file path, or
          ``memory://`` for content injected by software. Populated by
          indexing, so a served knowledge base always carries it; use it to
          cite or group hits by document.
        - ``source`` (str): deprecated name of ``locator``, with the path
          only; kept for one release.
        - ``title`` (str): a human-readable title the indexer derives from the
          document's structure — the Markdown section heading, or ``Page N``
          for a PDF page. Populated by indexing; empty only for a chunk written
          directly through the SDK without a title.
        - ``metadata`` (object): attributes the indexer attaches to the chunk —
          the document's frontmatter (for example ``audience``,
          ``kind``, ``date``, ``tags``) plus the ``section_path`` of the
          heading the chunk sits under for Markdown. An empty object when the
          document carried no such attributes. Use it to filter or prioritise
          hits by attribute.
        - ``score`` (number): the fused relevance score, higher is better. It
          is a Reciprocal Rank Fusion score (a small positive float, the sum of
          ``1 / (60 + rank)`` over the signals that surfaced the chunk), not a
          0-to-1 probability — compare scores only relative to each other
          within one result set, not against an absolute threshold.

        While the server indexes its folder in the background, the array keeps
        this shape, the result carries ``"indexing": "running"`` in its
        ``_meta``, and a last text block says that the results may be
        incomplete. Call ``report`` to follow the indexing job.
        """
        building = job.running
        store = VectorStore(settings=resolved, embedder=shared.for_query())
        try:
            # The store accepts an attribute that no chunk carries; an agent
            # needs the valid names instead. An empty index has none to give.
            if filters is not None and (paths := store.attribute_paths()):
                compile_filters(filters, paths)
            results = store.query(query, top_k=top_k, filter=filters)
        except (FilterError, EmbeddingMismatchError, ReadOnlyDatabaseError) as error:
            raise ToolError(str(error)) from error
        finally:
            store.close()
        hits = [
            {
                "chunk_id": result.chunk.chunk_id,
                "fragment": result.fragment,
                "text": result.chunk.text,
                "locator": result.chunk.locator,
                "source": locators.local_path(result.chunk.locator),
                "title": result.chunk.title,
                "metadata": result.chunk.metadata,
                "score": result.score,
            }
            for result in results
        ]
        if format == "context":
            block = format_context(results)
            content: list[ContentBlock] = [TextContent(type="text", text=block)]
            structured: dict = {"result": block}
        else:
            content = [
                TextContent(
                    type="text",
                    text=pydantic_core.to_json(hit, fallback=str, indent=2).decode(),
                )
                for hit in hits
            ]
            structured = {"result": hits, "returned": len(hits)}
        if building:
            content.append(TextContent(type="text", text=_BUILDING_NOTICE))
        answer = CallToolResult(content=content, structured_content=structured)
        if building:
            answer.meta = {"indexing": "running"}
        return answer

    def read_text(
        reference: str,
        from_line: int | None,
        max_lines: int | None,
        max_bytes: int | None,
        line_numbers: bool,
    ) -> dict[str, Any]:
        """The text of one document, for ``read_document`` and ``get``."""
        store = VectorStore(settings=resolved, embedder=shared.for_query())
        try:
            text = store.get_document(
                reference,
                from_line=from_line,
                max_lines=max_lines,
                max_bytes=max_bytes,
                line_numbers=line_numbers,
            )
        except (ValueError, ReadOnlyDatabaseError) as error:
            raise ToolError(str(error)) from error
        finally:
            store.close()
        return text.model_dump()

    @server.tool(annotations=READ_ONLY)
    def describe_database() -> dict[str, Any]:
        """Tell what this knowledge base covers, to decide whether to use it.

        Call it first. It returns the title and description, the numbers of
        documents and chunks, ``indexed_at``, the ten largest ``folders`` and
        ``topics`` with their documents, sample titles, the numbers of
        attributes and SKOS concepts, the embedding model, and the attributes
        embedded before and after the text. ``indexing`` is the state of the
        indexing job: while it is ``running``, all results may be incomplete.
        ``clustering`` is null, ``current`` or ``invalidated``.
        """
        # The live state first: a job writes its final record before it turns
        # idle, so an idle state never comes with a record still running.
        indexing = job.snapshot().model_dump()
        indexing["last_job"] = None
        try:
            with open_catalog(resolved) as con:
                figures = catalog.overview(con)
                if last := settled(read_index_job(_StateOf(con))):
                    indexing["last_job"] = last.model_dump()
        except NoIndexError:
            figures = catalog.overview(None)
        return {"title": title, "description": about, **figures, "indexing": indexing}

    @server.tool(annotations=READ_ONLY)
    def count_documents(filters: dict[str, Any] | None = None) -> dict[str, Any]:
        """Count the documents that match, and all the chunks they hold.

        A document matches as a whole: it has the values of all its sections,
        and a negative condition means that no section has the value.

        Args:
            filters: ``{attribute: {operator: value}}``, combined with AND, for
                example ``{"topics": {"all": ["sql", "etl"]}}`` or
                ``{"owner": {"exists": false}}``. The built-in fields are
                ``locator``, ``title`` (of a section), ``position`` and
                ``indexed_at``. Omit it to count everything.
        """
        with open_catalog(resolved) as con:
            catalog.require_index(con)
            return flagged(catalog.count_documents(con, filters), job.running)

    @server.tool(annotations=READ_ONLY)
    def list_documents(
        filters: dict[str, Any] | None = None,
        attributes: Annotated[list[str] | None, Field(max_length=20)] = None,
        order: catalog.DocumentOrder = "locator",
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """List every document that matches, page by page.

        Each one has its locator, title, number of chunks and ``indexed_at``.
        Documents match as in ``count_documents``.

        Args:
            filters: as in ``count_documents``.
            attributes: names of attributes to return with each document.
            order: ``locator``, ``title``, or ``indexed_at``, latest first.
            limit: documents per page.
            cursor: ``next_cursor`` of the previous page, with the same request.
        """
        with open_catalog(resolved) as con:
            catalog.require_index(con)
            answer = catalog.list_documents(
                con, filters, attributes or (), order, limit, cursor
            )
        return flagged(answer, job.running)

    @server.tool(annotations=READ_ONLY)
    def describe_attributes(
        names: Annotated[list[str] | None, Field(max_length=10)] = None,
        filters: dict[str, Any] | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """Learn which attributes exist and how to filter on them.

        Without ``names``: one line per attribute, the most frequent first.
        With names: whether it applies to a ``document`` or to a ``section``,
        documents with and without it, distinct and most frequent values,
        range, operators, and an example filter that works as given.

        Args:
            names: up to 10 attributes to describe in detail.
            filters: describe the matching documents only, as in
                ``count_documents``.
            cursor: ``next_cursor`` of the previous page, without ``names``.
        """
        with open_catalog(resolved) as con:
            catalog.require_index(con)
            answer = catalog.describe_attributes(con, names, filters, cursor)
        return flagged(answer, job.running)

    @server.tool(annotations=READ_ONLY)
    def list_values(
        attribute: str,
        filters: dict[str, Any] | None = None,
        prefix: str = "",
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """List every value of an attribute, with its documents and chunks.

        The most frequent value comes first. Use it to group documents: a
        document counts once for each of its values. A value longer than 200
        characters is cut and marked ``truncated``: filter it with ``prefix``.

        Args:
            attribute: a name from ``describe_attributes``.
            filters: count the matching documents only, as in
                ``count_documents``.
            prefix: keep the values that start with it, whatever the case.
            limit: values per page.
            cursor: ``next_cursor`` of the previous page, with the same request.
        """
        with open_catalog(resolved) as con:
            catalog.require_index(con)
            answer = catalog.list_values(con, attribute, filters, prefix, limit, cursor)
        return flagged(answer, job.running)

    @server.tool(annotations=READ_ONLY)
    def describe_documents(
        locators: Annotated[list[str], Field(min_length=1, max_length=20)],
    ) -> dict[str, Any]:
        """Look at chosen documents before reading them, without their text.

        Each one has its attributes, its size in chunks and characters, and its
        outline: title, position and number of chunks of each section. To read
        a section, call ``list_chunks`` with ``{"locator": {"eq": ...},
        "position": {"gte": ...}}``. Long answers are cut:
        ``attributes_truncated`` names the attributes cut to 200 characters,
        and ``outline_truncated`` is true when sections are missing. An outline
        has up to 100 sections, or 400 for all the documents together.

        Args:
            locators: 1 to 20 locators, as ``list_documents`` returns them.
        """
        with open_catalog(resolved) as con:
            catalog.require_index(con)
            answer = catalog.describe_documents(con, locators)
        return flagged(answer, job.running)

    @server.tool(annotations=READ_ONLY)
    def list_chunks(
        filters: dict[str, Any] | None = None,
        attributes: Annotated[list[str] | None, Field(max_length=20)] = None,
        order: catalog.ChunkOrder = "reading",
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """Read every passage that matches, page by page, with its text.

        Use it to read whole documents for analysis, with a filter on
        ``locator``, or every passage about a subject. Unlike in
        ``list_documents``, each chunk must match on its own. To quote the
        original file with line numbers, use ``read_document``.

        Args:
            filters: ``{attribute: {operator: value}}``, as in
                ``count_documents``.
            attributes: names of attributes to return with each chunk.
            order: ``reading`` (by document, then position), or ``indexed_at``,
                latest first.
            limit: chunks per page.
            cursor: ``next_cursor`` of the previous page, with the same request.
        """
        with open_catalog(resolved) as con:
            catalog.require_index(con)
            answer = catalog.list_chunks(
                con, filters, attributes or (), order, limit, cursor
            )
        return flagged(answer, job.running)

    @server.tool(annotations=READ_ONLY)
    def read_document(
        reference: str,
        from_line: int | None = None,
        max_lines: int | None = None,
        max_bytes: int | None = None,
        line_numbers: bool = True,
    ) -> dict[str, Any]:
        """Read the original text of a document, to quote it exactly.

        The text comes from the source file while it exists, else from the
        stored chunks (``reassembled`` is true). ``stale`` is true when the file
        is newer than the index. After a cut, ``truncated`` is true: continue
        with ``from_line`` set to ``next_from_line``.

        Args:
            reference: a locator (``file://faq/billing.md``), a slug
                (``faq-billing``), a fragment (``faq-billing#3``) or a chunk id.
                The last two start at that chunk.
            from_line: first line to return, from 1, whatever the reference.
            max_lines: maximum lines to return.
            max_bytes: maximum bytes of text, within the limit of the server.
            line_numbers: start each line with its number.
        """
        if not reference:
            raise ToolError("pass a reference: a locator, slug, fragment or chunk id")
        with open_catalog(resolved) as con:
            catalog.require_index(con)
        answer = read_text(reference, from_line, max_lines, max_bytes, line_numbers)
        return flagged(answer, job.running)

    @server.tool()
    def report() -> dict:
        """Describe the knowledge base itself, to judge what it contains.

        Returns meta-information about the index rather than its content. Use
        it to evaluate whether the knowledge base is worth searching and what
        topics it covers before or instead of a ``search`` call.

        Returns a JSON object with these fields:

        - ``db_path`` (str): filesystem path of the DuckDB database file backing
          the index. Identifies which local store is being served.
        - ``backend`` (str): the embedding backend that produced the vectors
          (for example a local model name or ``hashing``). Queries must embed
          with the same backend, so this tells the agent how the content was
          encoded.
        - ``dimensions`` (int): the embedding vector width, in floats. A
          property of the backend; mainly diagnostic.
        - ``chunks`` (int): the total number of chunks (indexed passages)
          currently stored. Zero means an empty index — nothing to search.
        - ``documents`` (int): the number of documents, one per distinct
          ``locator``.
        - ``topics`` (int): the number of distinct topics of the chunks. Call
          ``stat`` with ``topics`` to see them.
        - ``subjects`` (int): the number of distinct SKOS subjects of the
          chunks. Call ``vocabulary`` to see them with counts and hierarchy.
        - ``document_locators`` (array of str): the sorted, de-duplicated list
          of distinct ``locator`` values across all chunks (the documents or
          files indexed). Scan it to judge whether the corpus covers the topic
          at hand before spending a ``search`` call.
        - ``sources`` (array of str): deprecated name of ``document_locators``,
          with the path only; kept for one release.
        - ``indexing`` (object): the indexing job that ``--index`` or the
          ``index`` tool starts.
          ``state`` is ``running`` while the folder is being indexed (results
          of ``search`` may then be incomplete), ``failed`` when the job
          stopped on an error (see ``error``), and ``idle`` otherwise. It also
          gives ``folder``, ``files_done`` out of ``files_total``, ``chunks``,
          ``embedded`` and ``reused`` counts, and ``started_at`` and
          ``ended_at`` in ISO 8601. ``last_job`` is the persisted record of the
          last run, or null: it survives a restart and carries ``status``
          (``running``, ``succeeded``, ``failed``, ``cancelled`` or
          ``interrupted``), the same counters plus ``written`` and ``pruned``,
          and ``error``.
        """
        # The live state first: a job writes its final record before it turns
        # idle, so an idle state never comes with a record still running.
        indexing = job.snapshot().model_dump()
        store = VectorStore(settings=resolved, embedder=shared.for_store())
        try:
            last_job = settle_index_job(store)
            chunks = store.list_vectors()
            sources = sorted({chunk.locator for chunk in chunks if chunk.locator})
            row = store._con.execute(
                "SELECT (SELECT count(*) FROM kb_documents), "
                "(SELECT count(DISTINCT topic) FROM kb_topics), "
                "(SELECT count(DISTINCT subject) FROM kb_subjects)"
            ).fetchone()
            documents, topics, subjects = row if row else (0, 0, 0)
            indexing["last_job"] = last_job.model_dump() if last_job else None
            return {
                "db_path": store.settings.db_path,
                "backend": store.settings.backend,
                "dimensions": store.dimensions,
                "chunks": len(chunks),
                "documents": documents,
                "topics": topics,
                "subjects": subjects,
                "document_locators": sources,
                "sources": [locators.local_path(value) for value in sources],
                "indexing": indexing,
            }
        except ReadOnlyDatabaseError as error:
            raise ToolError(str(error)) from error
        finally:
            store.close()

    def _locked() -> duckdb.DuckDBPyConnection:
        try:
            return connect_locked(resolved.db_path, resolved.lock_timeout)
        except FileNotFoundError as error:
            raise ToolError(
                f"{error}: the knowledge base is not indexed yet"
            ) from error
        except (TimeoutError, duckdb.Error) as error:
            raise ToolError(f"cannot open {resolved.db_path}: {error}") from error

    def _known_paths(con: duckdb.DuckDBPyConnection) -> list[str]:
        try:
            return [
                row[0]
                for row in con.execute(
                    f"SELECT path FROM {ATTRIBUTES_TABLE} ORDER BY path"
                ).fetchall()
            ]
        except duckdb.Error:
            return []

    def _predicate(filters: dict | None, con: duckdb.DuckDBPyConnection) -> str:
        try:
            return compile_filters(filters, _known_paths(con))
        except FilterError as error:
            raise ToolError(str(error)) from error

    def _index_identity(con: duckdb.DuckDBPyConnection) -> str:
        row = con.execute(
            f"SELECT max(generated_at) FROM {ATTRIBUTES_TABLE}"
        ).fetchone()
        state = con.execute(
            "SELECT value FROM index_state WHERE key = ?", [STATS_KEY]
        ).fetchone()
        raw = f"{resolved.db_path}|{row[0] if row else ''}|{state[0] if state else ''}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _filter_identity(filters: dict | None) -> str:
        raw = json.dumps(filters or {}, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _cursor(payload: dict) -> str:
        raw = json.dumps(payload, sort_keys=True).encode()
        return base64.urlsafe_b64encode(raw).decode()

    def _read_cursor(
        cursor: str,
        filters: dict | None,
        index: str,
        order: str,
        group: str | None = None,
    ) -> list:
        try:
            payload = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        except (ValueError, TypeError) as error:
            raise ToolError("invalid cursor") from error
        if not isinstance(payload, dict):
            raise ToolError("invalid cursor")
        changed = (
            f"stale cursor: restart paging from the first page with order "
            f"{order!r}; the filter, index or order changed"
        )
        if group is not None:
            changed = (
                f"stale cursor: restart paging from the first page with order "
                f"{order!r}; the filter, group_by, index or order changed"
            )
        if (
            payload.get("v") != 2
            or payload.get("order") != order
            or payload.get("filters") != _filter_identity(filters)
            or payload.get("index") != index
            or (group is not None and payload.get("group") != group)
        ):
            raise ToolError(changed)
        expected = _GROUP_ORDER if order == "groups" else _FIND_ORDERS[order]
        last = payload.get("last")
        if not isinstance(last, list) or len(last) != len(expected):
            raise ToolError("invalid cursor")
        return last

    def _hit(row: tuple, slugs: dict[str, str], numbers: dict[str, int]) -> dict:
        chunk_id, text, locator, position, title, metadata = row[:6]
        return {
            "chunk_id": chunk_id,
            "fragment": fragment_of(slugs[locator], numbers[chunk_id]),
            "text": text,
            "locator": locator,
            "source": locators.local_path(locator),
            "position": position,
            "title": title,
            "metadata": json.loads(metadata) if metadata else {},
        }

    @server.tool()
    def schema(prefix: str = "", limit: Annotated[int, Field(ge=1)] = 100) -> dict:
        """List the attributes the agent can filter on in this knowledge base.

        Call it before writing ``filters`` for ``search``, ``find`` or
        ``count``. It returns a bounded list; use ``prefix`` to narrow it.

        Returns ``attributes`` with one object per attribute: ``path``
        (dotted, ``$.``-prefixed), ``kind`` (scalar or array), ``type``,
        ``coverage`` (chunks carrying it), ``filterable``, ``origin`` (core or
        projected) and the applicable ``operators``. Call ``stat`` for value
        distributions and a valid example filter. No SQL views or statements
        are exposed. Statistics come from the last indexing job.
        """
        con = _locked()
        try:
            rows = con.execute(
                f"SELECT path, kind, type, coverage, filterable, origin, operators "
                f"FROM {ATTRIBUTES_TABLE} WHERE starts_with(path, ?) "
                "ORDER BY coverage DESC, path LIMIT ?",
                [prefix, min(limit, _MAX_SCHEMA) + 1],
            ).fetchall()
        except duckdb.Error as error:
            raise ToolError(
                "attribute statistics are unavailable; re-index the knowledge base"
            ) from error
        finally:
            con.close()
        attributes = [
            {
                "path": path,
                "kind": kind,
                "type": type_name,
                "coverage": coverage,
                "filterable": filterable,
                "origin": origin,
                "operators": json.loads(operators),
            }
            for path, kind, type_name, coverage, filterable, origin, operators in rows[
                :_MAX_SCHEMA
            ]
        ]
        return {
            "attributes": attributes,
            "returned": len(attributes),
            "truncated": len(rows) > _MAX_SCHEMA,
        }

    @server.tool()
    def stat(attributes: list[str]) -> dict:
        """Describe selected attributes with KB-wide statistics.

        Args:
            attributes: one to ten attribute paths, with or without the
                leading ``$.``. Use the paths returned by ``schema``.

        Returns a mapping from each requested name to ``kind``, ``type``,
        ``coverage``, ``distinct``, ``top_values`` with counts, a distribution
        ``shape``, ``sample`` values and one valid ``example`` filter. The
        figures are KB-wide: they have no filter argument. Use ``count`` to
        ask conditional questions.
        """
        if not attributes or len(attributes) > _MAX_STAT:
            raise ToolError(f"stat takes between 1 and {_MAX_STAT} attributes")
        con = _locked()
        try:
            paths = _known_paths(con)
            answer: dict = {}
            for name in attributes:
                path = name if name.startswith("$.") else "$." + name
                if path not in paths and path + "[*]" not in paths:
                    raise ToolError(
                        f"unknown attribute {name!r}; valid attributes: "
                        + ", ".join(sorted(paths))
                    )
                stored = path if path in paths else path + "[*]"
                row = con.execute(
                    f"SELECT kind, type, coverage, distinct_count, top_values, "
                    f"shape, sample, example FROM {ATTRIBUTES_TABLE} "
                    "WHERE path = ?",
                    [stored],
                ).fetchone()
                if row is None:
                    raise ToolError(
                        f"statistics unavailable for attribute {name!r}; re-index"
                    )
                answer[name] = {
                    "kind": row[0],
                    "type": row[1],
                    "coverage": row[2],
                    "distinct": row[3],
                    "top_values": json.loads(row[4]),
                    "shape": json.loads(row[5]),
                    "sample": json.loads(row[6]),
                    "example": json.loads(row[7]),
                }
        finally:
            con.close()
        return answer

    @server.tool()
    def find(
        filters: dict,
        limit: Annotated[int, Field(ge=1, le=_MAX_FIND)] = 20,
        cursor: str | None = None,
        order: Literal["stamp", "locator", "title", "chunk_id"] = "stamp",
    ) -> dict:
        """Enumerate every chunk matching filters, paged and in stable order.

        Unlike ``search`` this tool does not rank by relevance: it returns full
        chunks in one of four stable orders. ``stamp`` (the default) is most
        recent change first with ``chunk_id`` as a tiebreaker; ``locator`` reads
        a document in section order, ``title`` groups chunks under their
        heading, and ``chunk_id`` sorts by stable identity. The other orders
        sort forward with ``chunk_id`` as the final tiebreaker where needed.
        Use it when you need all matching records rather than the best few.

        Args:
            filters: required, non-empty attribute constraints, AND-combined.
            limit: chunks per page (default 20, maximum 100).
            cursor: opaque token from a previous page, to continue where it
                stopped. It must carry the same ``order`` as the request.
            order: ``stamp`` (default), ``locator``, ``title`` or ``chunk_id``.

        Returns ``chunks`` with full content, each carrying its ``fragment``
        alias next to ``chunk_id``, then ``returned``, ``has_more`` and a
        ``next_cursor`` when more chunks remain. A cursor from a different
        order, filter or index is rejected as stale, and a version-1 cursor
        must be replaced by a fresh first page.
        """
        if order not in _FIND_ORDERS:
            raise ToolError(
                f"invalid order {order!r}; use one of {', '.join(_FIND_ORDERS)}"
            )
        order_by, keyset = _order_sql(order)
        con = _locked()
        try:
            predicate = _predicate(filters, con)
            identity = _index_identity(con)
            params: list = []
            if predicate:
                params.append(predicate)
            where = f" WHERE {params.pop(0)}" if params else ""
            if cursor is not None:
                last = _read_cursor(cursor, filters, identity, order)
                # The keyset is an OR of terms: unparenthesized, it escapes the filter.
                where += (" AND " if where else " WHERE ") + f"({keyset})"
                for index in range(len(last)):
                    params.extend([*last[:index], last[index]])
            rows = con.execute(
                "SELECT chunk_id, text, locator, position, title, metadata, "
                "stamped_at FROM chunks" + where + f" ORDER BY {order_by} LIMIT ?",
                [*params, limit + 1],
            ).fetchall()
            kept = rows[:limit]
            slugs = locator_slugs(con)
            numbers = chunk_ordinals(con, {row[2] for row in kept})
        finally:
            con.close()
        chunks = [_hit(row, slugs, numbers) for row in kept]
        has_more = len(rows) > limit
        next_cursor = None
        if has_more and kept:
            last_row = kept[-1]
            next_cursor = _cursor(
                {
                    "v": 2,
                    "order": order,
                    "last": _find_last(last_row, order),
                    "filters": _filter_identity(filters),
                    "index": identity,
                }
            )
        return {
            "chunks": chunks,
            "returned": len(chunks),
            "has_more": has_more,
            "next_cursor": next_cursor,
        }

    @server.tool()
    def get(
        locator: str = "",
        from_line: int | None = None,
        max_lines: int | None = None,
        max_bytes: int | None = None,
        line_numbers: bool = True,
        document: str = "",
    ) -> Annotated[CallToolResult, dict]:
        """Read a whole document by reference, with line numbers and a cap.

        Use it when `search` or `find` surfaced a passage and you need the
        document around it, or when you must quote a document faithfully
        instead of reconstructing it from chunks. A reference is a locator
        (`file://faq/billing.md`), a slug (`faq-billing`), a fragment
        (`faq-billing#3`) or a chunk id (`faq/billing.md:2`); a fragment or a
        chunk id starts the text at that chunk, and `from_line` overrides it.
        The text comes from the file behind a `file://` locator while it
        exists, and from the stored chunks otherwise.

        Args:
            locator: The reference: locator, slug, fragment or chunk id.
            from_line: First line to return, 1-based. Defaults to the start of
                the referenced chunk, or line 1.
            max_lines: Maximum lines to return.
            max_bytes: Maximum bytes of text. Defaults to the server's
                `get_max_bytes`, clamped to `get_hard_max_bytes`.
            line_numbers: Prefix each line with its number (default true).
            document: Deprecated name of `locator`, kept for one release.

        Returns `locator`, `slug`, `fragment` (of the first chunk at or before
        the start), `text`, `lines_returned`, `total_lines`, `truncated`,
        `truncation_reason` (`max_bytes`, `max_lines` or empty),
        `next_from_line` (continue paging from it after a truncation),
        `reassembled` (true when the file was gone and the chunks were
        joined) and `stale` (true when the file is newer than the index,
        null when that cannot be decided).
        """
        reference = locator or document
        if not reference:
            raise ToolError("pass a locator: a locator, slug, fragment or chunk id")
        payload = read_text(reference, from_line, max_lines, max_bytes, line_numbers)
        payload["source"] = locators.local_path(payload["locator"])  # deprecated
        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=pydantic_core.to_json(
                        payload, fallback=str, indent=2
                    ).decode(),
                )
            ],
            structured_content=payload,
        )

    @server.tool()
    def count(
        filters: dict | None = None,
        group_by: str | None = None,
        limit: Annotated[int | None, Field(ge=1, le=_MAX_FIND)] = None,
        cursor: str | None = None,
    ) -> dict:
        """Count chunks matching filters, optionally grouped by one attribute.

        Takes the same ``filters`` as ``find`` and ``search``. With
        ``group_by`` and no ``limit`` or ``cursor``, returns at most 20 groups
        by count, an ``other`` bucket and a ``truncated`` signal. Pass
        ``limit`` (or a ``cursor`` from a previous page) to page every group:
        paged responses carry ``returned``, ``has_more`` and ``next_cursor``
        and omit ``other`` and ``truncated``. A cursor bound to a different
        filter, grouping attribute or index is rejected as stale. Array
        attributes contribute to each of their values, so grouped counts can
        exceed the total.
        """
        con = _locked()
        try:
            predicate = _predicate(filters, con)
            where = f" WHERE {predicate}" if predicate else ""
            if group_by is None:
                row = con.execute("SELECT count(*) FROM chunks" + where).fetchone()
                if row is None:
                    raise ToolError("could not count the knowledge base")
                return {"count": row[0], "unit": "chunks"}
            path = group_by if group_by.startswith("$.") else "$." + group_by
            paths = _known_paths(con)
            if path not in paths and path + "[*]" not in paths:
                raise ToolError(
                    f"unknown group_by attribute {group_by!r}; "
                    + ", ".join(sorted(paths))
                )
            stored = path if path in paths else path + "[*]"
            meta = con.execute(
                f"SELECT type FROM {ATTRIBUTES_TABLE} WHERE path = ?", [stored]
            ).fetchone()
            total_row = con.execute("SELECT count(*) FROM chunks" + where).fetchone()
            if total_row is None:
                raise ToolError("could not count the knowledge base")
            page_size = limit or _MAX_GROUPS
            if cursor is None and limit is None:
                rows = con.execute(
                    "WITH matching AS (SELECT chunk_id FROM chunks" + where + ") "
                    "SELECT a.value, count(DISTINCT a.chunk_id) AS n "
                    "FROM chunk_attributes AS a JOIN matching AS m "
                    "ON a.chunk_id = m.chunk_id WHERE a.path = ? "
                    "GROUP BY a.value ORDER BY n DESC, a.value LIMIT ?",
                    [stored, page_size + 1],
                ).fetchall()
                groups = [
                    {
                        "value": _typed_group(value, meta[0] if meta else "string"),
                        "count": count,
                    }
                    for value, count in rows[:page_size]
                ]
                other = sum(count for _, count in rows[page_size:])
                return {
                    "count": total_row[0],
                    "unit": "chunks",
                    "groups": groups,
                    "other": other,
                    "truncated": len(rows) > page_size,
                }
            identity = _index_identity(con)
            last = None
            if cursor is not None:
                last = _read_cursor(cursor, filters, identity, "groups", stored)
            query = (
                "WITH matching AS (SELECT chunk_id FROM chunks" + where + "), "
                "grouped AS ("
                "SELECT a.value AS value, a.type AS type, "
                "count(DISTINCT a.chunk_id) AS n "
                "FROM chunk_attributes AS a JOIN matching AS m "
                "ON a.chunk_id = m.chunk_id WHERE a.path = ? "
                "GROUP BY a.value, a.type"
                ") SELECT value, type, n FROM grouped"
            )
            params: list = [stored]
            if last is not None:
                query += (
                    " WHERE (n < ? OR (n = ? AND "
                    "(value > ? OR (value = ? AND type > ?))))"
                )
                params.extend([last[0], last[0], last[1], last[1], last[2]])
            rows = con.execute(
                query + " ORDER BY n DESC, value ASC, type ASC LIMIT ?",
                [*params, page_size + 1],
            ).fetchall()
        finally:
            con.close()
        kept = rows[:page_size]
        groups = [
            {"value": _typed_group(value, type_name), "count": count}
            for value, type_name, count in kept
        ]
        has_more = len(rows) > page_size
        next_cursor = None
        if has_more and kept:
            value, type_name, count = kept[-1]
            next_cursor = _cursor(
                {
                    "v": 2,
                    "order": "groups",
                    "group": stored,
                    "last": [count, value, type_name],
                    "filters": _filter_identity(filters),
                    "index": identity,
                }
            )
        return {
            "count": total_row[0],
            "unit": "chunks",
            "groups": groups,
            "returned": len(groups),
            "has_more": has_more,
            "next_cursor": next_cursor,
        }

    @server.tool()
    def documents(
        prefix: str = "",
        limit: Annotated[int, Field(ge=1, le=_MAX_FIND)] = _MAX_FIND,
    ) -> dict:
        """List the documents of the index with their chunk counts.

        Use it to see what was indexed, and where, before narrowing a search:
        one entry per document, sorted by locator.

        Args:
            prefix: Keep only the locators that start with this text, such as
                ``file://src/`` or ``memory://skills``. Empty keeps every one.
            limit: The maximum number of documents to return, 100 at most.

        Returns an object with ``documents`` (each entry has ``locator`` and
        ``chunks``), ``returned`` and ``has_more``.
        """
        con = _locked()
        try:
            where = " WHERE locator <> ''"
            params: list = []
            if prefix:
                where += " AND locator LIKE ?"
                params.append(f"{prefix}%")
            rows = con.execute(
                "SELECT locator, count(*) FROM chunks"
                + where
                + " GROUP BY locator ORDER BY locator LIMIT ?",
                [*params, limit + 1],
            ).fetchall()
        finally:
            con.close()
        kept = rows[:limit]
        return {
            "documents": [
                {"locator": locator, "chunks": count} for locator, count in kept
            ],
            "returned": len(kept),
            "has_more": len(rows) > limit,
        }

    @server.tool()
    def vocabulary(
        root: str | None = None,
        depth: Annotated[int, Field(ge=1, le=3)] = 1,
        prefix: str = "",
        limit: Annotated[int, Field(ge=1)] = 100,
    ) -> dict:
        """Return the SKOS vocabulary used by the corpus, as JSON.

        Concepts carry preferred labels, hierarchy, chunk counts and validation
        findings. Use ``root``, ``depth``, ``prefix`` and ``limit`` to bound
        the answer. When no scheme is configured, the tool reports
        ``available: false`` without affecting the other tools.
        """
        con = _locked()
        try:
            total_row = con.execute(
                f"SELECT count(*) FROM {VOCABULARY_TABLE}"
            ).fetchone()
            if total_row is None or total_row[0] == 0:
                return {
                    "available": False,
                    "concepts": [],
                    "roots": [],
                    "validation": [],
                    "source": None,
                    "returned": 0,
                    "truncated": False,
                }
            rows = con.execute(
                f"SELECT iri, label, level, broader, narrower, chunks, validation, "
                f"source, source_hash, generated_at FROM {VOCABULARY_TABLE} "
                "WHERE level <= ? AND starts_with(lower(label), lower(?)) "
                "ORDER BY level, label LIMIT ?",
                [depth, prefix, limit + 1],
            ).fetchall()
        finally:
            con.close()
        concepts = [
            {
                "iri": iri,
                "pref_label": label,
                "level": level,
                "broader": json.loads(broader),
                "narrower": json.loads(narrower),
                "chunks": chunks,
            }
            for iri, label, level, broader, narrower, chunks, *_ in rows[:limit]
        ]
        if root is not None:
            concepts = [item for item in concepts if _in_subtree(item, root, concepts)]
        validation = json.loads(rows[0][6]) if rows else []
        source = (
            {
                "path": rows[0][7],
                "hash": rows[0][8],
                "generated_at": rows[0][9],
            }
            if rows
            else None
        )
        return {
            "available": True,
            "concepts": concepts,
            "roots": [item["iri"] for item in concepts if not item["broader"]],
            "validation": validation,
            "source": source,
            "returned": len(concepts),
            "truncated": len(rows) > limit,
        }

    @server.tool()
    def cluster(
        threshold: Annotated[float, Field(ge=0.0, le=2.0)] = 0.25,
        min_size: Annotated[int, Field(ge=1)] = 3,
        force: bool = False,
        dry_run: bool = False,
    ) -> dict:
        """Group the documents of the knowledge base by embedding similarity.

        It writes ``$.cluster`` and ``$.cluster_label`` on every chunk and
        replaces the groups of the previous run: only the parameters of this
        run are kept, and a group id may change. An ``index`` invalidates every
        derived group, so run ``index`` first when documents changed, then
        ``cluster``, then read the result with ``clusters``. A document whose
        cluster was set by hand, in front matter for instance, is skipped and
        listed unless ``force`` is true.

        Args:
            threshold: Maximum cosine distance between two documents of one
                group (default 0.25, from 0 to 2).
            min_size: Groups smaller than this become noise (default 3,
                minimum 1).
            force: Recompute documents whose cluster was set by hand.
            dry_run: Group and report without writing, not even the run state.

        Returns the ``ClusterReport``: the parameters, the counts, the skipped
        documents and one entry per group with its id, label, medoid, document
        count and chunk count.
        """
        if job.running:
            raise ToolError(
                "an index job is running: wait for report().indexing.state to "
                "be idle, then cluster"
            )
        scheme = load_scheme(resolved.skos_scheme) if resolved.skos_scheme else None
        store = VectorStore(settings=resolved, embedder=shared.for_query())
        try:
            report = cluster_documents(
                store,
                threshold=threshold,
                min_size=min_size,
                force=force,
                dry_run=dry_run,
                scheme=scheme,
            )
        except (ClusteringError, ReadOnlyDatabaseError) as error:
            raise ToolError(str(error)) from error
        finally:
            store.close()
        return report.model_dump()

    @server.tool()
    def clusters(
        cluster: str | None = None,
        prefix: str = "",
        limit: Annotated[int, Field(ge=1, le=1000)] = 100,
    ) -> dict:
        """List the document groups of the knowledge base, and their state.

        Call it after ``cluster`` to read the groups back, and after ``index``
        to see whether the groups you hold are still current: an index sets
        ``state`` to ``invalidated`` and removes the derived groups, so run
        ``cluster`` again before trusting a group id. ``parameters`` is the
        latest run only, and ids may change from one run to the next. A group
        set by hand in front matter survives an index and is marked
        ``pinned``.

        Args:
            cluster: One group id, for its sorted member documents. An unknown
                id is an error; ``noise`` is read with ``find`` instead.
            prefix: Keep the group ids that start with this prefix.
            limit: Groups per page (default 100, from 1 to 1000).

        Returns ``available`` (at least one group exists), ``state``
        (``current``, ``invalidated`` or ``unknown``), ``invalidated_at``,
        ``parameters`` (or null), and ``clusters`` with each group's id,
        label, medoid, document count, chunk count and ``pinned`` flag, then
        ``returned`` and ``truncated``. For chunk text, use ``find`` with
        ``{"cluster": "<id>"}``.
        """
        con = _locked()
        try:
            row = con.execute(
                "SELECT value FROM index_state WHERE key = ?", [STATE_KEY]
            ).fetchone()
            record = parse_state(row[0] if row else None)
            assigned = set(record.assignments.values())
            if cluster == NOISE:
                raise ToolError(
                    "noise is not a group: read it with "
                    "find(filters={'cluster': 'noise'})"
                )
            rows = group_rows(
                con,
                prefix="" if cluster is not None else prefix,
                limit=limit if cluster is None else None,
                cluster=cluster,
            )
            kept = rows if cluster is not None else rows[:limit]
            entries = [
                {
                    **group,
                    "medoid": (
                        locators.local_path(record.medoids[group["id"]])
                        if group["id"] in record.medoids
                        else None
                    ),
                    "pinned": group["id"] not in assigned,
                }
                for group in kept
            ]
            if cluster is not None:
                if not entries:
                    raise ToolError(f"unknown cluster id {cluster!r}")
                entries[0]["members"] = [
                    locators.local_path(value)
                    for (value,) in con.execute(
                        "SELECT DISTINCT c.locator FROM kb_chunks AS c "
                        "JOIN kb_annotations AS a USING (chunk_id) "
                        "WHERE a.path = '$.cluster' AND a.value = ? "
                        "ORDER BY c.locator",
                        [cluster],
                    ).fetchall()
                ]
            available = has_groups(con)
        finally:
            con.close()
        return {
            "available": available,
            "state": record.state,
            "invalidated_at": record.invalidated_at,
            "parameters": (
                record.parameters.model_dump() if record.parameters else None
            ),
            "clusters": entries,
            "returned": len(entries),
            "truncated": cluster is None and len(rows) > limit,
        }

    if folder is not None:
        configured = folder

        @server.tool()
        def index(cancel: bool = False, workers: int = 16) -> dict:
            """Refresh the index from the folder of documents the server serves.

            Call it when the user says documents were added to the folder or
            changed, so that ``search`` finds the new content. It re-indexes
            only the folder the server was started with. Indexing is
            incremental, so only new or changed files are embedded, and files
            that disappeared leave the index. It never changes the documents
            themselves. A successful index invalidates every derived cluster,
            keeping the values set by hand: read ``clusters`` to see the
            state, then call ``cluster`` to regroup.

            It returns at once, while the job runs in the background. The
            result is the ``indexing`` object of ``report``: the job it
            started, or the job that was already running, since one job runs
            at a time. Call ``report`` until ``indexing.state`` is ``idle``
            (done) or ``failed`` (see ``error``); while it is ``running``,
            searches return what is indexed so far.

            Args:
                cancel: Ask the running job to stop at its next batch
                    boundary. The batches already written stay in the index,
                    and a later ``index`` resumes cheaply through etag reuse.
                    The final status of the run is in
                    ``report().indexing.last_job.status``.
                workers: Files read ahead of chunking, for a network share
                    (default 16, minimum 1).
            """
            if cancel:
                job.cancel()
                return job.snapshot().model_dump()
            if workers < 1:
                raise ValueError("workers must be at least 1")
            return job.start(configured, recursive, workers).model_dump()

    if index_folder is not None:
        if foreground:
            job.run(index_folder, recursive)
        else:
            job.start(index_folder, recursive)
    return server


def run_stdio(
    settings: Settings | None = None,
    index_folder: str | None = None,
    recursive: bool | None = None,
    manifest: Manifest | str | os.PathLike[str] | None = None,
    foreground: bool = False,
    pages: str | None = None,
    chunker: Chunker | None = None,
    exclude: Iterable[str | Path] = (),
    sql_folder: Path | None = None,
) -> None:
    """Build the server and serve it over stdio until the client disconnects.

    A ``manifest`` supplies the settings that the environment does not, as it
    does for :class:`Settings`; the server never looks for one by itself.

    When ``index_folder`` is given, the target folder is indexed into the
    database, so a client can launch a self-contained server with no separate
    indexing step. Indexing runs in a background thread: the server answers
    the client at once and serves what is already indexed. With
    ``foreground``, the folder is indexed before the server starts. Indexing
    is incremental (etag reuse): an unchanged folder is re-chunked but nothing
    is re-embedded or rewritten, and the database file is locked only for the
    brief lookups and writes, so other sessions sharing it keep querying. The
    index report is written to stderr; stdout is reserved for the MCP protocol.

    The ``index`` tool re-indexes ``index_folder``, else ``pages``, with
    ``chunker`` and without ``exclude``; it is absent with neither folder.
    ``sql_folder`` is accepted for CLI compatibility; the MCP surface has no
    SQL tool.
    """
    resolved = settings or Settings(manifest=manifest)
    build_server(
        resolved,
        embedder=_resolve(resolved),
        index_folder=index_folder,
        recursive=recursive,
        foreground=foreground,
        pages=pages,
        chunker=chunker,
        exclude=exclude,
        sql_folder=sql_folder,
    ).run(transport="stdio")


def _allowlist(name: str) -> list[str]:
    """Read a comma-separated allowlist from the environment, ignoring blanks."""
    raw = os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def transport_security() -> TransportSecuritySettings:
    """The Origin/Host allowlist that protects the HTTP transport.

    Defaults to the loopback names on any port, the same default the SDK
    applies to a loopback bind, so a browser page cannot reach the server by
    rebinding DNS. ``DUCKDB_VECTORS_ALLOWED_HOSTS`` and
    ``DUCKDB_VECTORS_ALLOWED_ORIGINS`` override each list with comma-separated
    values; a value ending in ``:*`` matches any port.
    """
    hosts = _allowlist("DUCKDB_VECTORS_ALLOWED_HOSTS") or [
        "127.0.0.1:*",
        "localhost:*",
        "[::1]:*",
    ]
    origins = _allowlist("DUCKDB_VECTORS_ALLOWED_ORIGINS") or [
        f"http://{host}" for host in hosts
    ]
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)


def run_http(
    settings: Settings | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    index_folder: str | None = None,
    recursive: bool | None = None,
    manifest: Manifest | str | os.PathLike[str] | None = None,
    foreground: bool = False,
    pages: str | None = None,
    chunker: Chunker | None = None,
    exclude: Iterable[str | Path] = (),
    sql_folder: Path | None = None,
) -> None:
    """Build the server and serve it over Streamable HTTP until stopped.

    It serves the same tools as :func:`run_stdio`, at ``/mcp`` on ``host`` and
    ``port``, with ``/health`` answering a liveness probe. ``host`` is a
    loopback address (the CLI refuses anything else), and Origin/Host checks
    from :func:`transport_security` stop a browser page from reaching the
    index. Every calling client shares one server, one warm index and one
    loaded model. The indexing options behave as in :func:`run_stdio`.
    """
    resolved = settings or Settings(manifest=manifest)
    build_server(
        resolved,
        embedder=_resolve(resolved),
        index_folder=index_folder,
        recursive=recursive,
        foreground=foreground,
        pages=pages,
        chunker=chunker,
        exclude=exclude,
        sql_folder=sql_folder,
    ).run(
        transport="streamable-http",
        host=host,
        port=port,
        transport_security=transport_security(),
    )
