"""Tell which files changed since the folder was indexed.

A full run of :func:`~duckdb_vectors.index_folder` ends with a record of the
files that it read: their size, their date and the hash of their bytes, and the
same for the sidematter file of each. :func:`compare` reads the folder again
under the same rules. Sizes and dates are compared first, so a file is read only
when they differ, and a file that was put back as it was did not change.

The hash of a file is taken just before the file is chunked. A file that changes
between both is then reported as modified, although its last text is indexed:
the next run corrects it, and nothing is missed.
"""

import datetime
import os
from collections.abc import Iterable, Mapping
from hashlib import file_digest
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, ValidationError

from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.indexing import WalkRules

if TYPE_CHECKING:
    from duckdb_vectors.store import VectorStore

RECORD_KEY = "indexed_files"
RECORD_VERSION = 1

# The size, the date in nanoseconds and the hash of a file.
type Stamp = tuple[int, int, str]


class FileRecord(BaseModel):
    """A file as it was indexed; ``None`` is a file that could not be read."""

    file: Stamp | None = None
    sidematter: Stamp | None = None


class Record(BaseModel):
    """The files of the last full run, and when the index last changed."""

    version: int = RECORD_VERSION
    folder: str
    recursive: bool = True
    indexed_at: str
    changed_at: str
    files: dict[str, FileRecord] = {}
    unread: list[str] = []


class Changes(BaseModel):
    """What differs between a folder and its index, by path in the folder.

    ``relabelled`` documents have another sidematter, and the same text. Without
    ``checked``, nothing was compared, and ``reason`` says why.
    """

    checked: bool = True
    reason: str = ""
    folder: str = ""
    files: int = 0
    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []
    relabelled: list[str] = []
    unreadable: list[str] = []

    @property
    def any(self) -> bool:
        """Whether the index is late."""
        return bool(self.added or self.modified or self.deleted or self.relabelled)


class _State(Protocol):
    def read_state(self, key: str) -> str | None: ...


def _stamp(path: Path) -> Stamp | None:
    """What ``path`` holds now, or ``None`` when it cannot be read."""
    try:
        with path.open("rb") as stream:
            found = os.fstat(stream.fileno())
            digest = file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None
    return found.st_size, found.st_mtime_ns, digest


def stamp_of(document: Path) -> FileRecord:
    """The state of a document and of its sidematter."""
    return FileRecord(
        file=_stamp(document), sidematter=_stamp(sidematter_path(document))
    )


def _same(path: Path, before: Stamp | None) -> bool:
    """Whether ``path`` still holds what it held."""
    try:
        found = path.stat()
    except OSError:
        return before is None
    if before is None:
        # Unreadable then: it changed when it can be read now.
        return _stamp(path) is None
    if (found.st_size, found.st_mtime_ns) == before[:2]:
        return True
    if found.st_size != before[0]:
        return False
    now = _stamp(path)
    return now is not None and now[2] == before[2]


def read_record(store: _State) -> Record | None:
    """The record of the last full run, or ``None`` without a usable one."""
    raw = store.read_state(RECORD_KEY)
    if not raw:
        return None
    try:
        record = Record.model_validate_json(raw)
    except ValidationError:
        return None
    return record if record.version == RECORD_VERSION else None


def _write(store: "VectorStore", record: Record) -> None:
    store.write_state(RECORD_KEY, record.model_dump_json())


def save_record(
    store: "VectorStore",
    folder: Path,
    stamps: Mapping[Path, FileRecord],
    unread: Iterable[str],
    recursive: bool,
    changed: bool,
) -> None:
    """Keep what a full run read, on a writable store."""
    now = datetime.datetime.now(datetime.UTC).isoformat()
    before = read_record(store)
    _write(
        store,
        Record(
            folder=str(folder.resolve()),
            recursive=recursive,
            indexed_at=now,
            changed_at=now if changed or before is None else before.changed_at,
            files={
                path.relative_to(folder).as_posix(): stamp
                for path, stamp in sorted(stamps.items())
            },
            unread=sorted(unread),
        ),
    )


def update_files(
    store: "VectorStore", folder: Path, stamps: Mapping[Path, FileRecord]
) -> None:
    """Change the lines of some files, when there is a record of ``folder``."""
    record = read_record(store)
    if record is None or record.folder != str(folder.resolve()) or not stamps:
        return
    for path, stamp in stamps.items():
        record.files[path.relative_to(folder).as_posix()] = stamp
    record.changed_at = datetime.datetime.now(datetime.UTC).isoformat()
    _write(store, record)


def compare(
    record: Record | None,
    folder: Path | None = None,
    chunker=None,
    rules: WalkRules | None = None,
    recursive: bool | None = None,
    exclude: Iterable[Path] = (),
) -> Changes:
    """What changed in ``folder``, by default the one of ``record``.

    ``chunker``, ``rules``, ``recursive`` and ``exclude`` are those of
    :func:`~duckdb_vectors.index_folder`: a file that it leaves out is not a
    change. Nothing is written.
    """
    from duckdb_vectors.chunkers.registry import resolve_chunker

    if folder is None and record is not None:
        folder = Path(record.folder)
    if folder is None:
        return Changes(checked=False, reason="the folder of the documents is unknown")
    if not folder.is_dir():
        return Changes(
            checked=False, folder=str(folder), reason=f"the folder {folder} is not here"
        )
    chunker = chunker or resolve_chunker("composite")
    if rules is not None:
        chunker.configure(rules)
    if recursive is None:
        recursive = record.recursive if record is not None else True
    skipped = [item.resolve() for item in exclude]
    found = {
        path.relative_to(folder).as_posix(): path
        for path in chunker.files(folder, recursive)
        if not skipped or not _under(path.resolve(), skipped)
    }
    if record is None:
        return Changes(
            checked=False,
            folder=str(folder),
            files=len(found),
            added=sorted(found),
            reason="the index has no record of its files: run index once to compare "
            "them",
        )
    changes = differences(record, found)
    changes.folder = str(folder)
    return changes


def differences(record: Record, found: Mapping[str, Path]) -> Changes:
    """What changed between ``record`` and the files ``found``, by name."""
    changes = Changes(files=len(found))
    changes.unreadable = [name for name in record.unread if name in found]
    for name, path in found.items():
        before = record.files.get(name)
        if before is None:
            changes.added.append(name)
        elif not _same(path, before.file):
            changes.modified.append(name)
        elif not _same(sidematter_path(path), before.sidematter):
            changes.relabelled.append(name)
    changes.deleted = [name for name in record.files if name not in found]
    return changes


def _under(path: Path, skipped: list[Path]) -> bool:
    return any(path == item or item in path.parents for item in skipped)
