"""Index a folder into a vector store with ETag reuse.

Drives a :class:`Chunker` to walk the folder — the chunker owns traversal and
decides which files it handles — and embeds only the chunks whose content
changed since the last run. An etag fingerprints each chunk's embedded text
plus the embedder identity; a chunk whose etag already exists reuses the stored
vector instead of paying for a fresh embedding.

Only rows that are new or differ from what is stored (etag, source, position,
title, or metadata) are written, and rows whose ``chunk_id`` no longer appears
in the folder are pruned. Re-indexing an unchanged folder therefore writes
nothing and skips the full-text rebuild. Chunking runs before the store touches
the database, so the file lock covers only the lookups and the writes. A row's
``stamped_at`` records when it was last written.
"""

import datetime
import json
import logging
from collections.abc import Callable, Iterable
from pathlib import Path

from pydantic import BaseModel

from duckdb_vectors.chunkers.base import Chunker
from duckdb_vectors.chunkers.filesystem import reserve
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.models import Chunk
from duckdb_vectors.skos import SKOS_KEY, Scheme, graph_rows, load_scheme, subjects_of
from duckdb_vectors.store import VectorStore

logger = logging.getLogger(__name__)


# Chunks per write batch; a batch ends at the first file boundary past it.
BATCH_CHUNKS = 256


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
    an unchanged folder, which then leaves the database untouched.
    """

    files: int = 0
    chunks: int = 0
    embedded: int = 0
    reused: int = 0
    written: int = 0
    pruned: int = 0


def _is_excluded(folder: Path, source: str, skipped: list[Path]) -> bool:
    """Whether the file of ``source`` is at or under one of the ``skipped`` paths."""
    if not skipped:
        return False
    path = (folder / source).resolve()
    return any(path == item or item in path.parents for item in skipped)


def index_folder(
    store: VectorStore,
    folder: str | Path,
    chunker: Chunker | None = None,
    recursive: bool = False,
    exclude: Iterable[str | Path] = (),
    batch_size: int | None = None,
    progress: Callable[[IndexProgress], None] | None = None,
) -> IndexReport:
    """Index every file ``chunker`` handles under ``folder`` into ``store``.

    Only chunks whose etag is new or changed are embedded; unchanged chunks
    reuse their stored vector, and unchanged rows are not rewritten. Chunks for
    files that disappeared are pruned.

    An explicit ``chunker`` instance wins. With no explicit ``chunker``,
    indexing uses the composite chunker, which dispatches each file to the
    registered chunker that claims its MIME type. Files at or under a path of
    ``exclude`` are never indexed, such as the manifest, the work folder and the
    database file of a knowledge base. The chunker owns the folder
    walk; this function wraps it in the run-level ``begin_indexing`` /
    ``end_indexing`` hook pair and guarantees ``end_indexing`` runs even if
    indexing raises.

    Chunks are written in batches of whole files, of at least ``batch_size``
    chunks (default :data:`BATCH_CHUNKS`), so another store sees the files of
    a finished batch before the run ends. The keyword index is rebuilt once,
    at the end; a keyword search during the run repairs it first. ``progress``
    receives the counts of the run when it starts, with the number of files to
    index, then after each batch.
    """
    chunker = chunker or resolve_chunker("composite")
    folder = Path(folder)
    size = BATCH_CHUNKS if batch_size is None else batch_size
    skipped = [Path(item).resolve() for item in exclude]
    scheme = _scheme(store)
    stamp = datetime.datetime.now(datetime.UTC)
    report = IndexReport()
    status = IndexProgress(files_total=_count_files(chunker, folder, recursive))
    written: list[Chunk] = []
    pending: list[Chunk] = []
    done: set[str] = set()

    def flush() -> None:
        _write_batch(store, pending, scheme, stamp, report)
        written.extend(pending)
        done.update(chunk.source for chunk in pending)
        pending.clear()
        status.files_done = len(done)
        status.chunks = report.chunks
        status.embedded = report.embedded
        status.reused = report.reused
        if progress is not None:
            progress(status.model_copy())

    if progress is not None:
        progress(status.model_copy())
    chunker.begin_indexing()
    try:
        for chunk in chunker.chunk_folder(folder, recursive=recursive):
            if _is_excluded(folder, chunk.source, skipped):
                continue
            if pending and len(pending) >= size and chunk.source != pending[-1].source:
                flush()
            pending.append(chunk)
        if pending:
            flush()
    finally:
        chunker.end_indexing()

    report.files = getattr(chunker, "_files_seen", len(done))
    graph = graph_rows(scheme, written) if scheme is not None else None
    namespace = scheme.namespace if scheme is not None else ""
    if not written:
        report.pruned = _purge_all(store)
    else:
        current = {chunk.chunk_id for chunk in written}
        rows = store._con.execute("SELECT chunk_id FROM chunks").fetchall()
        stored = [row[0] for row in rows]
        report.pruned = _delete_chunks(
            store, [chunk_id for chunk_id in stored if chunk_id not in current]
        )
        if report.written or report.pruned or store.keyword_fields_changed():
            store._rebuild_fts()
    store.refresh_graph(graph, namespace)
    if status.files_done != report.files and progress is not None:
        status.files_done = report.files
        progress(status.model_copy())
    return report


def _count_files(chunker: Chunker, folder: Path, recursive: bool) -> int:
    """How many files the walk of ``chunker`` visits, or 0 when it cannot say."""
    files = getattr(chunker, "files", None)
    return len(files(folder, recursive)) if files is not None else 0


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
        unknown.setdefault(chunk.source, set()).update(missing)
    for source, names in sorted(unknown.items()):
        if names:
            logger.warning(
                "%s: subjects not in the SKOS scheme: %s",
                source,
                ", ".join(sorted(names)),
            )


def _signature(chunk: Chunk) -> tuple:
    """The stored fields that decide whether a chunk's row must be rewritten."""
    return (chunk.etag, chunk.source, chunk.position, chunk.title, chunk.metadata)


def _stored_signatures(store: VectorStore, chunk_ids: list[str]) -> dict[str, tuple]:
    """Map each stored ``chunk_id`` of ``chunk_ids`` to its signature.

    Vectors are not loaded.
    """
    rows = store._con.execute(
        "SELECT chunk_id, etag, source, position, title, metadata FROM chunks "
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


def _purge_all(store: VectorStore) -> int:
    with store.writing():
        store._mark_stale()
        removed = store._con.execute("DELETE FROM chunks RETURNING chunk_id").fetchall()
    store._rebuild_fts()
    return len(removed)
