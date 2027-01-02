"""A filesystem-walking base for format chunkers.

:class:`FilesystemChunker` owns the recursive folder walk and the lifecycle
hooks described on :class:`~duckdb_vectors.chunkers.base.Chunker`. A concrete
chunker subclasses it and implements only two things:

- ``mimetypes`` — the set of MIME types this chunker claims (for example
  ``frozenset({"text/markdown"})``); the base ``handles`` resolves a path's
  MIME type and tests membership.
- ``chunk_file(path)`` — read one file and yield its chunks.

The base provides no-op implementations of all six lifecycle hooks, so a
subclass overrides only the ones it needs. ``begin_indexing`` / ``end_indexing``
are the natural place to load and release a run-scoped resource once (for
example a local OCR engine for a future PDF chunker).

File matching is MIME-based: ``handles`` resolves ``path`` to a MIME type via
the stdlib :func:`mimetypes.guess_type` and tests membership in the chunker's
declared ``mimetypes`` set. The stdlib does not always know the markdown
suffixes, so the missing mappings are registered once at import time below;
``guess_type`` lowercases the suffix, so ``.MD`` resolves through the ``.md``
mapping. A subclass may still override ``handles`` to refine matching when MIME
detection is ambiguous.
"""

import logging
import mimetypes
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from duckdb_vectors import locator as locators
from duckdb_vectors.chunkers.sidematter import SIDEMATTER_SUFFIX, Assigned, orphans
from duckdb_vectors.extensions import ExtensionNotAvailableError
from duckdb_vectors.freshness import FileRecord, stamp_of
from duckdb_vectors.indexing import (
    MAX_REPORTED_SKIPS,
    RefusedFileError,
    RepositoryWalk,
    SkippedFile,
    SkipReason,
    WalkRules,
    list_files,
)
from duckdb_vectors.models import Chunk

logger = logging.getLogger(__name__)

mimetypes.add_type("text/markdown", ".md")
mimetypes.add_type("text/markdown", ".markdown")

DOCUMENT_KEY = "document"
SECTION_KEY = "section"


def reserve(metadata: dict, group: str, values: dict[str, Any]) -> None:
    """Write ``values`` under the reserved ``group`` key of ``metadata``.

    The reserved namespaces (``document``, ``section``, ``skos``) always win over page
    metadata of the same name, as ``section_path`` does. A mapping the page
    already carries under the group keeps its other keys; anything else is
    replaced with a warning.
    """
    current = metadata.get(group)
    if current is not None and not isinstance(current, dict):
        logger.warning("metadata %r is reserved and is replaced", group)
        current = None
    metadata[group] = {**(current or {}), **values}


def _read(
    owner: "FilesystemChunker", path: Path, stamps: dict[Path, FileRecord] | None
) -> list[Chunk]:
    """Read and chunk one file in a worker; an exception travels in the future."""
    if stamps is not None:
        stamps[path] = stamp_of(path)
    return list(owner.chunk_file(path))


class FilesystemChunker:
    """Walk a folder, claim files via ``handles``, and chunk them.

    Subclasses declare ``mimetypes`` and implement ``chunk_file``; everything
    else — MIME-based matching, traversal order, folder/file hook firing, and
    relative-``source`` assignment — is handled here so every format chunker
    behaves identically.

    ``_files_seen`` records how many handled files the last ``chunk_folder``
    walk visited, including files that yielded no chunks, so the indexer can
    report a file count identical to the previous markdown-only walk.
    """

    _files_seen: int = 0
    _skipped: dict[SkipReason, int] = {}
    _skipped_files: list[SkippedFile] = []
    _unread: list[str] | None = None
    _unread_ids: list[str] | None = None
    _walked: tuple[Path, bool, list[Path]] | None = None
    stamps: dict[Path, FileRecord] | None = None
    """When it is a dictionary, the state of each file, taken before reading it."""
    rules: WalkRules = WalkRules()
    mimetypes: frozenset[str] = frozenset()
    parallel_safe: bool = False
    """Whether ``chunk_file`` may run for several files at once.

    Defaults to ``False``: a chunker that shares run-scoped state (a database
    connection, an OCR engine) stays serial. A chunker that declares itself
    safe must not rely on the file hooks for per-file setup, since the read may
    happen in a worker before ``begin_file`` fires on the main thread.
    """

    def owner(self, path: Path) -> "FilesystemChunker | None":
        """The chunker responsible for ``path``; a plain chunker owns them all."""
        return self

    def configure(self, rules: WalkRules) -> None:
        """Adopt the walk rules of the run: text kinds, patterns and size cap."""
        self.rules = rules

    @property
    def skipped(self) -> dict[str, int]:
        """Files the last walk skipped, counted per reason."""
        return {reason.value: count for reason, count in self._skipped.items() if count}

    @property
    def skipped_files(self) -> list[SkippedFile]:
        """Files the last walk skipped, named with size and reason, bounded.

        At most :data:`~duckdb_vectors.indexing.MAX_REPORTED_SKIPS` entries are
        kept, in walk order; the ``skipped`` counts stay complete. An unreadable
        file takes the place of one that a rule skipped when the list is full.
        """
        return list(self._skipped_files)

    @property
    def unread(self) -> list[str]:
        """Files and folders the last walk could not read, all of them.

        The paths are relative to the walked folder, in ``/`` form; ``.`` is the
        folder itself. The indexer keeps the stored chunks at or under them.
        """
        return list(self._unread or [])

    @property
    def unread_ids(self) -> list[str]:
        """Chunk id prefixes of the damaged parts of files that were read.

        A mail archive is the case in point: one message can be damaged while
        the others are indexed. The indexer keeps the stored chunks whose id
        starts with one of these.
        """
        return list(self._unread_ids or [])

    def _take_damaged(self, path: Path) -> set[str]:
        """The parts of ``path`` its last read missed, then forget them.

        Each is the start of a chunk id after the source; the empty string
        stands for a part that cannot be identified. A format that skips a
        damaged part instead of raising overrides this.
        """
        return set()

    def _record_damaged(self, folder: Path, path: Path) -> None:
        """Count and name a file that was read without its damaged parts."""
        owner = self.owner(path)
        parts = owner._take_damaged(path) if owner is not None else set()
        if not parts:
            return
        source = path.relative_to(folder).as_posix()
        if "" in parts:
            self._unread = [*(self._unread or []), source]
        else:
            ids = [f"{source}{part}" for part in sorted(parts)]
            self._unread_ids = [*(self._unread_ids or []), *ids]
        self._count_unreadable(folder, path)

    def _record_unread(self, folder: Path, path: Path) -> None:
        """Count and name one file or folder that could not be read."""
        logger.warning("%s: could not be read and is skipped", path)
        if self._unread is None:
            self._unread = []
        self._unread.append(path.relative_to(folder).as_posix())
        self._count_unreadable(folder, path)

    def _record_refused(
        self, folder: Path, path: Path, error: RefusedFileError
    ) -> None:
        """Count and name one file that is not what its folder holds."""
        logger.warning("%s: is not indexed: %s", path, error)
        self._skipped[error.reason] = self._skipped.get(error.reason, 0) + 1
        self._record_skip(folder, path, error.reason)

    def _count_unreadable(self, folder: Path, path: Path) -> None:
        """Add ``path`` to the report with the reason ``unreadable``."""
        self._skipped[SkipReason.UNREADABLE] = (
            self._skipped.get(SkipReason.UNREADABLE, 0) + 1
        )
        self._record_skip(folder, path, SkipReason.UNREADABLE)

    def _record_skip(self, folder: Path, path: Path, reason: SkipReason) -> None:
        """Name one skipped file in :attr:`skipped_files`, within the bound."""
        if len(self._skipped_files) >= MAX_REPORTED_SKIPS:
            if reason is not SkipReason.UNREADABLE:
                return
            for index in reversed(range(len(self._skipped_files))):
                if self._skipped_files[index].reason is not SkipReason.UNREADABLE:
                    del self._skipped_files[index]
                    break
            else:
                return
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        self._skipped_files.append(
            SkippedFile(
                path=path.relative_to(folder).as_posix(), size=size, reason=reason
            )
        )

    def handles(self, path: Path) -> bool:
        """Return whether this chunker claims ``path`` by MIME type.

        Resolves ``path`` to a MIME type via :func:`mimetypes.guess_type` and
        returns whether it is in the declared ``mimetypes`` set. A subclass may
        override this to refine matching when MIME detection is ambiguous.
        """
        if path.name.endswith(SIDEMATTER_SUFFIX):
            # Sidematter is metadata of its document, never a document.
            return False
        if not self.mimetypes:
            return False
        guessed = mimetypes.guess_type(str(path))[0]
        return guessed in self.mimetypes

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read ``path`` and yield its chunks. Override in subclasses."""
        raise NotImplementedError
        yield  # pragma: no cover - marks this a generator for typing

    def chunk(self, text: str, source: str) -> list[Chunk]:
        """Return the chunks for one document from text. Override if supported."""
        raise NotImplementedError

    def begin_indexing(self) -> None:
        """Run once before a whole indexing pass. No-op by default."""

    def end_indexing(self) -> None:
        """Run once after a whole indexing pass, even on error. No-op."""

    def begin_folder(self, path: Path) -> None:
        """Run when the walk enters a directory. No-op by default."""

    def end_folder(self, path: Path) -> None:
        """Run when the walk leaves a directory. No-op by default."""

    def begin_file(self, path: Path) -> None:
        """Run before a handled file is chunked. No-op by default."""

    def end_file(self, path: Path) -> None:
        """Run after a handled file is chunked. No-op by default."""

    def _chunk_id(self, source: str, chunk: Chunk) -> str:
        """Return the stable id for ``chunk`` within ``source``.

        The base owns ``source`` assignment; subclasses may override only the
        id *format*. The default is ``{source}:{position}``.
        """
        return f"{source}:{chunk.position}"

    def _textual(self, path: Path) -> bool:
        """Whether ``path`` is read as text, and so subject to the content guards.

        A format with a native chunker, such as PDF, is trusted with its size
        and its bytes: the size cap and the NUL sniff exist for text files that
        a repository walk picks up by suffix.
        """
        return self.rules.textual(path)

    def files(self, folder: Path, recursive: bool = True) -> list[Path]:
        """The files of ``folder`` that this chunker handles, in walk order.

        A handled file is kept only when the walk rules keep it: the
        ``.gitignore`` files of the tree exclude first, silently, then the
        secret and include patterns, the names that start with a dot, the ignore
        patterns, then the size cap and the binary sniff. The skips are counted
        per reason for :attr:`skipped` and named for :attr:`skipped_files`,
        except those of dot names: one cache would fill the list. A folder that
        cannot be listed is reported as unreadable, unless a rule skips it anyway.
        """
        folder = Path(folder)
        missed: list[Path] = []
        entries = list_files(folder, recursive, unread=missed)
        self._walked = (folder, recursive, entries)
        walk = RepositoryWalk(folder, self.rules, entries=entries)
        skipped: dict[SkipReason, int] = {}
        self._skipped = skipped
        self._skipped_files = []
        self._unread = []
        self._unread_ids = []
        for path in missed:
            if path == folder or walk.reason(path, is_dir=True) is None:
                self._record_unread(folder, path)

        def skip(path: Path, reason: SkipReason) -> None:
            skipped[reason] = skipped.get(reason, 0) + 1
            if reason is not SkipReason.HIDDEN:
                self._record_skip(folder, path, reason)

        return walk.select(entries, self.handles, self._textual, skip)

    def chunk_folder(
        self,
        folder: Path,
        recursive: bool = True,
        paths: list[Path] | None = None,
        workers: int = 16,
    ) -> Iterator[Chunk]:
        """Walk ``folder`` and yield chunks for every handled file.

        Files are visited in sorted path order — the same order the indexer used
        before traversal moved here. The folder hooks fire once per directory
        that contains at least one handled file, in first-appearance order;
        ``begin_folder`` precedes the first file of a directory and
        ``end_folder`` follows its last. Each yielded chunk's ``source`` is set
        to the file's path relative to ``folder``, with ``/`` on every system
        (``path.relative_to(folder).as_posix()``),
        and its ``chunk_id`` is re-derived through :meth:`_chunk_id` (default
        ``{source}:{position}``) so ids and sources are owned here and stay
        stable across runs regardless of the placeholder source ``chunk_file``
        used.

        ``paths`` is the handled-file list when the caller already walked the
        folder, so the tree is not listed twice. With ``workers`` above one, a
        file whose owning chunker declares ``parallel_safe`` is read and
        chunked in a worker while the earlier ones are consumed; results are
        still delivered in listing order, and the hooks always run on the
        calling thread. A file whose chunker is not safe is processed inline at
        its turn.

        Raises:
            ExtensionNotAvailableError: a DuckDB extension that the files need is
                missing. Any other error of a file is reported, and the walk goes on.
        """
        folder = Path(folder)
        candidates = self.files(folder, recursive) if paths is None else paths
        # Group handled files by parent directory so each directory's hooks
        # fire exactly once, even when lexical sort order interleaves a
        # subdirectory's files between a parent's (e.g. "a/b/d.md" sorts before
        # "a/c.md"). Directories keep first-appearance order; files keep their
        # sorted order within each directory.
        groups: dict[Path, list[Path]] = {}
        for path in candidates:
            groups.setdefault(path.parent, []).append(path)
        self._files_seen = 0
        overlap = workers > 1 and any(self._parallel(path) for path in candidates)
        if overlap:
            with ThreadPoolExecutor(
                max_workers=workers, thread_name_prefix="duckdb-vectors-chunk"
            ) as pool:
                for parent, paths in groups.items():
                    self.begin_folder(parent)
                    yield from self._overlapped(pool, paths, folder, workers)
                    self.end_folder(parent)
        else:
            for parent, paths in groups.items():
                self.begin_folder(parent)
                for path in paths:
                    self._files_seen += 1
                    self.begin_file(path)
                    if self.stamps is not None:
                        self.stamps[path] = stamp_of(path)
                    source = path.relative_to(folder).as_posix()
                    locator = str(locators.for_path(source))
                    assigned = Assigned.of(path)
                    try:
                        for chunk in self.chunk_file(path):
                            chunk.locator = locator
                            chunk.metadata = assigned.add_to(chunk.metadata)
                            reserve(
                                chunk.metadata,
                                DOCUMENT_KEY,
                                {
                                    "path": Path(source).with_suffix("").as_posix(),
                                    "locator": locator,
                                },
                            )
                            chunk.chunk_id = self._chunk_id(source, chunk)
                            yield chunk
                    except RefusedFileError as error:
                        self._record_refused(folder, path, error)
                    except ExtensionNotAvailableError:
                        raise  # the machine is not ready: the file is not at fault
                    except Exception:
                        # One unreadable file (a corrupt PDF, a vanished file)
                        # must not abort the whole repository walk.
                        self._record_unread(folder, path)
                    else:
                        self._record_damaged(folder, path)
                    self.end_file(path)
                self.end_folder(parent)
        entries = (
            self._walked[2]
            if self._walked is not None and self._walked[:2] == (folder, recursive)
            else None
        )
        for orphan in orphans(folder, recursive, entries=entries):
            logger.warning(
                "%s: sidematter has no document; was the document moved?", orphan
            )

    def chunk_files(self, folder: Path, paths: list[Path]) -> Iterator[Chunk]:
        """Yield the chunks of ``paths``, as a walk of ``folder`` would.

        The folder is not listed: the caller knows that the walk keeps these
        files. What could not be read is reported as after a walk.
        """
        folder = Path(folder)
        self._files_seen = 0
        self._skipped, self._skipped_files = {}, []
        self._unread, self._unread_ids = [], []
        for path in paths:
            owner = self.owner(path)
            if owner is not None:
                yield from self._deliver(path, owner, None, folder)

    def _parallel(self, path: Path) -> bool:
        """Whether ``path`` can be read and chunked concurrently."""
        owner = self.owner(path)
        return owner is not None and owner.parallel_safe

    def _overlapped(
        self,
        pool: ThreadPoolExecutor,
        paths: list[Path],
        folder: Path,
        workers: int,
    ) -> Iterator[Chunk]:
        """Read ``paths`` ahead in ``pool`` and deliver their chunks in order."""
        window: deque[tuple[Path, FilesystemChunker, Future[list[Chunk]]]] = deque()
        remaining = iter(paths)
        pending: Path | None = next(remaining, None)
        while pending is not None or window:
            while pending is not None and len(window) < workers:
                owner = self.owner(pending)
                if owner is None:
                    pending = next(remaining, None)
                    continue
                if not owner.parallel_safe:
                    break
                window.append(
                    (pending, owner, pool.submit(_read, owner, pending, self.stamps))
                )
                pending = next(remaining, None)
            if window:
                path, owner, future = window.popleft()
                yield from self._deliver(path, owner, future, folder)
                continue
            if pending is None:  # pragma: no cover - the loop condition excludes it
                break
            owner = self.owner(pending)
            if owner is not None:
                yield from self._deliver(pending, owner, None, folder)
            pending = next(remaining, None)

    def _deliver(
        self,
        path: Path,
        owner: "FilesystemChunker",
        future: Future[list[Chunk]] | None,
        folder: Path,
    ) -> Iterator[Chunk]:
        """Yield one file's chunks, applying the hooks on the calling thread."""
        self._files_seen += 1
        self.begin_file(path)
        try:
            chunks = (
                _read(owner, path, self.stamps) if future is None else future.result()
            )
        except RefusedFileError as error:
            self._record_refused(folder, path, error)
        except ExtensionNotAvailableError:
            raise  # the machine is not ready: the file is not at fault
        except Exception:
            self._record_unread(folder, path)
        else:
            self._record_damaged(folder, path)
            source = path.relative_to(folder).as_posix()
            locator = str(locators.for_path(source))
            assigned = Assigned.of(path)
            for chunk in chunks:
                chunk.locator = locator
                chunk.metadata = assigned.add_to(chunk.metadata)
                reserve(
                    chunk.metadata,
                    DOCUMENT_KEY,
                    {
                        "path": Path(source).with_suffix("").as_posix(),
                        "locator": locator,
                    },
                )
                chunk.chunk_id = owner._chunk_id(source, chunk)
                yield chunk
        finally:
            self.end_file(path)
