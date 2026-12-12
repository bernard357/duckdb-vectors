"""MCP-over-stdio server exposing duckdb-vectors retrieval as tools.

Any MCP client (Docker Agent, Claude Desktop, Claude Code, Cursor) can spawn
``duckdb-vectors mcp`` as a subprocess and call the ``search`` tool. The server
is built on the official ``mcp`` SDK.

Note on the import path: in the ``mcp`` 2.x SDK the server class formerly named
``FastMCP`` is ``MCPServer`` (``from mcp.server.mcpserver import MCPServer``);
its ``.run(transport="stdio")`` serves over stdio, matching the subprocess
model MCP clients use.

Every tool opens a :class:`VectorStore` on the resolved :class:`Settings` for
each call, sharing one embedder for the server's lifetime so the model loads
once. The store opens writable (its single mode) and ensures its schema,
so a call can create the database file and its tables when they are missing.
``search`` and ``report`` never add, change, or delete indexed chunks. The
``schema`` and ``sql`` tools open the file read-only instead, locked down so
that no statement reaches the file system or the network, for one call only.
When a folder is configured, the ``index`` tool re-indexes that folder, and
only that folder, in a background job. No tool ever changes the documents.
"""

import datetime
import os
import sys
import threading
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _dist_version
from pathlib import Path
from typing import Annotated, Literal

import duckdb
import pydantic_core
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, ContentBlock, TextContent
from pydantic import BaseModel, Field

from duckdb_vectors.chunkers.base import Chunker
from duckdb_vectors.config import Settings
from duckdb_vectors.context import format_context
from duckdb_vectors.embedders.base import Embedder
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.indexer import IndexProgress, index_folder, settle_index_job
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.statements import available, connect_locked, is_name
from duckdb_vectors.store import VectorStore
from duckdb_vectors.views import VIEWS

_SERVER_DESCRIPTION = (
    "A local, embedded knowledge base over a DuckDB index, searched with hybrid "
    "semantic (vector) and exact-token (keyword) retrieval, and queried "
    "read-only in SQL through its kb_* views."
)

_SERVER_INSTRUCTIONS = (
    "This server fronts a local document knowledge base. Reach for it when a "
    "request needs grounding beyond your general knowledge, or contains "
    "acronyms, product codes, identifiers, or other keywords to match literally. "
    "Call `report` first to see whether the index covers the topic and what its "
    "sources are. To learn the vocabulary of the corpus before searching, call "
    "`schema` for the `kb_*` views and the named SQL statements, then `sql` to "
    "run one by name, such as `topics` or `documents`, or a `SELECT` over the "
    "views; it returns at most `max_rows` rows. Then call `search` to retrieve "
    "the ranked chunks, with the words the corpus uses. When `report` "
    "shows the indexing job running, the index is still being built: searches "
    "return what is indexed so far, so results may be incomplete; call `report` "
    "again later to see the progress. When the server has an `index` tool and "
    "the user says documents were added or changed, call `index` to refresh the "
    "index in the background, then `report` until the job is `idle`. The tools "
    "return JSON and never change your documents: `search`, `report`, `schema` "
    "and `sql` only read the index, and opening it for `search` or `report` can "
    "create an empty database file if none exists. `sql` reaches neither files "
    "nor the network. `search` embeds your query with the configured backend, "
    "which runs locally by default."
)


# The rows the ``sql`` tool returns when the agent does not say: enough to
# read a vocabulary, not enough to flood a context.
_MAX_ROWS = 100

_BUILDING_NOTICE = (
    "The index is being built: these results cover only the documents indexed "
    "so far and may be incomplete. Call `report` to see the progress."
)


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

    def start(self, folder: str, recursive: bool) -> IndexingState:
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
            args=(folder, recursive, False),
            name="duckdb-vectors-indexing",
            daemon=True,
        ).start()
        return started

    def run(self, folder: str, recursive: bool) -> None:
        """Index ``folder`` now; an error is recorded, then raised."""
        with self._lock:
            self._begin(folder)
        self._run(folder, recursive, True)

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

    def _run(self, folder: str, recursive: bool, raise_errors: bool) -> None:
        try:
            # Resolve the dimension before loading the model, so that `report`,
            # which needs only the dimension, does not wait for the load.
            self._shared.for_store()
            store = VectorStore(
                settings=self._settings, embedder=self._shared.for_query()
            )
            try:
                report = index_folder(
                    store,
                    folder,
                    chunker=self._chunker,
                    recursive=recursive,
                    exclude=self._exclude,
                    progress=self._progress,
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
    recursive: bool = False,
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

    The ``sql`` tool runs the statements of ``sql_folder``, the ``.sql``
    folder of the pages, and the reference statements; ``schema`` lists them.
    """
    resolved = settings or Settings()
    shared = _SharedEmbedder(embedder or _resolve(resolved))
    job = _IndexingJob(resolved, shared, chunker=chunker, exclude=exclude)
    folder = index_folder if index_folder is not None else pages
    server: MCPServer = MCPServer(
        name="duckdb-vectors",
        description=_SERVER_DESCRIPTION,
        instructions=_SERVER_INSTRUCTIONS,
        version=_resolve_version(),
    )

    @server.tool()
    def search(
        query: str,
        top_k: int = resolved.top_k,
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
                (default 20, the server's ``top_k`` setting).
            format: ``"json"`` (the default) returns one JSON object per hit.
                ``"context"`` returns one numbered text block, ready to paste
                into a prompt, with each passage's id, file, title, text and a
                citation instruction.

        Returns the top-ranked chunks, best first. In the default JSON form,
        it is an array of objects with these fields:

        - ``chunk_id`` (str): stable identifier of the chunk, derived from its
          source and position at index time. Re-indexing the same position
          reuses the same id, so it is safe to use for de-duplication or to
          refer back to a passage.
        - ``text`` (str): the chunk's text — the passage itself, to read or
          quote as grounding. This is the only field carrying the retrieved
          content.
        - ``source`` (str): where the chunk came from — the folder-relative
          file path the indexer assigns to every chunk it ingests. Populated by
          indexing, so a served knowledge base always carries it; use it to
          cite or group hits by document. (Empty only for a chunk written
          directly through the SDK without a source.)
        - ``title`` (str): a human-readable title the indexer derives from the
          document's structure — the Markdown section heading, or ``Page N``
          for a PDF page. Populated by indexing; empty only for a chunk written
          directly through the SDK without a title.
        - ``metadata`` (object): attributes the indexer attaches to the chunk —
          the source document's frontmatter (for example ``audience``,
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
            results = store.query(query, top_k=top_k)
        finally:
            store.close()
        hits = [
            {
                "chunk_id": result.chunk.chunk_id,
                "text": result.chunk.text,
                "source": result.chunk.source,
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
            structured = {"result": hits}
        if building:
            content.append(TextContent(type="text", text=_BUILDING_NOTICE))
        answer = CallToolResult(content=content, structured_content=structured)
        if building:
            answer.meta = {"indexing": "running"}
        return answer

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
          ``source``.
        - ``topics`` (int): the number of distinct topics of the chunks. Call
          ``sql`` with ``topics`` to list them.
        - ``subjects`` (int): the number of distinct SKOS subjects of the
          chunks. Call ``sql`` with ``subjects`` to list them.
        - ``sources`` (array of str): the sorted, de-duplicated list of distinct
          ``source`` values across all chunks (the documents or files indexed).
          Scan it to judge whether the corpus covers the topic at hand before
          spending a ``search`` call.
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
        store = VectorStore(settings=resolved, embedder=shared.for_store())
        try:
            last_job = settle_index_job(store)
            chunks = store.list_vectors()
            sources = sorted({chunk.source for chunk in chunks if chunk.source})
            row = store._con.execute(
                "SELECT (SELECT count(*) FROM kb_documents), "
                "(SELECT count(DISTINCT topic) FROM kb_topics), "
                "(SELECT count(DISTINCT subject) FROM kb_subjects)"
            ).fetchone()
            documents, topics, subjects = row if row else (0, 0, 0)
            indexing = job.snapshot().model_dump()
            indexing["last_job"] = last_job.model_dump() if last_job else None
            return {
                "db_path": store.settings.db_path,
                "backend": store.settings.backend,
                "dimensions": store.dimensions,
                "chunks": len(chunks),
                "documents": documents,
                "topics": topics,
                "subjects": subjects,
                "sources": sources,
                "indexing": indexing,
            }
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

    @server.tool()
    def schema() -> dict:
        """List what the ``sql`` tool can query: the views and the statements.

        Call it once before ``sql``, to learn the columns to select and the
        statements to run by name.

        Returns a JSON object with these fields:

        - ``views`` (array): each ``kb_*`` view, with its ``name`` and its
          ``columns``, each a ``name`` and a DuckDB ``type``. ``kb_chunks``
          has a row per chunk, ``kb_documents`` per document,
          ``kb_annotations`` per metadata leaf (``path`` and ``value``),
          ``kb_topics`` and ``kb_subjects`` per topic or subject of a chunk,
          and ``kb_projection`` per field the chunks were embedded with.
        - ``statements`` (array): each statement ``sql`` runs by name, with its
          ``name``, its ``description``, its ``origin`` (``local`` for the
          ``.sql`` folder of the pages, ``reference`` for those shipped with
          the package) and ``check``, true for a quality gate that returns a
          row per finding.
        """
        con = _locked()
        try:
            views = [
                {
                    "name": name,
                    "columns": [
                        {"name": column, "type": kind}
                        for column, kind, *_ in con.execute(
                            f"DESCRIBE {name}"
                        ).fetchall()
                    ],
                }
                for name in VIEWS
            ]
        finally:
            con.close()
        statements = [
            {
                "name": item.name,
                "description": item.description,
                "origin": item.origin,
                "check": item.check,
            }
            for item in available(sql_folder).values()
        ]
        return {"views": views, "statements": statements}

    @server.tool()
    def sql(
        statement: str,
        max_rows: Annotated[int, Field(ge=1)] = _MAX_ROWS,
    ) -> dict:
        """Query the knowledge base in SQL, read-only.

        Use it to learn the vocabulary of the corpus before a ``search``: its
        documents, topics, subjects and annotations. Call ``schema`` first for
        the views, their columns and the statements.

        Args:
            statement: The name of a statement listed by ``schema``, such as
                ``topics`` or ``documents``, or SQL text, such as
                ``SELECT topic, count(*) AS n FROM kb_topics GROUP BY topic``.
                A name made of letters, digits, dots, dashes and underscores
                runs that statement; anything else runs as SQL.
            max_rows: The most rows to return (default 100). Narrow the query
                rather than raising it.

        Returns a JSON object with these fields:

        - ``statement`` (str or null): the name of the statement that ran,
          or null for SQL text.
        - ``columns`` (array of str): the columns of the result, in order.
        - ``rows`` (array of objects): one object per row, keyed by column.
        - ``row_count`` (int): the number of rows returned.
        - ``truncated`` (bool): true when the query had more than ``max_rows``
          rows.

        The connection is read-only and reaches neither files nor the
        network: a write, ``COPY ... TO``, ``read_csv``, ``ATTACH``,
        ``INSTALL`` or ``SET`` fails, and the error says why.
        """
        name: str | None = None
        text = statement
        if is_name(statement):
            known = available(sql_folder)
            if statement.strip() not in known:
                raise ToolError(
                    f"no statement named {statement.strip()!r}; "
                    f"call `schema` for the names: {', '.join(known)}"
                )
            name = statement.strip()
            text = known[name].text
        con = _locked()
        try:
            relation = con.sql(text)
            if relation is None:
                columns: list[str] = []
                fetched: list[tuple] = []
            else:
                columns = list(relation.columns)
                fetched = relation.limit(max_rows + 1).fetchall()
        except duckdb.Error as error:
            raise ToolError(str(error)) from error
        finally:
            con.close()
        kept = fetched[:max_rows]
        rows = [
            pydantic_core.to_jsonable_python(
                dict(zip(columns, row, strict=True)), fallback=str
            )
            for row in kept
        ]
        return {
            "statement": name,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": len(fetched) > max_rows,
        }

    if folder is not None:
        configured = folder

        @server.tool()
        def index(cancel: bool = False) -> dict:
            """Refresh the index from the folder of documents the server serves.

            Call it when the user says documents were added to the folder or
            changed, so that ``search`` finds the new content. It re-indexes
            only the folder the server was started with. Indexing is
            incremental, so only new or changed files are embedded, and files
            that disappeared leave the index. It never changes the documents
            themselves.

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
            """
            if cancel:
                job.cancel()
                return job.snapshot().model_dump()
            return job.start(configured, recursive).model_dump()

    if index_folder is not None:
        if foreground:
            job.run(index_folder, recursive)
        else:
            job.start(index_folder, recursive)
    return server


def run_stdio(
    settings: Settings | None = None,
    index_folder: str | None = None,
    recursive: bool = False,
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
    The ``sql`` tool runs the statements of ``sql_folder`` and the reference
    statements.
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
