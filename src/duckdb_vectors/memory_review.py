"""What deserves attention among the notes of a memory, without a language model.

The rules compare vectors and spellings, so what they find is a hint: an agent
or a person reads the notes and decides.
"""

import contextlib
import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, get_args

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel

from duckdb_vectors import locator as locators
from duckdb_vectors.chunkers.notes import NoteChunker
from duckdb_vectors.indexing import list_files
from duckdb_vectors.notes import InvalidNoteError, Note, read_note

Check = Literal["duplicates", "tags", "links", "contradictions", "sources", "files"]
CHECKS: tuple[Check, ...] = get_args(Check)

type Vectors = NDArray[np.float64]

# A fixed limit does not separate the notes that say the same thing from those on
# the same subject. The distance to the next note does.
MIN_SIMILARITY = 0.5
MIN_LEAD = 0.05
SURE_SIMILARITY = 0.9
_ROUNDING = 1e-6

# A sign between two digits counts: 1.2 is not 12.
_SIGNS = re.compile(r"(?<!\d)[\W_]+|[\W_]+(?!\d)")
_FEWEST_LETTERS = 3


def unit(vectors: Any) -> Vectors:
    """``vectors`` with a length of 1, so that their product is a similarity."""
    held = np.asarray(vectors, dtype=np.float64)
    lengths = np.linalg.norm(held, axis=1, keepdims=True)
    return held / np.where(lengths == 0, 1, lengths)


def probable_duplicate(vectors: Vectors, one: int, other: int) -> bool:
    """Whether two of the active notes probably say the same thing.

    They are almost the same, or each one is the nearest of the other and the
    next note is clearly further from both. ``vectors`` are those of all the
    active notes, from :func:`unit`.
    """
    of_one, of_other = vectors @ vectors[one], vectors @ vectors[other]
    similarity = of_one[other] + _ROUNDING
    if similarity >= SURE_SIMILARITY:
        return True
    if similarity < MIN_SIMILARITY:
        return False
    pair = [one, other]
    of_one[pair] = of_other[pair] = -1
    following = max(of_one.max(), of_other.max())
    return bool(similarity - following >= MIN_LEAD)


def duplicate_pairs(vectors: Vectors, block: int = 512) -> list[tuple[int, int, float]]:
    """Every pair that :func:`probable_duplicate` accepts, the most similar first.

    The notes are compared by blocks, so that a large memory does not need the
    whole table of similarities at once.
    """
    count = len(vectors)
    if count < 2:
        return []
    found: dict[tuple[int, int], float] = {}
    nearest = np.zeros(count, dtype=np.int64)
    first, second = np.zeros(count), np.zeros(count)
    for start in range(0, count, block):
        table = vectors[start : start + block] @ vectors.T
        rows = np.arange(len(table))
        table[rows, start + rows] = -1
        for row, other in np.argwhere(table + _ROUNDING >= SURE_SIMILARITY).tolist():
            if start + row < other:
                found[start + row, other] = float(table[row, other])
        best = table.argmax(axis=1)
        end = start + len(table)
        nearest[start:end], first[start:end] = best, table[rows, best]
        table[rows, best] = -1
        second[start:end] = table.max(axis=1)
    for one, other in enumerate(nearest.tolist()):
        similarity = first[one] + _ROUNDING
        if (
            one < other
            and nearest[other] == one
            and similarity >= MIN_SIMILARITY
            and similarity - max(second[one], second[other]) >= MIN_LEAD
        ):
            found[one, other] = float(first[one])
    pairs = [(one, other, value) for (one, other), value in found.items()]
    return sorted(pairs, key=lambda pair: (-pair[2], pair[0], pair[1]))


def _singular(word: str) -> str:
    """``word`` without an English plural in ``s`` or ``ies``."""
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("ie"):
        return word[:-2] + "y"
    if len(word) > _FEWEST_LETTERS and re.search(r"[^sui]s$", word):
        return word[:-1]
    return word


def _spelling(tag: str) -> str:
    """What close tags have in common."""
    words = "-".join(_singular(word) for word in tag.split("-"))
    letters = _SIGNS.sub("", words)
    # Without its signs, c++ would be c.
    return letters if len(letters) >= _FEWEST_LETTERS else tag


def close_tags(tag: str, others: Iterable[str]) -> list[str]:
    """The tags among ``others`` that differ from ``tag`` by a plural or a sign."""
    spelling = _spelling(tag)
    return sorted({o for o in others if o != tag and _spelling(o) == spelling})


# The sources of a note


def _document(pages: Path, item: str) -> tuple[str, Path] | None:
    """The document of the pages that ``item`` of an origin names, or ``None``.

    A session, a web address or a path out of the pages is not one. A section,
    as in ``file://faq.md#refunds``, stands for its document.
    """
    try:
        locator = locators.parse(item)
    except locators.LocatorError:
        return None
    if locator.scheme != locators.FILE_SCHEME:
        return None
    path = pages / locator.path
    whole = locator.path.partition("#")[0]
    if whole and not whole.endswith("/") and not path.exists():
        path, locator = pages / whole, locator._replace(path=whole)
    path = path.resolve()
    if not path.is_relative_to(pages.resolve()):
        return None
    return str(locator), path


def _hash(path: Path) -> str:
    """The same for the line ends of Windows and of Unix."""
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()[:8]


def sources_of(pages: Path, origin: Iterable[str]) -> list[str]:
    """The documents of ``pages`` in ``origin``, each after its hash."""
    found: list[str] = []
    for item in origin:
        document = _document(pages, item)
        if document is None or not document[1].is_file():
            continue
        with contextlib.suppress(OSError):
            found.append(f"{_hash(document[1])} {document[0]}")
    return list(dict.fromkeys(found))


# The review


class NoteRef(BaseModel):
    """What is needed to read or correct a note."""

    id: str
    title: str
    version: str


class ReviewItem(BaseModel):
    """One problem of the memory, with the notes to look at.

    ``values`` has the tags, the missing ids, the documents or the files.
    """

    check: Check
    reason: str
    notes: list[NoteRef]
    values: list[str] = []


class MemoryFiles(BaseModel):
    """The files of a memory, read without the index.

    A note has the path of its file, relative to the pages, as its locator.
    """

    notes: dict[str, list[Note]] = {}
    invalid: dict[str, str] = {}

    def all(self) -> list[Note]:
        return [note for held in self.notes.values() for note in held]


def read_files(pages: Path, folder: Path) -> MemoryFiles:
    """Every Markdown file of the memory ``folder``."""
    chunker = NoteChunker(folder)
    files = MemoryFiles()
    for path in list_files(folder) if folder.is_dir() else []:
        if not chunker.handles(path):
            continue
        name = path.relative_to(pages).as_posix()
        try:
            note = read_note(path, name).note
        except (InvalidNoteError, OSError) as error:
            files.invalid[name] = str(error)
            continue
        files.notes.setdefault(note.id, []).append(note)
    return files


def _item(
    check: Check, reason: str, notes: Iterable[Note] = (), values: Iterable[str] = ()
) -> ReviewItem:
    refs = [NoteRef(id=n.id, title=n.title, version=n.version) for n in notes]
    return ReviewItem(check=check, reason=reason, notes=refs, values=list(values))


def _active(notes: Iterable[Note]) -> dict[str, Note]:
    return {note.id: note for note in notes if note.status == "active"}


def duplicate_items(notes: Sequence[Note], vectors: Any) -> list[ReviewItem]:
    """The active notes that probably say the same thing."""
    places = [i for i, note in enumerate(notes) if note.status == "active"]
    if len(places) < 2:
        return []
    active = unit([vectors[place] for place in places])
    return [
        _item(
            "duplicates",
            f"they probably say the same thing (similarity {similarity:.2f})",
            [notes[places[one]], notes[places[other]]],
        )
        for one, other, similarity in duplicate_pairs(active)
    ]


def tag_items(notes: Iterable[Note]) -> list[ReviewItem]:
    """The tags of active notes that differ by a plural or a sign.

    The notes of an item are those to correct: they lack the most used tag.
    """
    active = _active(notes).values()
    uses = Counter(tag for note in active for tag in note.tags)
    groups: dict[str, list[str]] = {}
    for tag in sorted(uses, key=lambda tag: (-uses[tag], tag)):
        groups.setdefault(_spelling(tag), []).append(tag)
    items = []
    for tags in groups.values():
        if len(tags) < 2:
            continue
        counted = " and ".join(
            f"`{tag}` ({uses[tag]} note{'s' if uses[tag] > 1 else ''})" for tag in tags
        )
        less_used = set(tags[1:])
        held = [note for note in active if less_used & set(note.tags)]
        items.append(_item("tags", f"{counted} may be one tag", held, tags))
    return items


def link_items(files: MemoryFiles) -> list[ReviewItem]:
    """The links to an id that no note has."""
    items = []
    for note in files.all():
        lost = [name for name in note.links.targets() if name not in files.notes]
        if lost:
            reason = f"{note.locator} links to {', '.join(lost)}, not found"
            items.append(_item("links", reason, [note], lost))
    return items


def replaced_items(notes: Iterable[Note]) -> list[ReviewItem]:
    """The active notes that one of ``notes`` supersedes."""
    held = list(notes)
    active = _active(held)
    return [
        _item(
            "contradictions",
            f"{target} is active, and {note.id} supersedes it",
            [note, active[target]],
        )
        for note in held
        for target in note.links.supersedes
        if target in active
    ]


def contradiction_items(notes: Iterable[Note]) -> list[ReviewItem]:
    """The active notes that say the opposite, or that replace each other."""
    active = _active(notes)
    pairs = {
        tuple(sorted((note.id, target)))
        for note in active.values()
        for target in note.links.contradicts
        if target in active and target != note.id
    }
    opposed = [
        _item(
            "contradictions",
            f"{one} and {other} contradict each other, and both are active",
            [active[one], active[other]],
        )
        for one, other in sorted(pairs)
    ]
    return opposed + replaced_items(active.values())


def source_items(pages: Path, notes: Iterable[Note]) -> list[ReviewItem]:
    """The active notes with a document that changed or disappeared.

    Without a hash, as in a note of the first release, only a missing document is
    seen.
    """
    hashes: dict[str, str | None] = {}
    items = []
    for note in notes:
        if note.status != "active":
            continue
        kept = {}
        for source in note.sources:
            digest, _, name = source.partition(" ")
            kept[name] = digest
        found = {}
        for item in [*kept, *note.origin]:
            document = _document(pages, item)
            if document is None:
                continue
            name, path = document
            if name not in hashes:
                hashes[name] = None
                with contextlib.suppress(OSError):
                    hashes[name] = _hash(path)
            if hashes[name] is None:
                found[name] = f"{name} is missing"
            elif kept.get(name, hashes[name]) != hashes[name]:
                found[name] = f"{name} changed since this note was written or confirmed"
        if found:
            items.append(_item("sources", "; ".join(found.values()), [note], found))
    return items


def file_items(files: MemoryFiles) -> list[ReviewItem]:
    """The files that are not notes, and the ids that several files have."""
    items = [
        _item("files", f"{name} is not a note ({error})", (), [name])
        for name, error in files.invalid.items()
    ]
    for note_id, held in files.notes.items():
        if len(held) > 1:
            names = [note.locator for note in held]
            reason = f"the id {note_id} is in {' and '.join(names)}"
            items.append(_item("files", reason, held, names))
    return items


def shared_out(items: Sequence[ReviewItem], limit: int) -> list[ReviewItem]:
    """At most ``limit`` items, with a share for each check, in the same order."""
    turns: Counter[Check] = Counter()
    ranked = []
    for place, item in enumerate(items):
        ranked.append((turns[item.check], place))
        turns[item.check] += 1
    return [
        items[place] for place in sorted(place for _, place in sorted(ranked)[:limit])
    ]
