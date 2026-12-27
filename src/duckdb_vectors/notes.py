"""The form of a note of the memory: its rules, its files, its id, its version.

A note is a Markdown file, written once, and a sidematter file beside it, whose
attributes can be corrected. This module knows no database: ``memory`` joins the
files and the index.

Agents get the strict rules of :func:`cleaned`. A file that a person changed is
read by :func:`read_note` with softer ones: a note that can be found and named is
kept, with warnings.
"""

import datetime
import hashlib
import json
import re
import unicodedata
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any, Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from duckdb_vectors.annotation.documents import dump_yaml, split_front_matter
from duckdb_vectors.chunkers.sidematter import (
    merge_native,
    read_sidematter,
    without_assigned,
)
from duckdb_vectors.edits import load_mapping, set_block
from duckdb_vectors.models import json_native

MEMORY_KEY = "memory"

Kind = Literal["episodic", "semantic", "procedural"]
Status = Literal["active", "superseded", "retired"]
Author = Literal["agent", "person"]

KINDS: tuple[str, ...] = get_args(Kind)
STATUSES: tuple[str, ...] = get_args(Status)
AUTHORS: tuple[str, ...] = get_args(Author)

MAX_WORDS = 300
# For the languages without spaces, whose words cannot be counted.
MAX_CHARACTERS = 2400
MAX_TITLE = 100
MAX_KEYWORD = 60
MAX_CONTEXT = 300
MAX_SLUG = 60
KEYWORDS = (3, 7)
TAGS = (1, 5)

_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_TAG_SEPARATORS = re.compile(r"[\s_,;-]+")
# The attributes of a note that can be corrected, in the order of the file.
_CORRECTABLE = (
    *("keywords", "tags", "context", "links", "sources", "status"),
    *("revision", "updated", "updated_by"),
)


class NoteLinks(BaseModel):
    """The links of a note to others: a list of ids for each type."""

    model_config = ConfigDict(extra="forbid")

    related: list[str] = []
    supports: list[str] = []
    refines: list[str] = []
    contradicts: list[str] = []
    supersedes: list[str] = []

    def mapping(self) -> dict[str, list[str]]:
        """The types that have a target, without repetition."""
        return {
            name: list(dict.fromkeys(ids))
            for name, ids in self.model_dump().items()
            if ids
        }

    def targets(self) -> list[str]:
        """The ids of every target, once each."""
        return list(dict.fromkeys(i for ids in self.mapping().values() for i in ids))


LINK_TYPES = tuple(NoteLinks.model_fields)


class NewNote(BaseModel):
    """A note to write. The caller gives its attributes: nothing completes them."""

    text: str
    title: str
    # A plain text, so that a wrong kind is reported with the other problems.
    kind: str = Field(json_schema_extra={"enum": list(KINDS)})
    keywords: list[str]
    tags: list[str]
    context: str
    observed: datetime.datetime | datetime.date | None = None
    origin: list[str] = []
    links: NoteLinks = NoteLinks()

    @field_validator("observed", mode="before")
    @classmethod
    def _date_alone(cls, value: Any) -> Any:
        """A date without a time stays a date, not midnight."""
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return datetime.date.fromisoformat(value)
        return value


class Note(NewNote):
    """A note of the memory, as its files have it.

    ``sources`` has the hash of each document of ``origin``, as ``<hash> <locator>``.
    The memory writes it, to tell later that a document changed.
    """

    id: str
    created: datetime.datetime
    status: Status
    revision: int
    updated: datetime.datetime
    updated_by: Author
    sources: list[str] = []
    version: str = ""
    locator: str = ""


class ReadNote(BaseModel):
    """A note read from its files, with what they hold beside it.

    ``metadata`` is what the index stores. ``fixed`` names the attributes that a
    person put in the note itself, where no correction can change them.
    """

    note: Note
    metadata: dict[str, Any]
    warnings: list[str] = []
    fixed: set[str] = set()


class InvalidNoteError(ValueError):
    """A file that is not a note, with every reason."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


# The rules


def plain(text: str) -> str:
    """``text`` with the line ends of Unix, without the blanks around it."""
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _unique(items: Iterable[str]) -> list[str]:
    """``items`` without blanks and repetitions, whatever their case."""
    kept: dict[str, str] = {}
    for item in items:
        item = item.strip()
        if item:
            kept.setdefault(item.casefold(), item)
    return list(kept.values())


def clean_tags(tags: Iterable[str]) -> list[str]:
    """``tags`` in lower case with hyphens, without repetition."""
    named = (unicodedata.normalize("NFC", tag).lower() for tag in tags)
    return _unique(_TAG_SEPARATORS.sub("-", tag).strip("-") for tag in named)


def _unprintable(text: str) -> bool:
    return any(
        unicodedata.category(char) in ("Cc", "Cs") and char not in "\n\t"
        for char in text
    )


def _line_problem(name: str, value: str, limit: int) -> str | None:
    """The problem of a value that must be one line, or ``None``."""
    if not value:
        return f"{name}: is empty; write 1 to {limit} characters"
    if len(value.splitlines()) > 1 or _unprintable(value):
        return f"{name}: must be one line, without control characters"
    if len(value) > limit:
        return f"{name}: has {len(value)} characters; write at most {limit} characters"
    return None


def _text_problem(text: str) -> str | None:
    if not text:
        return "text: is empty; write 1 to 300 words"
    if _unprintable(text):
        return "text: has a control character; remove it"
    words = len(text.split())
    if words > MAX_WORDS:
        return (
            f"text: has {words} words; write at most {MAX_WORDS} words, or one "
            "note for each idea"
        )
    if len(text) > MAX_CHARACTERS:
        return (
            f"text: has {len(text)} characters; write at most {MAX_CHARACTERS} "
            "characters, or one note for each idea"
        )
    return None


def _count_problem(name: str, items: list[str], limits: tuple[int, int]) -> str | None:
    low, high = limits
    if low <= len(items) <= high:
        return None
    return f"{name}: has {len(items)}; give {low} to {high} {name}, all different"


def attribute_problems(
    keywords: list[str] | None, tags: list[str] | None, context: str | None
) -> list[str]:
    """The problems of attributes in their form; ``None`` is not checked."""
    found: list[str | None] = []
    if keywords is not None:
        found.append(_count_problem("keywords", keywords, KEYWORDS))
        found += [_line_problem("keywords", item, MAX_KEYWORD) for item in keywords]
    if tags is not None:
        found.append(_count_problem("tags", tags, TAGS))
        found += [_line_problem("tags", item, MAX_KEYWORD) for item in tags]
    if context is not None:
        found.append(_line_problem("context", context, MAX_CONTEXT))
    return [problem for problem in found if problem]


def clean_attributes(values: dict[str, Any]) -> dict[str, Any]:
    """The attributes among ``values`` in the form that is stored."""
    forms = {"keywords": _unique, "tags": clean_tags, "context": str.strip}
    return {
        name: forms[name](value) if name in forms else value  # type: ignore[operator]
        for name, value in values.items()
    }


def cleaned[N: NewNote](note: N) -> tuple[N, list[str]]:
    """``note`` in the form that is stored, and every problem to correct."""
    note = note.model_copy(
        update={
            "text": plain(note.text),
            "title": note.title.strip(),
            "keywords": _unique(note.keywords),
            "tags": clean_tags(note.tags),
            "context": note.context.strip(),
            "origin": _unique(note.origin),
        }
    )
    found = [_text_problem(note.text), _line_problem("title", note.title, MAX_TITLE)]
    if note.kind not in KINDS:
        found.append(f"kind: is {note.kind!r}; use episodic, semantic or procedural")
    found += attribute_problems(note.keywords, note.tags, note.context)
    observed = note.observed
    if isinstance(observed, datetime.datetime) and observed.tzinfo is None:
        found.append("observed: has no time zone; add one, or give a date alone")
    found += [_line_problem("origin", item, MAX_CONTEXT) for item in note.origin]
    return note, [problem for problem in found if problem]


# The id and the version


def new_id(created: datetime.datetime, title: str, taken: Collection[str]) -> str:
    """The id of a new note: its date and its title, and a number if needed."""
    letters = unicodedata.normalize("NFKD", title.replace("\u2019", "'"))
    plain_letters = letters.encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain_letters)
    slug = slug.strip("-")[:MAX_SLUG].strip("-") or "note"
    base = f"{created.astimezone(datetime.UTC):%Y%m%d}-{slug}"
    found, number = base, 1
    while found in taken:
        number += 1
        found = f"{base}-{number}"
    return found


def _version(title: str, text: str, memory: dict[str, Any]) -> str:
    content = json.dumps([title, text, memory], sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(content.encode("utf-8", "replace")).hexdigest()
    return f"{memory['revision']}-{digest[:8]}"


# The files


def format_time(value: datetime.date) -> str:
    """A time in UTC such as ``2026-12-27T14:12:00Z``, or a date alone."""
    if not isinstance(value, datetime.datetime):
        return value.isoformat()
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.UTC)
    return f"{value.astimezone(datetime.UTC):%Y-%m-%dT%H:%M:%SZ}"


def _parse_time(value: Any) -> datetime.datetime | datetime.date | None:
    """The time or the date that a file holds, or ``None``."""
    if isinstance(value, str):
        try:
            if len(value.strip()) == 10:
                return datetime.date.fromisoformat(value.strip())
            value = datetime.datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=datetime.UTC)
        return value.astimezone(datetime.UTC)
    return value if isinstance(value, datetime.date) else None


def _parse_moment(value: Any) -> datetime.datetime | None:
    """As :func:`_parse_time`; a date alone is its first moment."""
    found = _parse_time(value)
    if found is None or isinstance(found, datetime.datetime):
        return found
    return datetime.datetime.combine(found, datetime.time(), datetime.UTC)


def note_text(note: Note) -> str:
    """The content of the Markdown file of ``note``."""
    memory: dict[str, Any] = {
        "id": note.id,
        "kind": note.kind,
        "created": format_time(note.created),
    }
    if note.observed is not None:
        memory["observed"] = format_time(note.observed)
    if note.origin:
        memory["origin"] = note.origin
    front = dump_yaml({"title": note.title, MEMORY_KEY: memory})
    return f"---\n{front}---\n\n{note.text}\n"


def _attributes(note: Note) -> dict[str, Any]:
    links = note.links.mapping()
    return {
        "keywords": list(note.keywords),
        "tags": list(note.tags),
        "context": note.context,
        **({"links": links} if links else {}),
        **({"sources": list(note.sources)} if note.sources else {}),
        "status": note.status,
        "revision": note.revision,
        "updated": format_time(note.updated),
        "updated_by": note.updated_by,
    }


def with_attributes(sidematter: str, note: Note) -> str:
    """The text of a sidematter file, with the attributes of ``note`` in it.

    The other keys, and the comments outside of ``memory``, stay as they are.

    Raises:
        LabelError: the layout of the text does not allow it.
    """
    held = load_mapping(sidematter).get(MEMORY_KEY)
    others = {
        key: value
        for key, value in (held.items() if isinstance(held, dict) else ())
        if key not in _CORRECTABLE
    }
    return set_block(sidematter, MEMORY_KEY, {**_attributes(note), **others})


def _strings(value: Any) -> list[str]:
    """The texts of a list, or of a single value that a person wrote."""
    items = value if isinstance(value, list) else [value]
    return [str(item) for item in items if isinstance(item, (str, int, float))]


def _links(value: Any, warnings: list[str]) -> NoteLinks:
    if value is None:
        return NoteLinks()
    if not isinstance(value, dict):
        warnings.append("memory.links: is not a mapping, and is left out")
        return NoteLinks()
    unknown = [str(name) for name in value if name not in LINK_TYPES]
    if unknown:
        warnings.append(
            f"memory.links: unknown type {', '.join(unknown)}, left out; use "
            + ", ".join(LINK_TYPES)
        )
    kept = {name: _strings(value[name]) for name in LINK_TYPES if value.get(name)}
    return NoteLinks(**kept)


def _parse(path: Path) -> tuple[dict[Any, Any], str]:
    """The front matter and the text of a file.

    Raises:
        InvalidNoteError: it is not UTF-8 text, or the YAML does not parse.
    """
    try:
        content = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidNoteError(["the file is not UTF-8 text"]) from None
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    front, body = split_front_matter(content)
    try:
        native = yaml.safe_load(front) if front else {}
    except (yaml.YAMLError, ValueError):
        raise InvalidNoteError(["the front matter does not parse"]) from None
    return (native if isinstance(native, dict) else {}), plain(body)


def read_note(path: Path, locator: str = "") -> ReadNote:
    """The note of the file ``path`` and of its sidematter.

    Raises:
        InvalidNoteError: the file is not a note, with every reason.
        OSError: the file cannot be read.
    """
    native, text = _parse(path)
    merged = merge_native(native, without_assigned(read_sidematter(path)), path.name)
    held = merged.get(MEMORY_KEY)
    memory: dict[Any, Any] = dict(held) if isinstance(held, dict) else {}
    problems: list[str] = []
    warnings: list[str] = []

    note_id = memory.get("id")
    if not (isinstance(note_id, str) and _ID.fullmatch(note_id)):
        problems.append("memory.id: lower case letters, digits and hyphens are needed")
    for name, allowed in (("kind", KINDS), ("status", STATUSES)):
        if memory.get(name) not in allowed:
            problems.append(f"memory.{name}: use {', '.join(allowed)}")
    created = _parse_moment(memory.get("created"))
    if created is None:
        problems.append("memory.created: a date is needed, such as 2026-12-27")
    if not text:
        problems.append("text: is empty")
    if problems or created is None:
        raise InvalidNoteError(problems)

    title = str(merged.get("title") or "").strip() or str(note_id)
    revision = memory.get("revision")
    if not (type(revision) is int and revision >= 1):
        warnings.append("memory.revision: is not a number from 1, and is read as 1")
        revision = 1
    updated_by = memory.get("updated_by")
    observed = _parse_time(memory.get("observed"))
    if observed is None and memory.get("observed") is not None:
        warnings.append("memory.observed: is not a date, and is left out")
    context = memory.get("context")
    note = Note(
        id=str(note_id),
        text=text,
        title=title,
        kind=memory["kind"],
        keywords=_unique(_strings(memory.get("keywords"))),
        tags=clean_tags(_strings(memory.get("tags"))),
        context=" ".join(context.split()) if isinstance(context, str) else "",
        observed=observed,
        origin=_unique(_strings(memory.get("origin"))),
        links=_links(memory.get("links"), warnings),
        sources=_strings(memory.get("sources")),
        created=created,
        status=memory["status"],
        revision=revision,
        updated=_parse_moment(memory.get("updated")) or created,
        updated_by=updated_by if updated_by in AUTHORS else "person",
        locator=locator,
    )
    warnings += [problem for problem in (_text_problem(text),) if problem]
    warnings += [p for p in (_line_problem("title", title, MAX_TITLE),) if p]
    warnings += attribute_problems(note.keywords, note.tags, note.context)

    known = {
        "id": note.id,
        "kind": note.kind,
        "created": format_time(note.created),
        **({"observed": format_time(observed)} if observed is not None else {}),
        **({"origin": note.origin} if note.origin else {}),
        **_attributes(note),
    }
    replaced = {"observed", "origin", "links", "sources"}
    others = {k: v for k, v in memory.items() if k not in known and k not in replaced}
    metadata = json_native({**merged, "title": title, MEMORY_KEY: {**known, **others}})
    note.version = _version(title, text, metadata[MEMORY_KEY])
    in_note = native.get(MEMORY_KEY)
    fixed = set(_CORRECTABLE) & set(in_note if isinstance(in_note, dict) else ())
    return ReadNote(note=note, metadata=metadata, warnings=warnings, fixed=fixed)


def note_metadata(note: Note) -> dict[str, Any]:
    """The metadata of a note that has no file yet, to embed it as the others."""
    memory = {
        "id": note.id,
        "kind": note.kind,
        "created": format_time(note.created),
        **_attributes(note),
    }
    return json_native({"title": note.title, MEMORY_KEY: memory})


def is_note(metadata: dict[str, Any]) -> bool:
    """Whether the metadata of a chunk are those that :func:`read_note` gives."""
    memory = metadata.get(MEMORY_KEY)
    return (
        isinstance(memory, dict)
        and isinstance(memory.get("id"), str)
        and memory.get("kind") in KINDS
        and memory.get("status") in STATUSES
        and type(memory.get("revision")) is int
    )


def note_from_metadata(
    text: str, title: str, metadata: dict[str, Any], locator: str
) -> Note:
    """The note of a search result, from what :func:`read_note` gave the index."""
    memory = metadata[MEMORY_KEY]
    fields = {name: memory[name] for name in Note.model_fields if name in memory}
    # An index of an earlier release may hold another form, from a person.
    fields["sources"] = _strings(memory.get("sources"))
    return Note(
        **{**fields, "text": text, "title": title, "locator": locator},
        version=_version(title, text, memory),
    )
