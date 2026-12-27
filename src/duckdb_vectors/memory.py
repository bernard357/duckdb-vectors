"""The memory of an agent: notes that it writes, corrects and finds.

The files are the truth, and the database is their index. A call checks
everything first, under the lock of the writers, then writes the files, then the
rows. Nothing here generates text, and nothing outside the memory folder changes,
except the database and the work folder.

The owner of the knowledge base allows writing with ``memory.write``. The class
checks it, so that every surface obeys the same rule.
"""

import contextlib
import datetime
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from duckdb_vectors import locator as locators
from duckdb_vectors.annotation.documents import split_front_matter
from duckdb_vectors.chunkers.notes import NoteChunker
from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.config import resolve_setting
from duckdb_vectors.edits import LabelError, read_text, replace_file
from duckdb_vectors.filters import closest
from duckdb_vectors.indexer import MEMORY_LOCK, index_files
from duckdb_vectors.indexing import RepositoryWalk, list_files
from duckdb_vectors.locks import LockBusyError, file_lock
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.notes import (
    Author,
    InvalidNoteError,
    NewNote,
    Note,
    NoteLinks,
    ReadNote,
    Status,
    attribute_problems,
    clean_attributes,
    cleaned,
    is_note,
    new_id,
    note_from_metadata,
    note_text,
    plain,
    read_note,
    with_attributes,
)
from duckdb_vectors.store import VectorStore

MAX_NOTES = 20

Refusal = Literal[
    "no-memory",
    "read-only",
    "outside",
    "ignored",
    "invalid",
    "unknown-note",
    "conflict",
    "ambiguous",
    "loop",
    "busy",
]

_ID_VALUE = re.compile(r"\bid[\"']?:\s*[\"']?([a-z0-9-]+)")


class MemoryRefusedError(ValueError):
    """A call that the memory refuses, with nothing written.

    ``code`` is for programs, and the message says what to do. ``current`` is the
    note as it is now, for a ``conflict``.
    """

    def __init__(self, code: Refusal, message: str, current: Note | None = None):
        self.code = code
        self.current = current
        super().__init__(message)


class Written(BaseModel):
    """What happened to one note of a call.

    ``outcome`` is ``exists`` when an active note has the same text already, and
    ``planned`` in a trial. A note that is not ``searchable`` is in its files:
    ``reason`` says why, and the next indexing includes it.
    """

    note: Note
    outcome: Literal["written", "corrected", "exists", "planned"]
    searchable: bool
    reason: str = ""


class _Shelf:
    """The Markdown files of the memory, read without parsing their YAML.

    It is read again at each call: people change, move and add files.
    """

    def __init__(self, folder: Path) -> None:
        chunker = NoteChunker(folder)
        self.texts: dict[Path, str] = {}
        self.ids: dict[str, list[Path]] = {}
        for path in list_files(folder):
            if not chunker.handles(path):
                continue
            try:
                content = path.read_bytes().decode("utf-8-sig")
            except (OSError, UnicodeDecodeError):
                continue  # Not a note: indexing and doctor report it.
            content = content.replace("\r\n", "\n").replace("\r", "\n")
            front, body = split_front_matter(content)
            self.texts[path] = plain(body)
            for name in set(_ID_VALUE.findall(front)):
                self.ids.setdefault(name, []).append(path)

    def names(self) -> set[str]:
        """Every id that a new note cannot take."""
        return {*self.ids, *(path.stem for path in self.texts)}

    def notes(self, note_id: str) -> list[tuple[Path, ReadNote]]:
        """The files whose note has the id ``note_id``."""
        found = []
        for path in self.ids.get(note_id, ()):
            with contextlib.suppress(InvalidNoteError, OSError):
                read = read_note(path)
                if read.note.id == note_id:
                    found.append((path, read))
        return found


class _Change(BaseModel):
    """A file to write, and its content before, for a failure."""

    path: Path
    text: str
    new: bool = False


def _require_inside(path: Path) -> None:
    """Refuse a path that a link leads elsewhere."""
    if path.resolve() != path:
        raise MemoryRefusedError(
            "outside",
            f"{path} leads to {path.resolve()}: the memory writes only in its own "
            "folder, without symbolic links",
        )


def memory_place(manifest: Manifest) -> tuple[Path, Path]:
    """The pages and the memory folder of a knowledge base.

    Raises:
        MemoryRefusedError: ``no-memory``, ``outside`` when a link leads the folder
            elsewhere, or ``ignored`` when the walk skips it: its notes would never
            be found.
    """
    if manifest.memory is None:
        raise MemoryRefusedError(
            "no-memory",
            "this knowledge base has no memory: its owner can add a section `memory` "
            "to the manifest",
        )
    pages = Path(resolve_setting("pages", None, manifest).value).resolve()
    folder = pages / manifest.memory.folder
    _require_inside(folder)
    above = [folder, *folder.parents]
    walk = RepositoryWalk(
        pages,
        manifest.indexing.rules(),
        entries=[p / ".gitignore" for p in above[: above.index(pages) + 1]],
    )
    reason = walk.reason(folder / "2026" / "20260101-note.md")
    if reason is not None or not manifest.recursive:
        why = (
            f"indexing skips it ({reason.value})"
            if reason is not None
            else "`recursive` is off in the manifest"
        )
        raise MemoryRefusedError(
            "ignored",
            f"the notes of {folder} would not be found: {why}. Change this rule, or "
            "`memory.folder`",
        )
    return pages, folder


class Memory:
    """The notes of a knowledge base whose manifest has a ``memory`` section.

    Raises:
        MemoryRefusedError: there is no memory, or its folder leads out of the
            pages or is not indexed.
    """

    def __init__(self, store: VectorStore, manifest: Manifest) -> None:
        self._pages, self._folder = memory_place(manifest)
        assert manifest.memory is not None
        self._store = store
        self._write = manifest.memory.write
        work = Path(resolve_setting("work", None, manifest).value)
        self._lock_path = work / MEMORY_LOCK

    # What is allowed

    def _require_write(self) -> None:
        if not self._write:
            raise MemoryRefusedError(
                "read-only",
                "writing notes is off: the owner of the knowledge base can set "
                "`memory.write: true` in the manifest",
            )

    @contextlib.contextmanager
    def _writing(self) -> Iterator[_Shelf]:
        """Hold the lock of the writers, with the files as they are."""
        lock = file_lock(self._lock_path, self._store.settings.lock_timeout)
        # Another process may hold the database, and wait for this lock.
        self._store.release()
        try:
            lock.__enter__()
        except LockBusyError as error:
            raise MemoryRefusedError(
                "busy", f"another writer is at work, nothing is written: {error}"
            ) from error
        with contextlib.ExitStack() as held:
            held.push(lock.__exit__)
            yield _Shelf(self._folder)

    # Finding a note by its id

    def _locator(self, path: Path) -> str:
        return str(locators.for_path(path.relative_to(self._pages).as_posix()))

    def _find(self, shelf: _Shelf, note_id: str) -> tuple[Path, ReadNote]:
        found = shelf.notes(note_id)
        if not found:
            near = (
                f"; the closest ids are {closest(note_id, shelf.ids)}"
                if shelf.ids
                else ""
            )
            raise MemoryRefusedError(
                "unknown-note", f"no note has the id {note_id!r}{near}"
            )
        if len(found) > 1:
            files = " and ".join(self._locator(path) for path, _ in found)
            raise MemoryRefusedError(
                "ambiguous",
                f"the id {note_id!r} is in {files}: a person must give another id "
                "to one of them",
            )
        path, read = found[0]
        read.note.locator = self._locator(path)
        return path, read

    def get(self, id: str) -> Note:
        """The note ``id``, as its files are now.

        Raises:
            MemoryRefusedError: ``unknown-note`` or ``ambiguous``.
        """
        return self._find(_Shelf(self._folder), id)[1].note

    # Writing

    def write(
        self, notes: Sequence[NewNote], by: Author = "agent", dry_run: bool = False
    ) -> list[Written]:
        """Write 1 to 20 notes, all or nothing, and make them searchable.

        A note whose text is that of an active note is not written again. A link
        points to a note that exists before the call, and ``supersedes`` marks
        its target as superseded. ``dry_run`` checks the call and changes nothing.

        Raises:
            MemoryRefusedError: nothing is written.
            OSError: a file could not be written, and the others are restored.
        """
        self._require_write()
        ready = self._checked(notes)
        with self._writing() as shelf:
            now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
            taken = shelf.names()
            results: list[Written] = []
            changes: list[_Change] = []
            replaced: dict[str, tuple[Path, ReadNote]] = {}
            for note in ready:
                first = self._same_text(shelf, note.text) or next(
                    (r.note for r in results if r.note.text == note.text), None
                )
                if first is not None:
                    results.append(
                        Written(note=first, outcome="exists", searchable=True)
                    )
                    continue
                for target in note.links.targets():
                    found = self._find(shelf, target)
                    if target in note.links.supersedes:
                        replaced[target] = found
                planned, files = self._new_files(note, now, by, taken)
                taken.add(planned.id)
                changes += files
                outcome: Literal["planned", "written"] = (
                    "planned" if dry_run else "written"
                )
                results.append(
                    Written(note=planned, outcome=outcome, searchable=not dry_run)
                )
            for path, read in replaced.values():
                changes += self._superseded(path, read, now, by)
            if dry_run:
                return results
            return self._apply(changes, results)

    def _checked(self, notes: Sequence[NewNote]) -> list[NewNote]:
        if not 1 <= len(notes) <= MAX_NOTES:
            raise MemoryRefusedError(
                "invalid", f"give 1 to {MAX_NOTES} notes, not {len(notes)}"
            )
        ready, problems = [], []
        for number, note in enumerate(notes, start=1):
            fixed, found = cleaned(note)
            ready.append(fixed)
            problems += [f"note {number}: {problem}" for problem in found]
        if problems:
            raise MemoryRefusedError("invalid", "\n".join(problems))
        return ready

    def _same_text(self, shelf: _Shelf, text: str) -> Note | None:
        """The active note that has exactly ``text``, or ``None``."""
        for path, held in shelf.texts.items():
            if held != text:
                continue
            with contextlib.suppress(InvalidNoteError, OSError):
                note = read_note(path, self._locator(path)).note
                if note.status == "active":
                    return note
        return None

    def _new_files(
        self, note: NewNote, now: datetime.datetime, by: Author, taken: set[str]
    ) -> tuple[Note, list[_Change]]:
        """A new note with its id, and its two files, the sidematter first.

        A sidematter file alone is ignored by indexing, so that a crash between
        both leaves no half note.
        """
        year = self._folder / f"{now:%Y}"
        _require_inside(year)
        note_id = new_id(now, note.title, taken)
        path = year / f"{note_id}.md"
        while path.exists() or sidematter_path(path).exists():
            taken.add(note_id)
            note_id = new_id(now, note.title, taken)
            path = year / f"{note_id}.md"
        stored = Note(
            **note.model_dump(),
            id=note_id,
            created=now,
            status="active",
            revision=1,
            updated=now,
            updated_by=by,
            locator=self._locator(path),
        )
        side = _Change(
            path=sidematter_path(path), text=with_attributes("", stored), new=True
        )
        return stored, [side, _Change(path=path, text=note_text(stored), new=True)]

    def _superseded(
        self, path: Path, read: ReadNote, now: datetime.datetime, by: Author
    ) -> list[_Change]:
        """The change that marks a note as superseded, if it is not already."""
        if read.note.status == "superseded":
            return []
        return [self._corrected(path, read, {"status": "superseded"}, now, by)]

    def _corrected(
        self,
        path: Path,
        read: ReadNote,
        update: dict[str, Any],
        now: datetime.datetime,
        by: Author,
    ) -> _Change:
        """The new sidematter file of a note.

        Raises:
            MemoryRefusedError: a person put one of the values in the note itself,
                or the layout of the file does not allow a safe change.
        """
        stuck = read.fixed & {*update, "revision", "updated", "updated_by"}
        if stuck:
            names = ", ".join(f"memory.{name}" for name in sorted(stuck))
            raise MemoryRefusedError(
                "invalid",
                f"{read.note.id}: {names} is in the note itself, which never "
                f"changes: a person must move it to {sidematter_path(path).name}",
            )
        side = sidematter_path(path)
        _require_inside(path)
        _require_inside(side)
        update = {**update, "revision": read.note.revision + 1}
        update |= {"updated": now, "updated_by": by}
        note = read.note.model_copy(update=update)
        try:
            return _Change(path=side, text=with_attributes(read_text(side), note))
        except (LabelError, UnicodeDecodeError) as error:
            raise MemoryRefusedError(
                "invalid", f"{side.name} cannot be changed: {error}"
            ) from error

    def _apply(self, changes: list[_Change], results: list[Written]) -> list[Written]:
        """Write every file or none, then the rows of the notes."""
        done: list[tuple[Path, bytes | None]] = []
        try:
            for change in changes:
                path = change.path
                path.parent.mkdir(parents=True, exist_ok=True)
                if change.new and path.exists():
                    raise FileExistsError(f"{path} was created meanwhile")
                done.append((path, None if change.new else path.read_bytes()))
                replace_file(path, change.text)
        except BaseException:
            for path, before in reversed(done):
                with contextlib.suppress(OSError):
                    if before is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_bytes(before)
            raise
        paths = {_note_path(change.path) for change in changes}
        paths |= {self._pages / locators.path_of(r.note.locator) for r in results}
        reason = self._index(sorted(paths))
        for result in results:
            path = self._pages / locators.path_of(result.note.locator)
            result.note = read_note(path, result.note.locator).note
            result.searchable = not reason
            result.reason = reason
        return results

    def _index(self, paths: list[Path]) -> str:
        """Index the notes ``paths``; why they are not searchable, or nothing."""
        try:
            chunker = NoteChunker(self._folder)
            report = index_files(self._store, self._pages, paths, chunker)
        except Exception as error:  # noqa: BLE001 - the notes are written already
            return (
                f"the note is kept, and the next indexing will find it: "
                f"{type(error).__name__}: {error}"
            )
        if report.skipped:
            return f"the note could not be read again: {report.skipped}"
        return ""

    # Correcting

    def correct(
        self,
        id: str,
        version: str,
        *,
        keywords: list[str] | None = None,
        tags: list[str] | None = None,
        context: str | None = None,
        status: Status | None = None,
        links: NoteLinks | None = None,
        by: Author = "agent",
        dry_run: bool = False,
    ) -> Written:
        """Correct the attributes, the status or the links of a note.

        ``version`` is that of the copy the correction is based on. What is not
        given stays, and ``links`` replaces every link. The text, the title and
        the dates never change: a fact that changed needs a new note, which
        supersedes this one.

        Raises:
            MemoryRefusedError: nothing is written. For a ``conflict``,
                ``current`` is the note to start again from.
            OSError: a file could not be written, and the others are restored.
        """
        self._require_write()
        given = {
            "keywords": keywords,
            "tags": tags,
            "context": context,
            "status": status,
            "links": links,
        }
        update = clean_attributes({k: v for k, v in given.items() if v is not None})
        problems = attribute_problems(
            update.get("keywords"), update.get("tags"), update.get("context")
        )
        if problems:
            raise MemoryRefusedError("invalid", "\n".join(problems))
        with self._writing() as shelf:
            path, read = self._find(shelf, id)
            note = read.note
            if version != note.version:
                raise MemoryRefusedError(
                    "conflict",
                    f"{id} has changed since the version {version}: start again from "
                    f"the current one, {note.version}",
                    current=note,
                )
            now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
            changes = []
            if links is not None:
                changes = self._relinked(shelf, note, links, now, by)
            update = {k: v for k, v in update.items() if v != getattr(note, k)}
            if update:
                # The target first: a crash leaves no active pair unseen.
                changes.append(self._corrected(path, read, update, now, by))
            result = Written(
                note=note.model_copy(update=update),
                outcome="planned" if dry_run else "corrected",
                searchable=not dry_run,
            )
            if dry_run:
                return result
            return self._apply(changes, [result])[0]

    def _relinked(
        self,
        shelf: _Shelf,
        note: Note,
        links: NoteLinks,
        now: datetime.datetime,
        by: Author,
    ) -> list[_Change]:
        """Check the new links of a note, and mark what it supersedes."""
        known = set(note.links.targets())
        changes: list[_Change] = []
        for target in links.targets():
            if target == note.id:
                raise MemoryRefusedError("loop", f"{note.id} cannot link to itself")
            replaces = target in links.supersedes
            if target in known and not replaces:
                continue
            path, read = self._find(shelf, target)
            if replaces:
                self._require_no_loop(shelf, note.id, read.note)
                changes += self._superseded(path, read, now, by)
        return changes

    def _require_no_loop(self, shelf: _Shelf, start: str, target: Note) -> None:
        """Refuse a chain of ``supersedes`` that comes back to ``start``."""
        seen: set[str] = set()
        ahead = [target]
        while ahead:
            note = ahead.pop()
            if start in note.links.supersedes:
                raise MemoryRefusedError(
                    "loop",
                    f"{start} cannot supersede {target.id}, which supersedes it "
                    "already, directly or through other notes",
                )
            for name in set(note.links.supersedes) - seen:
                seen.add(name)
                ahead += [read.note for _, read in shelf.notes(name)]

    # Searching

    def search(
        self,
        query: str,
        top_k: int | None = None,
        status: Status | None = "active",
        filter: dict[str, Any] | None = None,
    ) -> list[tuple[Note, float]]:
        """The notes that answer ``query``, the best first, with their score.

        It is the search of the store, limited to the notes. ``status=None``
        gives all of them, and so does a ``filter`` that has ``memory.status``
        for the statuses that it names. Links are not followed.
        """
        wanted: dict[str, Any] = {"memory.id": {"exists": True}}
        if status is not None:
            wanted["memory.status"] = status
        prefix = self._locator(self._folder / "x").removesuffix("x")
        hits = self._store.query(query, top_k, {**wanted, **(filter or {})})
        return [
            (
                note_from_metadata(
                    hit.chunk.text,
                    hit.chunk.title,
                    hit.chunk.metadata,
                    hit.chunk.locator,
                ),
                hit.score,
            )
            for hit in hits
            if hit.chunk.locator.startswith(prefix) and is_note(hit.chunk.metadata)
        ]


def _note_path(path: Path) -> Path:
    """The note of a file of the memory, which is itself or its sidematter."""
    suffix = sidematter_path(Path("x")).name[1:]
    return path.with_name(path.name.removesuffix(suffix))
