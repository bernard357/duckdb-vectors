"""Index a folder into a vector store with ETag reuse.

Drives a :class:`Chunker` to walk the folder — the chunker owns traversal and
decides which files it handles — and embeds only the chunks whose content
changed since the last run. An etag fingerprints each chunk's embedded text
plus the embedder identity; a chunk whose etag already exists reuses the stored
vector instead of paying for a fresh embedding.

Only rows that are new or differ from what is stored (etag, source, position,
title, or metadata) are written, and rows whose ``chunk_id`` no longer appears
in the folder are pruned, except those of a file or a sub-folder that could not
be read. Re-indexing an unchanged folder therefore writes nothing and skips the
full-text rebuild. Chunking runs before the store touches the database, so the
file lock covers only the lookups and the writes. A row's ``stamped_at`` records
when it was last written.
"""

import contextlib
import datetime
import json
import logging
import os
import threading
import uuid
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol

from pydantic import BaseModel, ValidationError

from duckdb_vectors import locator as locators
from duckdb_vectors.attribute_stats import rebuild as rebuild_stats
from duckdb_vectors.chunkers.base import Chunker
from duckdb_vectors.chunkers.composite import with_notes
from duckdb_vectors.chunkers.filesystem import FilesystemChunker, reserve
from duckdb_vectors.chunkers.notes import NoteChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.freshness import FileRecord, save_record, update_files
from duckdb_vectors.indexing import (
    RepositoryWalk,
    SkippedFile,
    WalkRules,
    list_files,
)
from duckdb_vectors.locks import LockBusyError, file_lock
from duckdb_vectors.models import Chunk
from duckdb_vectors.skos import SKOS_KEY, Scheme, graph_rows, load_scheme, subjects_of
from duckdb_vectors.store import VectorStore

logger = logging.getLogger(__name__)


# Chunks per write batch; a batch ends at the first file boundary past it.
BATCH_CHUNKS = 256
# The lock file of the writers of notes, in the work folder.
MEMORY_LOCK = "memory.lock"


class IndexProgress(BaseModel):
    """Counts of an :func:`index_folder` run so far, passed to ``progress``.

    ``files_total`` is 0 when the chunker cannot list its files ahead.
    """

    files_done: int = 0
    files_total: int = 0
    chunks: int = 0
    embedded: int = 0
    reused: int = 0


class IndexReport(BaseModel):
    """Outcome of an :func:`index_folder` run.

    ``written`` counts rows actually inserted or replaced: zero when re-indexing
    an unchanged folder, which then leaves the database untouched. The chunks
    kept for what could not be read are in no count; ``skipped`` counts these
    files and folders as ``unreadable``, and ``skipped_files`` names them.
    """

    files: int = 0
    chunks: int = 0
    embedded: int = 0
    reused: int = 0
    written: int = 0
    pruned: int = 0
    skipped: dict[str, int] = {}
    skipped_files: list[SkippedFile] = []


# What the command ``cluster`` of the releases before #189 recorded.
_DOCUMENT_CLUSTERS_KEY = "clusters"


def _forget_document_clusters(store: VectorStore) -> None:
    """Remove the attributes that the former command ``cluster`` wrote, once.

    Its record tells the value that it gave to each document. Another value comes
    from the document itself, and stays.
    """
    raw = store.read_state(_DOCUMENT_CLUSTERS_KEY)
    if raw is None:
        return
    try:
        given = json.loads(raw)["assignments"]
    except (ValueError, KeyError, TypeError):
        given = {}
    if isinstance(given, dict) and given:
        rows = store._con.execute(
            "SELECT chunk_id, locator, json_extract_string(metadata, '$.cluster') "
            "FROM chunks "
            "WHERE json_extract_string(metadata, '$.cluster') IS NOT NULL"
        ).fetchall()
        store.merge_metadata(
            {
                chunk_id: {"cluster": None, "cluster_label": None}
                for chunk_id, locator, value in rows
                if value == given.get(locator)
            }
        )
    store._con.execute(
        "DELETE FROM index_state WHERE key = ?", [_DOCUMENT_CLUSTERS_KEY]
    )


INDEX_JOB_KEY = "index_job"
INDEX_JOB_VERSION = 1

IndexJobStatus = Literal["running", "succeeded", "failed", "cancelled", "interrupted"]

_ACTIVE_RUNS: set[str] = set()
_ACTIVE_LOCK = threading.Lock()


class StateReader(Protocol):
    """What reading the index job needs of a store: one state lookup.

    :class:`~duckdb_vectors.store.VectorStore` satisfies it, and so does a
    read-only connection wrapper, such as the one ``duckdb-vectors doctor``
    uses.
    """

    def read_state(self, key: str) -> str | None: ...


class IndexJob(BaseModel):
    """The persisted state of the last indexing job of a database.

    One record lives under :data:`INDEX_JOB_KEY` in ``index_state``. ``run_id``
    names the process run that owns a ``running`` record, so a later writer can
    tell a live job from one a crash left behind. ``status`` is internal: the
    MCP tool ``describe_database`` exposes it under ``indexing.last_job`` and
    keeps its own ``idle`` / ``running`` / ``failed`` state unchanged.
    """

    version: int = 1
    run_id: str = ""
    status: IndexJobStatus = "running"
    folder: str = ""
    recursive: bool = False
    started_at: str = ""
    updated_at: str = ""
    files_done: int = 0
    files_total: int = 0
    chunks: int = 0
    embedded: int = 0
    reused: int = 0
    written: int = 0
    pruned: int = 0
    error: str | None = None


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat()


def read_index_job(store: "StateReader") -> IndexJob | None:
    """The persisted job record, or ``None`` when the database has none.

    A record that does not parse comes back as an ``interrupted`` job carrying
    the parse error, so a caller can show it without failing.
    """
    raw = store.read_state(INDEX_JOB_KEY)
    if not raw:
        return None
    try:
        job = IndexJob.model_validate_json(raw)
    except ValidationError as error:
        return IndexJob(
            status="interrupted",
            updated_at=_now(),
            error=f"unreadable index job record: {error}",
        )
    if job.version != INDEX_JOB_VERSION:
        return IndexJob(
            version=job.version,
            status="interrupted",
            updated_at=_now(),
            error=f"unsupported index job version: {job.version}",
        )
    return job


def write_index_job(store: VectorStore, job: IndexJob) -> None:
    """Persist ``job`` as the last indexing job of the database."""
    store.write_state(INDEX_JOB_KEY, job.model_dump_json())


def settled(job: IndexJob | None) -> IndexJob | None:
    """``job`` as it is, or ``interrupted`` when its run is gone."""
    if job is None or job.status != "running":
        return job
    with _ACTIVE_LOCK:
        active = job.run_id in _ACTIVE_RUNS
    if active:
        return job
    return job.model_copy(
        update={
            "status": "interrupted",
            "updated_at": _now(),
            "error": job.error or "the process that ran this job is gone",
        }
    )


def settle_index_job(store: VectorStore) -> IndexJob | None:
    """Mark a ``running`` record ``interrupted`` when its run is gone.

    The check is safe under DuckDB's single-writer lock: a process that can
    open the database for writing is the only writer, and any other run that
    left a ``running`` record is dead. A run of this process stays untouched.
    The record of a read-only database is returned settled, and stays as it is.
    """
    # One read: a running job rewrites its record between two of them.
    recorded = read_index_job(store)
    job = settled(recorded)
    if job is not None and job is not recorded and not store.read_only:
        write_index_job(store, job)
    return job


def is_excluded(folder: Path, source: str, skipped: list[Path]) -> bool:
    """Whether the file of ``source`` is at or under one of the ``skipped`` paths."""
    if not skipped:
        return False
    try:
        parsed = locators.parse(source)
    except locators.LocatorError:
        parsed = None
    if parsed is not None and parsed.scheme != locators.FILE_SCHEME:
        return False
    path = (folder / (parsed.path if parsed else source)).resolve()
    return any(path == item or item in path.parents for item in skipped)


class EmptyFolderError(RuntimeError):
    """A run found nothing to index and would remove every indexed file."""


def require_folder(folder: str | Path) -> None:
    """Raise unless ``folder`` is a folder whose entries can be listed.

    The walk skips what it cannot read, so a folder that is away, such as an
    unmounted network drive, would look like one whose files were all deleted.

    Raises:
        FileNotFoundError: the folder does not exist.
        NotADirectoryError: the path is not a folder.
        OSError: the folder cannot be listed, such as ``PermissionError``.
    """
    try:
        with os.scandir(folder):
            pass
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f"the folder {folder} does not exist; the index is unchanged"
        ) from error
    except NotADirectoryError as error:
        raise NotADirectoryError(
            f"{folder} is not a folder; the index is unchanged"
        ) from error
    except OSError as error:
        raise type(error)(
            f"the folder {folder} cannot be read ({error.strerror}); "
            "the index is unchanged"
        ) from error


def index_folder(
    store: VectorStore,
    folder: str | Path,
    chunker: Chunker | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
    rules: WalkRules | None = None,
    batch_size: int | None = None,
    progress: Callable[[IndexProgress], bool | None] | None = None,
    workers: int = 16,
    allow_empty: bool = False,
) -> IndexReport:
    """Index every file ``chunker`` handles under ``folder`` into ``store``.

    Only chunks whose etag is new or changed are embedded; unchanged chunks
    reuse their stored vector, and unchanged rows are not rewritten. Chunks for
    files that disappeared are pruned. A file or a sub-folder that could not be
    read, or a file that does not parse, did not disappear: its chunks stay as
    they are, and the report names it as ``unreadable``.

    An explicit ``chunker`` instance wins. With no explicit ``chunker``,
    indexing uses the composite chunker, which dispatches each file to the
    registered chunker that claims its MIME type. ``rules`` is the walk policy
    of the manifest's ``indexing`` section, applied to the chunker before the
    walk; the report counts the skipped files per reason under ``skipped`` and
    names the first ones under ``skipped_files``.
    Files at or under a path of ``exclude`` are never indexed, such as the
    manifest, the work folder and the database file of a knowledge base.
    The chunker owns the folder
    walk; this function wraps it in the run-level ``begin_indexing`` /
    ``end_indexing`` hook pair and guarantees ``end_indexing`` runs even if
    indexing raises.

    Chunks are written in batches of whole files, of at least ``batch_size``
    chunks (default :data:`BATCH_CHUNKS`), so another store sees the files of
    a finished batch before the run ends. The keyword index is rebuilt once,
    at the end; a keyword search during the run repairs it first. ``progress``
    receives the counts of the run when it starts, with the number of files to
    index, then after each batch. Returning ``False`` from ``progress`` asks
    the run to stop at the next batch boundary; the index keeps the batches
    already written and returns a report with status ``cancelled``.

    ``recursive`` covers the sub-folders, by default as in a manifest.

    With another embedding model than the one that built the database, every
    document is embedded again, those added by software included, so that no
    vector of the previous model stays. Another width needs another file.

    The run is recorded under :data:`INDEX_JOB_KEY` in ``index_state``:
    ``running`` at the start, then ``succeeded``, ``failed``, ``cancelled``, or
    ``interrupted`` when a later writer finds a ``running`` record whose run is
    gone. The record is the only write of an otherwise unchanged re-index, so
    the chunks and the keyword index stay untouched.

    A folder that is missing or cannot be listed raises before any write, so
    the index keeps its documents. A walk that finds nothing to index, while
    the database holds files, raises too: an unmounted drive can leave an empty
    mount point. ``allow_empty`` accepts it, and empties the index of its files.
    A walk that could not read its files keeps their chunks and does not raise.

    With a memory of notes, the run ends with a last look at them, under the lock
    of their writers: a note written or corrected during the run is indexed.

    Raises:
        FileNotFoundError: the folder does not exist.
        NotADirectoryError: the path is not a folder.
        OSError: the folder cannot be listed.
        EmptyFolderError: the run would remove every indexed file.
        ExtensionNotAvailableError: a DuckDB extension is missing, and it cannot be
            installed.
        ReadOnlyDatabaseError: the database file cannot be written.
        EmbeddingMismatchError: the model does not fit the stored vectors.
    """
    require_folder(folder)
    chunker = _with_memory(store, chunker or resolve_chunker("composite"))
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if rules is not None:
        configure = getattr(chunker, "configure", None)
        if configure is not None:
            configure(rules)
    store.require_writable()
    store.check_dimensions()
    folder = Path(folder)
    size = BATCH_CHUNKS if batch_size is None else batch_size
    skipped = [Path(item).resolve() for item in exclude]
    scheme = _scheme(store)
    stamp = datetime.datetime.now(datetime.UTC)
    report = IndexReport()
    # Before the files are listed: what changes later is seen as changed.
    watch = _MemoryWatch.of(store, folder, chunker, recursive, skipped)
    paths = (
        chunker.files(folder, recursive)
        if isinstance(chunker, FilesystemChunker)
        else None
    )
    stamps: dict[Path, FileRecord] = {}
    if isinstance(chunker, FilesystemChunker):
        chunker.stamps = stamps
    status = IndexProgress(files_total=len(paths) if paths is not None else 0)
    written: list[Chunk] = []
    pending: list[Chunk] = []
    done: set[str] = set()
    settle_index_job(store)
    job = IndexJob(
        run_id=uuid.uuid4().hex,
        status="running",
        folder=str(folder),
        recursive=recursive,
        # The time of the chunks: a filter from it finds what this run wrote.
        started_at=stamp.isoformat(),
        updated_at=_now(),
        files_total=status.files_total,
    )
    with _ACTIVE_LOCK:
        _ACTIVE_RUNS.add(job.run_id)
    write_index_job(store, job)
    cancelled = False

    def sync_job(files_done: int | None = None) -> None:
        nonlocal job
        job = job.model_copy(
            update={
                "updated_at": _now(),
                "files_done": status.files_done if files_done is None else files_done,
                "files_total": max(status.files_total, status.files_done),
                "chunks": report.chunks,
                "embedded": report.embedded,
                "reused": report.reused,
                "written": report.written,
                "pruned": report.pruned,
            }
        )
        write_index_job(store, job)

    def finish(state: IndexJobStatus, error: str | None = None) -> None:
        nonlocal job
        sync_job(report.files or status.files_done)
        job = job.model_copy(
            update={"status": state, "error": error, "updated_at": _now()}
        )
        write_index_job(store, job)

    def notify() -> bool:
        nonlocal cancelled
        sync_job()
        if progress is not None and progress(status.model_copy()) is False:
            cancelled = True
        return not cancelled

    def flush() -> bool:
        _write_batch(store, pending, scheme, stamp, report)
        written.extend(pending)
        done.update(chunk.locator for chunk in pending)
        pending.clear()
        status.files_done = len(done)
        status.chunks = report.chunks
        status.embedded = report.embedded
        status.reused = report.reused
        return notify()

    try:
        if not notify():
            finish("cancelled")
            return report
        chunker.begin_indexing()
        stream: Iterator[Chunk] | None = None
        try:
            if isinstance(chunker, FilesystemChunker):
                stream = chunker.chunk_folder(
                    folder, recursive=recursive, paths=paths, workers=workers
                )
            else:
                stream = chunker.chunk_folder(folder, recursive=recursive)
            for chunk in stream:
                if is_excluded(folder, chunk.locator, skipped):
                    continue
                if (
                    pending
                    and len(pending) >= size
                    and chunk.locator != pending[-1].locator
                ):
                    if not flush():
                        break
                if cancelled:
                    break
                pending.append(chunk)
            if pending and not cancelled:
                flush()
        finally:
            # A walk stopped early still has read-ahead workers: closing it
            # waits for them, before the chunker releases what they use.
            try:
                close = getattr(stream, "close", None)
                if close is not None:
                    close()
            finally:
                chunker.end_indexing()
        report.skipped = _walk_skips(chunker)
        report.skipped_files = _walk_skipped_files(chunker)

        report.files = len(done) if cancelled else 0
        if not cancelled:
            report.files = getattr(chunker, "_files_seen", len(done))
        unread = {path.strip() for path in getattr(chunker, "unread", ())}
        with contextlib.ExitStack() as held:
            if watch is not None:
                try:
                    held.enter_context(watch.lock())
                    walk_rules = getattr(chunker, "rules", None) or WalkRules()
                    watch.catch_up(
                        walk_rules, written, unread, scheme, stamp, report, stamps
                    )
                except (LockBusyError, OSError) as error:
                    # The notes stay as they are: the next run reads them again.
                    logger.warning("the notes were not read a last time: %s", error)
                    unread.add(watch.source)
            if cancelled:
                finish("cancelled")
                return report

            current = {chunk.chunk_id for chunk in written}
            unread_ids = tuple(getattr(chunker, "unread_ids", ()))
            kept = _kept_chunks(store, folder, current, unread, unread_ids, skipped)
            if not written and not kept and not allow_empty:
                _refuse_to_empty(store, folder)
            namespace = scheme.namespace if scheme is not None else ""
            names = scheme.prefixes if scheme is not None else None
            graph = None
            if scheme is not None:
                stored = (
                    [c for c in store.list_vectors() if c.chunk_id in kept]
                    if kept
                    else []
                )
                graph = graph_rows(scheme, [*written, *stored])
            if not written and not kept:
                report.pruned = _purge_all(store)
            else:
                rows = store._con.execute(
                    "SELECT chunk_id FROM chunks WHERE starts_with(locator, ?)",
                    [f"{locators.FILE_SCHEME}{locators.SEPARATOR}"],
                ).fetchall()
                seen = current | kept
                report.pruned = _delete_chunks(
                    store, [row[0] for row in rows if row[0] not in seen]
                )
        changing = store.changing_embedding_model()
        if changing:
            _embed_other_documents(store, scheme, stamp, report, kept)
        if changing or (
            (written or kept)
            and (
                report.written
                or report.pruned
                or store.keyword_fields_changed()
                or store._keyword_tokens_changed()
            )
        ):
            store._rebuild_fts()
        store.settle_embedding_model()
        store._record_memory()
        store.refresh_graph(graph, namespace, names)
        _forget_document_clusters(store)
        rebuild_stats(store, scheme, stamp)
        if paths is not None:
            save_record(
                store,
                folder,
                {
                    path: found
                    for path, found in stamps.items()
                    if not is_excluded(
                        folder, path.relative_to(folder).as_posix(), skipped
                    )
                },
                unread,
                recursive,
                bool(report.written or report.pruned),
            )
        if status.files_done != report.files and progress is not None:
            status.files_done = report.files
            progress(status.model_copy())
        finish("succeeded")
        return report
    except KeyboardInterrupt:
        try:
            finish("cancelled", error="cancelled")
        except Exception:  # pragma: no cover - the record must not mask the stop
            logger.exception("Could not record the cancelled indexing job")
        raise
    except BaseException as error:
        try:
            finish("failed", error=f"{type(error).__name__}: {error}")
        except Exception:  # pragma: no cover - the record must not mask the error
            logger.exception("Could not record the failed indexing job")
        raise
    finally:
        if isinstance(chunker, FilesystemChunker):
            chunker.stamps = None
        with _ACTIVE_LOCK:
            _ACTIVE_RUNS.discard(job.run_id)


def _with_memory(store: VectorStore, chunker: Chunker) -> Chunker:
    """``chunker``, which reads the notes of the memory when there is one."""
    memory = store.settings.memory_folder
    if memory is None or not isinstance(chunker, FilesystemChunker):
        return chunker
    return with_notes(chunker, memory)


def index_files(
    store: VectorStore,
    folder: str | Path,
    paths: Iterable[Path],
    chunker: Chunker | None = None,
) -> IndexReport:
    """Index the files ``paths`` of ``folder``, and leave every other one alone.

    Their chunks are those of :func:`index_folder` with the same ``chunker``,
    and nothing is removed. The rules of the walk are not applied: a file that
    it skips would leave the index at the next full run. The next keyword search
    rebuilds its index.

    Raises:
        ReadOnlyDatabaseError: the database file cannot be written.
        EmbeddingMismatchError: another model built the stored vectors.
    """
    chunker = _with_memory(store, chunker or resolve_chunker("composite"))
    if not isinstance(chunker, FilesystemChunker):
        raise TypeError("index_files needs a FilesystemChunker")
    store.require_writable()
    store.check_embedding_model()
    report = IndexReport()
    chunker.begin_indexing()
    try:
        chunker.stamps = {}
        chunks = list(chunker.chunk_files(Path(folder), list(paths)))
    finally:
        stamps, chunker.stamps = chunker.stamps or {}, None
        chunker.end_indexing()
    if chunks:
        stamp = datetime.datetime.now(datetime.UTC)
        _write_batch(store, chunks, _scheme(store), stamp, report)
    update_files(store, Path(folder), stamps)
    store._record_memory()
    store.release()
    report.files = chunker._files_seen
    report.skipped = _walk_skips(chunker)
    report.skipped_files = _walk_skipped_files(chunker)
    return report


type _FileState = tuple[int, int, int] | None


def _file_state(path: Path) -> _FileState:
    """What changes when a file is written or replaced."""
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size, found.st_ino


class _MemoryWatch:
    """The notes that other writers change while a full run is going on.

    The run reads each note once, then removes the chunks of the files that it
    did not list. Without a last look, a note written meanwhile would leave the
    search, and a correction would be covered by the state that the run read.
    """

    def __init__(
        self, store: VectorStore, folder: Path, memory: Path, skipped: list[Path]
    ) -> None:
        self._store = store
        self._folder = folder
        self._skipped = skipped
        self.source = memory.resolve().relative_to(folder.resolve()).as_posix()
        self._memory = folder / self.source
        self._chunker = NoteChunker(memory)
        self._before = self._states()

    @classmethod
    def of(
        cls,
        store: VectorStore,
        folder: Path,
        chunker: Chunker,
        recursive: bool,
        skipped: list[Path],
    ) -> "_MemoryWatch | None":
        """The watch of a run that reads the notes, or ``None``."""
        memory = store.settings.memory_folder
        if memory is None or not recursive:
            return None
        if not isinstance(chunker, FilesystemChunker):
            return None
        if not memory.resolve().is_relative_to(folder.resolve()):
            return None
        return cls(store, folder, memory, skipped)

    def _states(self) -> dict[Path, tuple[_FileState, _FileState]]:
        return {
            path: (_file_state(path), _file_state(sidematter_path(path)))
            for path in list_files(self._memory)
            if self._chunker.handles(path)
        }

    def lock(self) -> contextlib.AbstractContextManager[None]:
        """The lock of the writers of notes. The database is let go first: a
        writer that has the lock waits for it."""
        self._store.release()
        settings = self._store.settings
        return file_lock(settings.work / MEMORY_LOCK, settings.lock_timeout)

    def _kept(self, paths: list[Path], rules: WalkRules) -> list[Path]:
        """The files that the walk of the run would keep."""
        ignores = [*list_files(self._folder, False), *list_files(self._memory)]
        for parent in self._memory.parents:
            if parent == self._folder:
                break
            ignores += list_files(parent, False)
        walk = RepositoryWalk(self._folder, rules, entries=ignores)
        return [
            path
            for path in paths
            if walk.reason(path) is None
            and walk.content_reason(path) is None
            and not is_excluded(
                self._folder, path.relative_to(self._folder).as_posix(), self._skipped
            )
        ]

    def catch_up(
        self,
        rules: WalkRules,
        written: list[Chunk],
        unread: set[str],
        scheme: Scheme | None,
        stamp: datetime.datetime,
        report: IndexReport,
        stamps: dict[Path, FileRecord],
    ) -> None:
        """Index what changed since the start; the caller holds the lock.

        ``written`` and ``unread`` become those of a run that would start now.
        """
        now = self._states()
        changed = [p for p, state in now.items() if state != self._before.get(p)]
        gone = [path for path in self._before if path not in now]
        if not changed and not gone:
            return
        sources = {p.relative_to(self._folder).as_posix() for p in (*changed, *gone)}
        names = {str(locators.for_path(source)) for source in sources}
        written[:] = [chunk for chunk in written if chunk.locator not in names]
        unread -= {source.strip() for source in sources}
        refused = [file for file in report.skipped_files if file.path in sources]
        for file in refused:
            report.skipped_files.remove(file)
            report.skipped[file.reason] -= 1

        kept = self._kept(changed, rules)
        for path in (*changed, *gone):
            stamps.pop(path, None)
        self._chunker.stamps = stamps
        chunks = list(self._chunker.chunk_files(self._folder, kept))
        self._chunker.stamps = None
        if chunks:
            _write_batch(self._store, chunks, scheme, stamp, report)
        written.extend(chunks)
        report.chunks = len(written)
        report.files += len(set(changed) - set(self._before)) - len(gone)
        unread |= {source.strip() for source in self._chunker.unread}
        for reason, count in _walk_skips(self._chunker).items():
            report.skipped[reason] = report.skipped.get(reason, 0) + count
        report.skipped = {k: count for k, count in report.skipped.items() if count}
        report.skipped_files += _walk_skipped_files(self._chunker)


def _is_unread(locator: str, unread: set[str]) -> bool:
    """Whether the file of ``locator`` is at or under one of the ``unread`` paths.

    A locator drops the spaces around a path, so ``unread`` holds stripped paths.
    """
    path = PurePosixPath(locators.local_path(locator))
    return any(str(item).strip() in unread for item in (path, *path.parents))


def _kept_chunks(
    store: VectorStore,
    folder: Path,
    current: set[str],
    unread: set[str],
    unread_ids: tuple[str, ...],
    skipped: list[Path],
) -> set[str]:
    """The stored chunks this run did not see because their file was not read.

    ``current`` holds the chunks the run wrote. ``unread_ids`` are the chunk id
    prefixes of the damaged parts of files that were read otherwise. A file
    excluded from the index is not kept, wherever it is.
    """
    if not unread and not unread_ids:
        return set()
    rows = store._con.execute(
        "SELECT locator, list(chunk_id) FROM chunks "
        "WHERE starts_with(locator, ?) GROUP BY locator",
        [f"{locators.FILE_SCHEME}{locators.SEPARATOR}"],
    ).fetchall()
    return {
        chunk_id
        for locator, chunk_ids in rows
        if not is_excluded(folder, locator, skipped)
        for whole in (_is_unread(locator, unread),)
        for chunk_id in chunk_ids
        if chunk_id not in current and (whole or chunk_id.startswith(unread_ids))
    }


def _walk_skips(chunker: Chunker) -> dict[str, int]:
    """The files the last walk skipped, per reason, or an empty mapping."""
    skipped = getattr(chunker, "skipped", None)
    return dict(skipped) if skipped else {}


def _walk_skipped_files(chunker: Chunker) -> list[SkippedFile]:
    """The files the last walk skipped, named and bounded, or an empty list."""
    named = getattr(chunker, "skipped_files", None)
    return list(named) if named else []


def _write_batch(
    store: VectorStore,
    chunks: list[Chunk],
    scheme: Scheme | None,
    stamp: datetime.datetime,
    report: IndexReport,
) -> None:
    """Embed and write the new or changed chunks of one batch.

    The store connects only for the lookups and the writes, and is released
    while the batch embeds and after it is written, so other processes can
    open the file between batches. The release keeps the keyword index marked
    stale: the end of the run rebuilds it once.
    """
    if scheme is not None:
        resolve_concepts(chunks, scheme)
    # The etag fingerprints the text that is embedded: the raw text, or the
    # raw text behind its tags when tagging is on.
    model_id = store.embedder.model_identifier
    embedded = dict(
        zip(
            (chunk.chunk_id for chunk in chunks),
            store.embedded_texts(chunks),
            strict=True,
        )
    )
    for chunk in chunks:
        chunk.etag = compute_etag(embedded[chunk.chunk_id], model_id, store.dimensions)
    report.chunks += len(chunks)

    stored = _stored_signatures(store, [chunk.chunk_id for chunk in chunks])
    changed = [
        chunk for chunk in chunks if stored.get(chunk.chunk_id) != _signature(chunk)
    ]
    reusable = _reusable_vectors(store, {chunk.etag for chunk in changed})
    to_embed = [chunk for chunk in changed if chunk.etag not in reusable]
    unique_missing = list({chunk.etag: chunk for chunk in to_embed}.values())
    if unique_missing:
        # Embedding needs no database: release the lock while it runs so other
        # sessions can query; the store reconnects lazily for the writes.
        store.release()
        vectors = store.embedder.embed(
            [embedded[chunk.chunk_id] for chunk in unique_missing]
        )
        for chunk, vector in zip(unique_missing, vectors, strict=True):
            reusable[chunk.etag] = vector
    report.embedded += len(unique_missing)
    report.reused += len(chunks) - len(unique_missing)

    if changed:
        store._write_rows(
            [(chunk, chunk.etag, reusable[chunk.etag]) for chunk in changed], stamp
        )
        report.written += len(changed)
    store.release()


def _embed_other_documents(
    store: VectorStore,
    scheme: Scheme | None,
    stamp: datetime.datetime,
    report: IndexReport,
    kept: set[str],
) -> None:
    """Embed the chunks that the walk did not read with the model of the run.

    The walk embeds the files again when the model changes; the documents that
    software added, and the ``kept`` chunks of files that could not be read,
    would keep vectors of the previous model.
    """
    prefix = f"{locators.FILE_SCHEME}{locators.SEPARATOR}"
    others = [
        chunk
        for chunk in store.list_vectors()
        if chunk.chunk_id in kept or not chunk.locator.startswith(prefix)
    ]
    seen = report.chunks
    for start in range(0, len(others), BATCH_CHUNKS):
        _write_batch(store, others[start : start + BATCH_CHUNKS], scheme, stamp, report)
    report.chunks = seen  # the report counts the chunks of the folder


def _scheme(store: VectorStore) -> Scheme | None:
    """The SKOS scheme of the store settings, or ``None`` when none is set."""
    path = getattr(store.settings, "skos_scheme", None)
    return load_scheme(path) if path else None


def resolve_concepts(chunks: list[Chunk], scheme: Scheme) -> None:
    """Fill the reserved ``skos`` mapping of every chunk that has subjects.

    It holds ``subject``, ``labels``, ``broader``, ``narrower`` and ``related``,
    read by ``prefix.fields`` and ``suffix.fields`` like any other key. A
    subject that the scheme does not define is kept, adds no label, and is
    reported once per document.
    """
    unknown: dict[str, set[str]] = {}
    for chunk in chunks:
        subjects = subjects_of(chunk.metadata)
        if not subjects:
            continue
        mapping, missing = scheme.resolve(subjects)
        reserve(chunk.metadata, SKOS_KEY, mapping)
        unknown.setdefault(chunk.locator, set()).update(missing)
    for source, names in sorted(unknown.items()):
        if names:
            logger.warning(
                "%s: subjects not in the SKOS scheme: %s",
                source,
                ", ".join(sorted(names)),
            )


def _signature(chunk: Chunk) -> tuple:
    """The stored fields that decide whether a chunk's row must be rewritten."""
    return (chunk.etag, chunk.locator, chunk.position, chunk.title, chunk.metadata)


def _stored_signatures(store: VectorStore, chunk_ids: list[str]) -> dict[str, tuple]:
    """Map each stored ``chunk_id`` of ``chunk_ids`` to its signature.

    Vectors are not loaded.
    """
    rows = store._con.execute(
        "SELECT chunk_id, etag, locator, position, title, metadata FROM chunks "
        "WHERE chunk_id IN (SELECT unnest(?))",
        [chunk_ids],
    ).fetchall()
    return {
        row[0]: (row[1], row[2], row[3], row[4], json.loads(row[5]) if row[5] else {})
        for row in rows
    }


def _delete_chunks(store: VectorStore, chunk_ids: list[str]) -> int:
    """Delete rows by ``chunk_id``; return how many were removed."""
    if chunk_ids:
        with store.writing():
            store._mark_stale()
            store._con.executemany(
                "DELETE FROM chunks WHERE chunk_id = ?",
                [[chunk_id] for chunk_id in chunk_ids],
            )
            store.delete_attributes(chunk_ids)
    return len(chunk_ids)


def _reusable_vectors(store: VectorStore, etags: set[str]) -> dict[str, list]:
    if not etags:
        return {}
    placeholders = ", ".join(["?"] * len(etags))
    rows = store._con.execute(
        f"""
        SELECT etag, ANY_VALUE(embedding)
        FROM chunks WHERE etag IN ({placeholders})
        GROUP BY etag
        """,
        list(etags),
    ).fetchall()
    return {row[0]: row[1] for row in rows}


def _refuse_to_empty(store: VectorStore, folder: Path) -> None:
    """Raise when the database holds files that an empty walk would remove."""
    row = store._con.execute(
        "SELECT count(DISTINCT locator) FROM chunks WHERE starts_with(locator, ?)",
        [f"{locators.FILE_SCHEME}{locators.SEPARATOR}"],
    ).fetchone()
    count = row[0] if row else 0
    if count:
        raise EmptyFolderError(
            f"nothing to index in {folder}, and the index holds {count} document"
            f"{'s' if count > 1 else ''}; the index is unchanged. Check that the "
            "folder is available, or run `duckdb-vectors index --allow-empty` to "
            "empty the index"
        )


def _purge_all(store: VectorStore) -> int:
    with store.writing():
        store._mark_stale()
        removed = store._con.execute(
            "DELETE FROM chunks WHERE starts_with(locator, ?) RETURNING chunk_id",
            [f"{locators.FILE_SCHEME}{locators.SEPARATOR}"],
        ).fetchall()
    store.delete_attributes([row[0] for row in removed])
    store._rebuild_fts()
    return len(removed)
