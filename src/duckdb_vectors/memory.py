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
import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from duckdb_vectors import catalog
from duckdb_vectors import locator as locators
from duckdb_vectors.annotation.documents import split_front_matter
from duckdb_vectors.chunkers.notes import NoteChunker
from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.config import resolve_setting
from duckdb_vectors.edits import LabelError, read_text, replace_file
from duckdb_vectors.filters import closest, compile_filters
from duckdb_vectors.indexer import MEMORY_LOCK, index_files
from duckdb_vectors.indexing import RepositoryWalk, list_files
from duckdb_vectors.locks import LockBusyError, file_lock
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.memory_review import (
    CHECKS,
    Check,
    ReviewItem,
    close_tags,
    contradiction_items,
    duplicate_items,
    file_items,
    link_items,
    probable_duplicate,
    read_files,
    source_items,
    sources_of,
    tag_items,
    unit,
)
from duckdb_vectors.models import Chunk
from duckdb_vectors.notes import (
    LINK_TYPES,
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
    note_metadata,
    note_text,
    plain,
    read_note,
    with_attributes,
)
from duckdb_vectors.store import VectorStore

MAX_NOTES = 20
MAX_CLOSE = 5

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


def names_status(filter: Mapping[str, Any] | None) -> bool:
    """Whether ``filter`` chooses the status of notes itself."""
    return any(name.removeprefix("$.") == "memory.status" for name in filter or ())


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


class Correction(BaseModel):
    """What to change in one note. An empty value changes nothing.

    ``version`` is that of the copy that was read. ``link`` adds links, and
    ``unlink`` takes ids out of every type of link. An id and its version alone
    confirm a note whose document changed.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    version: str
    keywords: list[str] = []
    tags: list[str] = []
    context: str = ""
    status: Status | None = None
    link: NoteLinks = NoteLinks()
    unlink: list[str] = []


class Corrected(BaseModel):
    """What happened to one correction of a call.

    After a ``conflict``, the note is as another writer left it: ``note`` is the
    one to start again from.
    """

    note: Note
    outcome: Literal["corrected", "unchanged", "planned", "conflict"]
    searchable: bool
    reason: str = ""


class CloseNote(BaseModel):
    """A note that resembles another one, to correct, link or supersede.

    ``similarity`` compares the close notes of one answer, and no more.
    """

    id: str
    title: str
    context: str
    status: Status
    version: str
    similarity: float
    probable_duplicate: bool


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


class _Asked(BaseModel):
    """One correction in its checked form; ``links`` replaces all the links."""

    id: str
    version: str
    values: dict[str, Any]
    links: NoteLinks | None = None
    link: NoteLinks = NoteLinks()
    unlink: list[str] = []


class _Held(BaseModel):
    """A note that a call corrects, with what changes in it."""

    path: Path
    read: ReadNote
    update: dict[str, Any] = {}

    @property
    def links(self) -> NoteLinks:
        return self.update.get("links", self.read.note.links)

    def set(self, name: str, value: Any) -> None:
        """Change an attribute, unless it has this value already."""
        if value == getattr(self.read.note, name):
            self.update.pop(name, None)
        else:
            self.update[name] = value


def _require_count(name: str, items: Sequence[Any]) -> None:
    if not 1 <= len(items) <= MAX_NOTES:
        raise MemoryRefusedError(
            "invalid", f"give 1 to {MAX_NOTES} {name}, not {len(items)}"
        )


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
        _require_count("notes", notes)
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
            sources=sources_of(self._pages, note.origin),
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

    def _apply[R: (Written, Corrected)](
        self, changes: list[_Change], results: list[R]
    ) -> list[R]:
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
        given = {
            "keywords": keywords,
            "tags": tags,
            "context": context,
            "status": status,
        }
        values = {name: value for name, value in given.items() if value is not None}
        asked = _Asked(id=id, version=version, values=values, links=links)
        [result] = self._correct([asked], by, dry_run)
        note = result.note
        if result.outcome == "conflict":
            raise MemoryRefusedError(
                "conflict",
                f"{id} has changed since the version {version}: start again from "
                f"the current one, {note.version}",
                current=note,
            )
        return Written(
            note=note,
            outcome="planned" if dry_run else "corrected",
            searchable=result.searchable,
            reason=result.reason,
        )

    def correct_many(
        self,
        changes: Sequence[Correction],
        by: Author = "agent",
        dry_run: bool = False,
    ) -> list[Corrected]:
        """Correct 1 to 20 notes, with the rules of :meth:`correct`.

        A wrong correction refuses the whole call. A note that changed since the
        version given is left aside, as a ``conflict``, and the others are
        corrected. Each correction also renews the hash of the documents that the
        note comes from.

        Raises:
            MemoryRefusedError: nothing is written.
            OSError: a file could not be written, and the others are restored.
        """
        asked = []
        for change in changes:
            values = change.model_dump(include={"keywords", "tags", "context"})
            values = {name: value for name, value in values.items() if value}
            if change.status is not None:
                values["status"] = change.status
            asked.append(
                _Asked(
                    id=change.id,
                    version=change.version,
                    values=values,
                    link=change.link,
                    unlink=change.unlink,
                )
            )
        return self._correct(asked, by, dry_run)

    def _correct(
        self, changes: list[_Asked], by: Author, dry_run: bool
    ) -> list[Corrected]:
        """Correct the notes in memory, then write each file once."""
        self._require_write()
        self._require_well_formed(changes)
        with self._writing() as shelf:
            held: dict[str, _Held] = {}

            def hold(note_id: str) -> _Held:
                if note_id not in held:
                    path, read = self._find(shelf, note_id)
                    held[note_id] = _Held(path=path, read=read)
                return held[note_id]

            current = [
                hold(change.id).read.note.version == change.version
                for change in changes
            ]
            kept = [c for c, fresh in zip(changes, current, strict=True) if fresh]
            for change in kept:
                item = hold(change.id)
                for name, value in change.values.items():
                    item.set(name, value)
                if "sources" not in item.read.fixed:
                    item.set("sources", sources_of(self._pages, item.read.note.origin))
                item.set("links", self._relinked(item.read.note, change, hold))
            replaced = self._replaced(shelf, kept, held, hold)
            now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
            # The replaced notes first: a crash leaves no active pair unseen.
            order = sorted(held, key=lambda note_id: note_id not in replaced)
            files = [
                self._corrected(item.path, item.read, item.update, now, by)
                for item in (held[note_id] for note_id in order)
                if item.update
            ]
            results = []
            for change, fresh in zip(changes, current, strict=True):
                item = held[change.id]
                outcome: Literal["corrected", "unchanged", "planned", "conflict"]
                if not fresh:
                    outcome = "conflict"
                elif not item.update:
                    outcome = "unchanged"
                else:
                    outcome = "planned" if dry_run else "corrected"
                note = item.read.note
                if fresh:
                    note = note.model_copy(update=item.update)
                results.append(
                    Corrected(note=note, outcome=outcome, searchable=not dry_run)
                )
            if dry_run or not any(current):
                return results
            return self._apply(files, results)

    def _require_well_formed(self, changes: list[_Asked]) -> None:
        """Clean the values of ``changes``, or refuse them with every problem."""
        _require_count("corrections", changes)
        problems = []
        seen: set[str] = set()
        for number, change in enumerate(changes, start=1):
            change.values = clean_attributes(change.values)
            found = attribute_problems(
                *(change.values.get(name) for name in ("keywords", "tags", "context"))
            )
            if change.id in seen:
                found.append(f"{change.id} is corrected twice; give one correction")
            seen.add(change.id)
            before = f"note {number}: " if len(changes) > 1 else ""
            problems += [before + problem for problem in found]
        if problems:
            raise MemoryRefusedError("invalid", "\n".join(problems))

    def _relinked(
        self, note: Note, change: _Asked, hold: Callable[[str], _Held]
    ) -> NoteLinks:
        """The links of ``note`` after ``change``, whose new targets exist."""
        before = note.links.mapping()
        known = note.links.targets()
        if change.links is not None:
            links = change.links
        else:
            strangers = [name for name in change.unlink if name not in known]
            if strangers:
                raise MemoryRefusedError(
                    "invalid",
                    f"{note.id} is not linked to {', '.join(strangers)}; its links "
                    f"are {', '.join(known) or 'none'}",
                )
            links = NoteLinks()
            for name in LINK_TYPES:
                left = [i for i in before.get(name, []) if i not in change.unlink]
                added = getattr(change.link, name)
                setattr(links, name, list(dict.fromkeys([*left, *added])))
        for target in links.targets():
            if target == note.id:
                raise MemoryRefusedError("loop", f"{note.id} cannot link to itself")
            if target not in known:
                hold(target)
        return links

    def _replaced(
        self,
        shelf: _Shelf,
        changes: list[_Asked],
        held: dict[str, _Held],
        hold: Callable[[str], _Held],
    ) -> set[str]:
        """Mark what ``changes`` supersede, and return the ids."""
        given = {change.id: change.values.get("status") for change in changes}
        replaced: set[str] = set()
        for change in changes:
            for target in (change.links or change.link).supersedes:
                item = hold(target)
                self._require_no_loop(shelf, held, change.id, target)
                if given.get(target) not in (None, "superseded"):
                    raise MemoryRefusedError(
                        "invalid",
                        f"{target} cannot become {given[target]}: it is superseded in "
                        f"the same call by {change.id}",
                    )
                item.set("status", "superseded")
                replaced.add(target)
        return replaced

    def _require_no_loop(
        self, shelf: _Shelf, held: dict[str, _Held], start: str, target: str
    ) -> None:
        """Refuse a chain of ``supersedes`` that comes back to ``start``."""
        seen = {target}
        ahead = [target]
        while ahead:
            name = ahead.pop()
            if name in held:
                links = [held[name].links]
            else:
                links = [read.note.links for _, read in shelf.notes(name)]
            following = {i for link in links for i in link.supersedes}
            if start in following:
                raise MemoryRefusedError(
                    "loop",
                    f"{start} cannot supersede {target}, which supersedes it "
                    "already, directly or through other notes",
                )
            ahead += following - seen
            seen |= following

    # Comparing

    def _compared(self) -> tuple[list[Note], list[Any]]:
        """Every note of the index, with its vector."""
        columns = self._store._con.execute(
            "SELECT text, title, metadata, locator, embedding FROM chunks "
            "WHERE starts_with(locator, ?) ORDER BY chunk_id",
            [self._prefix],
        ).fetchnumpy()
        names = ("text", "title", "metadata", "locator", "embedding")
        held: list[Note] = []
        vectors: list[Any] = []
        for text, title, metadata, at, vector in zip(
            *(columns[name] for name in names), strict=True
        ):
            metadata = json.loads(metadata)
            if is_note(metadata):
                held.append(note_from_metadata(text, title, metadata, at))
                vectors.append(vector)
        return held, vectors

    def close_to(self, notes: Sequence[Note]) -> list[list[CloseNote]]:
        """For each of ``notes``, at most 5 notes that resemble it, the closest first.

        ``notes`` are those of one call to :meth:`write`, compared with the index
        and with one another. Those of a trial are embedded, and not written. The
        notes that one supersedes are left out of its answer. The active ones come
        before the others when there are too many.
        """
        if not notes:
            return []
        held, vectors = self._compared()
        places = {note.locator: place for place, note in enumerate(held)}
        missing = [note for note in notes if note.locator not in places]
        if missing:
            self._store.check_embedding_model()
            chunks = [
                Chunk(
                    chunk_id=note.locator,
                    text=note.text,
                    title=note.title,
                    locator=note.locator,
                    metadata=note_metadata(note),
                )
                for note in missing
            ]
            texts = self._store.embedded_texts(chunks)
            vectors += self._store.embedder.embed(texts)
            for note in missing:
                places[note.locator] = len(held)
                held.append(note)
        compared = unit(vectors)
        gone = {target for note in notes for target in note.links.supersedes}
        active = [
            place
            for place, note in enumerate(held)
            if note.status == "active" and note.id not in gone
        ]
        rank = {place: number for number, place in enumerate(active)}
        among = compared[active]
        answers = []
        for note in notes:
            own = places[note.locator]
            similar = compared @ compared[own]
            others = [
                place
                for place, other in enumerate(held)
                if place != own and other.id not in note.links.supersedes
            ]
            others.sort(key=lambda place: (place not in rank, -similar[place]))
            answers.append(
                [
                    CloseNote(
                        **held[place].model_dump(
                            include={"id", "title", "context", "status", "version"}
                        ),
                        similarity=round(float(similar[place]), 2),
                        probable_duplicate=own in rank
                        and place in rank
                        and probable_duplicate(among, rank[own], rank[place]),
                    )
                    for place in sorted(others[:MAX_CLOSE], key=lambda p: -similar[p])
                ]
            )
        return answers

    def close_tags(self, notes: Sequence[Note]) -> list[dict[str, list[str]]]:
        """For each of ``notes``, its new tags that another spelling exists for.

        A tag is new when no other active note has it.
        """
        ids = {note.id for note in notes}
        active = "json_extract_string(metadata, '$.memory.status') = 'active'"
        others = [note for note in self._notes_where(active) if note.id not in ids]
        known = {tag for note in others for tag in note.tags}
        every = known | {tag for note in notes for tag in note.tags}
        return [
            {
                tag: near
                for tag in note.tags
                if tag not in known and (near := close_tags(tag, every))
            }
            for note in notes
        ]

    # Reviewing

    def review(self, checks: Sequence[Check] = ()) -> list[ReviewItem]:
        """What to repair in the memory, by check; nothing changes.

        Every check runs when ``checks`` is empty. Links, sources and files are read
        in the files, and the others in the index.
        """
        chosen = [check for check in CHECKS if not checks or check in checks]
        found: dict[Check, list[ReviewItem]] = {}
        if {"links", "sources", "files"} & set(chosen):
            files = read_files(self._pages, self._folder)
            found["links"] = link_items(files)
            found["files"] = file_items(files)
            if "sources" in chosen:
                found["sources"] = source_items(self._pages, files.all())
        if {"duplicates", "tags", "contradictions"} & set(chosen):
            notes, vectors = self._compared()
            found["tags"] = tag_items(notes)
            found["contradictions"] = contradiction_items(notes)
            if "duplicates" in chosen:
                found["duplicates"] = duplicate_items(notes, vectors)
        return [item for check in chosen for item in found[check]]

    # Searching

    def search(
        self,
        query: str,
        top_k: int | None = None,
        status: Status | None = "active",
        filter: dict[str, Any] | None = None,
        strict: bool = False,
    ) -> list[tuple[Note, float]]:
        """The notes that answer ``query``, the best first, with their score.

        It is the search of the store, limited to the notes. ``status=None``
        gives all of them, and so does a ``filter`` that has ``memory.status``
        for the statuses that it names. Links are not followed.

        With ``strict``, ``filter`` is the one of the MCP tools: it knows the
        built-in fields, and refuses an attribute that nothing has.

        Raises:
            FilterError: the filter is not valid.
        """
        wanted = self._wanted(status, filter)
        prefix = self._prefix
        names = self._names(filter) if strict else {}
        hits = self._store.query(query, top_k, wanted, **names)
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

    # Reading the index without a question

    @property
    def _prefix(self) -> str:
        return self._locator(self._folder / "x").removesuffix("x")

    @staticmethod
    def _wanted(status: Status | None, filter: dict[str, Any] | None) -> dict[str, Any]:
        """``filter`` limited to the notes, and to ``status`` unless it has one."""
        wanted: dict[str, Any] = {"memory.id": {"exists": True}}
        if status is not None and not names_status(filter):
            wanted["memory.status"] = status
        return {**wanted, **(filter or {})}

    def _names(self, filter: dict[str, Any] | None) -> dict[str, Any]:
        """What a filter of the MCP tools may name, after a check of ``filter``."""
        names: dict[str, Any] = {
            "fields": True,
            "concepts": catalog.concept_iris(self._store._con),
            "groups": catalog.group_ids(self._store._con),
        }
        if filter is not None:
            compile_filters(filter, self._store.attribute_paths(), **names)
        return names

    def _notes_where(
        self, condition: str, values: Sequence[Any] = (), limit: int | None = None
    ) -> list[Note]:
        """The notes of the index that meet ``condition``, the latest first."""
        rows = self._store._con.execute(
            "SELECT text, title, metadata, locator FROM chunks "
            f"WHERE starts_with(locator, ?) AND {condition} "
            "ORDER BY json_extract_string(metadata, '$.memory.created') DESC, "
            # Notes written together have the same second.
            "coalesce(json_extract_string(metadata, '$.memory.observed'), "
            "json_extract_string(metadata, '$.memory.created')) DESC, "
            "stamped_at DESC, chunk_id" + ("" if limit is None else f" LIMIT {limit}"),
            [self._prefix, *values],
        ).fetchall()
        found = [(text, title, json.loads(held), at) for text, title, held, at in rows]
        return [note_from_metadata(*row) for row in found if is_note(row[2])]

    def recent(
        self,
        top_k: int | None = None,
        status: Status | None = "active",
        filter: dict[str, Any] | None = None,
        strict: bool = False,
    ) -> list[Note]:
        """The latest notes first, with the options of :meth:`search`.

        Raises:
            FilterError: the filter is not valid.
        """
        names = self._names(filter) if strict else {}
        condition = compile_filters(
            self._wanted(status, filter),
            self._store.attribute_paths(),
            strict=False,
            **names,
        )
        limit = self._store.settings.top_k if top_k is None else top_k
        return self._notes_where(condition, limit=limit)

    def read(self, ids: Sequence[str]) -> tuple[list[Note], dict[str, str]]:
        """The notes ``ids`` as the index has them, whatever their status.

        The unknown ids come apart, each with the closest ones.
        """
        noted = "json_extract_string(metadata, '$.memory.id')"
        asked = list(dict.fromkeys(ids))
        rows = self._notes_where(f"list_contains(?::VARCHAR[], {noted})", [asked])
        held = {note.id: note for note in reversed(rows)}
        missing = [name for name in asked if name not in held]
        known: list[str] = []
        if missing:
            known = [note.id for note in self._notes_where(f"{noted} IS NOT NULL")]
        return (
            [held[name] for name in asked if name in held],
            {name: closest(name, known) for name in missing},
        )

    def linked_from(self, ids: Sequence[str]) -> dict[str, dict[str, list[str]]]:
        """The notes that link to each of ``ids``, by type of link."""
        if not ids:
            return {}
        rows = self._store._con.execute(
            r"""
            SELECT DISTINCT a.value,
                   regexp_extract(a.path, 'links\.([a-z]+)', 1) AS type,
                   json_extract_string(c.metadata, '$.memory.id') AS source
            FROM chunk_attributes AS a JOIN chunks AS c USING (chunk_id)
            WHERE starts_with(a.path, '$.memory.links.') AND starts_with(c.locator, ?)
              AND list_contains(?::VARCHAR[], a.value)
            ORDER BY ALL
            """,
            [self._prefix, list(ids)],
        ).fetchall()
        found: dict[str, dict[str, list[str]]] = {}
        for target, kind, source in rows:
            found.setdefault(target, {}).setdefault(kind, []).append(source)
        return found


def _note_path(path: Path) -> Path:
    """The note of a file of the memory, which is itself or its sidematter."""
    suffix = sidematter_path(Path("x")).name[1:]
    return path.with_name(path.name.removesuffix(suffix))
