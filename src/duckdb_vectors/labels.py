"""Keep the labels that a person approved, next to the documents.

The labels go into the ``assigned`` key of the sidematter file of a document,
for the whole document, for a section or for a page of a PDF. No document ever
changes. Indexing adds these labels to those of the document, so a label that
the document has already is not written.
"""

import re
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict

from duckdb_vectors import locator as locators
from duckdb_vectors.annotation.documents import read_front_matter
from duckdb_vectors.catalog import group_ids
from duckdb_vectors.chunkers.sidematter import (
    ASSIGNED_KEY,
    SIDEMATTER_SUFFIX,
    merge_native,
    page_entries,
    read_sidematter,
    resolve_sections,
    sidematter_path,
    without_assigned,
)
from duckdb_vectors.edits import (
    LabelError,
    is_inside,
    load_mapping,
    read_text,
    replace_file,
    set_block,
)
from duckdb_vectors.filters import closest
from duckdb_vectors.indexing import RepositoryWalk, WalkRules, list_files
from duckdb_vectors.skos import SKOS_KEY, SUBJECT

_LISTED = 50
_FRONT_MATTER_SUFFIXES = {".md", ".markdown"}


class Target(BaseModel):
    """A document, or one of its sections or pages."""

    model_config = ConfigDict(frozen=True)

    locator: str
    section: str | None = None

    def __str__(self) -> str:
        return f"{self.locator}#{self.section}" if self.section else self.locator


class Sections(BaseModel):
    """The sections and the pages of one document, as the index has them."""

    sections: set[str] = set()
    pages: set[str] = set()


def read_sections(con: duckdb.DuckDBPyConnection) -> dict[str, Sections]:
    """The sections and the pages of every document of the index."""
    known: dict[str, Sections] = {}
    rows = con.execute(
        "SELECT DISTINCT locator, metadata ->> '$.section_path', "
        "metadata ->> '$.page' FROM chunks"
    )
    for locator, section, page in rows.fetchall():
        entry = known.setdefault(locator, Sections())
        if section:
            entry.sections.add(section)
        elif page:
            entry.pages.add(page)
    return known


def read_members(con: duckdb.DuckDBPyConnection, group: str) -> list[Target]:
    """The sections of the chunks of a group, the most central first.

    Raises:
        LabelError: no draft has this group.
    """
    known = group_ids(con)
    if group not in known:
        valid = f"valid groups: {closest(group, known)}" if known else "no draft yet"
        raise LabelError(f"unknown group {group!r}; {valid}")
    draft, number = group.rsplit("/", 1)
    rows = con.execute(
        "SELECT locator, section FROM cluster_members WHERE draft = ? AND number = ? "
        "GROUP BY locator, section ORDER BY min(rank), locator, section",
        [draft, int(number)],
    )
    return [Target(locator=locator, section=held) for locator, held in rows.fetchall()]


def parse_target(text: str, known: Mapping[str, Sections]) -> Target:
    """The target that ``text`` names: a locator, or ``locator#section``.

    A locator that the index does not have is kept as it is, to be reported.
    """
    whole = locators.as_locator(text)
    if whole in known:
        return Target(locator=whole)
    # Both a file name and a section may contain the separator.
    for match in re.finditer("#", text):
        name = locators.as_locator(text[: match.start()])
        if name in known:
            return Target(locator=name, section=text[match.end() :] or None)
    return Target(locator=whole)


def without(targets: Iterable[Target], excluded: Iterable[Target]) -> list[Target]:
    """``targets`` without those excluded, alone or with their document.

    Raises:
        LabelError: an exclusion that leaves out nothing, since the person who
            asked for it would not expect the label to be given.
    """
    targets = list(targets)
    left_out = set(excluded)
    members = {*targets, *(Target(locator=target.locator) for target in targets)}
    unknown = sorted(str(target) for target in left_out - members)
    if unknown:
        raise LabelError(f"to exclude, but not a member: {', '.join(unknown[:10])}")
    return [
        target
        for target in dict.fromkeys(targets)
        if target not in left_out and Target(locator=target.locator) not in left_out
    ]


def _labels_at(entry: Any, kind: str) -> list[str]:
    """The labels of one kind in an entry of ``assigned``."""
    if not isinstance(entry, dict):
        return []
    held = entry.get("topics")
    if kind == "concept":
        block = entry.get(SKOS_KEY)
        held = block.get(SUBJECT) if isinstance(block, dict) else None
    if isinstance(held, str):
        return [held]
    return [str(item) for item in held] if isinstance(held, list) else []


def _set_labels(entry: Any, kind: str, labels: list[str]) -> dict[str, Any]:
    """``entry`` with its labels of one kind replaced; an empty list goes away."""
    entry = dict(entry) if isinstance(entry, dict) else {}
    if kind == "topic":
        entry.pop("topics", None)
        return {"topics": labels, **entry} if labels else entry
    block = dict(entry.pop(SKOS_KEY, None) or {})
    block.pop(SUBJECT, None)
    if labels:
        block[SUBJECT] = labels
    return {**entry, SKOS_KEY: block} if block else entry


def _without_given(
    document: Path,
    sidematter: dict[Any, Any],
    targets: list[Target],
    known: Sections,
    kind: str,
    label: str,
) -> list[Target]:
    """The targets that do not have ``label`` from a person or the annotation.

    It reads the files, not the index, which may be older, and combines them as
    indexing does: the front matter wins over the sidematter, and a label of the
    document holds for its sections and its pages.
    """
    native = {}
    if document.suffix.lower() in _FRONT_MATTER_SUFFIXES:
        # As indexing does, accept a page that is not valid UTF-8.
        text = document.read_text(encoding="utf-8", errors="replace")
        native = read_front_matter(text)
    given = merge_native(native, without_assigned(sidematter), document.name)
    if label in _labels_at(given, kind):
        return []
    parts: dict[str, dict] = {}
    sections = given.get("sections")
    if known.sections and isinstance(sections, dict):
        named = {str(k): v for k, v in sections.items() if isinstance(v, dict)}
        parts, _ = resolve_sections(named, known.sections)
    if known.pages:
        pages = page_entries(given.get("pages"), document.name)
        parts |= {str(number): entry for number, entry in pages.items()}
    return [
        target
        for target in targets
        if target.section is None
        or label not in _labels_at(parts.get(target.section), kind)
    ]


def change_assigned(
    assigned: Any,
    targets: Iterable[Target],
    known: Sections,
    kind: str,
    label: str,
    remove: bool = False,
) -> dict[str, Any]:
    """The value of ``assigned`` with ``label`` added to, or taken from, targets."""
    result = dict(assigned) if isinstance(assigned, dict) else {}

    def changed(entry: Any) -> dict[str, Any]:
        held = _labels_at(entry, kind)
        if remove:
            labels = [item for item in held if item != label]
        else:
            labels = held if label in held else [*held, label]
        if labels == held:
            return entry if isinstance(entry, dict) else {}
        return _set_labels(entry, kind, labels)

    for target in targets:
        if target.section is None:
            result = changed(result)
            continue
        paged = target.section in known.pages
        place: str = "pages" if paged else "sections"
        name: str | int = int(target.section) if paged else target.section
        entries = dict(result.get(place) or {})
        entry = changed(entries.get(name))
        if entry:
            entries[name] = entry
        else:
            entries.pop(name, None)
        result.pop(place, None)
        if entries:
            result[place] = entries
    order = ("topics", SKOS_KEY, "sections", "pages")
    ranked = sorted(result, key=lambda key: order.index(key) if key in order else 9)
    return {key: result[key] for key in ranked}


def assign(
    folder: Path,
    known: Mapping[str, Sections],
    targets: Iterable[Target],
    kind: Literal["topic", "concept"],
    label: str,
    remove: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Add ``label`` to targets, or take it from them, in their sidematter files.

    A target that cannot be changed is reported, and the others go on.
    """
    by_document: dict[str, list[Target]] = {}
    for target in targets:
        by_document.setdefault(target.locator, []).append(target)
    changed: list[str] = []
    unchanged = 0
    skipped: list[dict[str, str]] = []
    for locator, wanted in by_document.items():
        try:
            valid = _reachable(folder, known, locator, wanted, skipped)
            if not valid:
                continue
            if _assign_one(folder, known[locator], valid, kind, label, remove, dry_run):
                changed.append(locator)
            else:
                unchanged += 1
        except (LabelError, OSError, UnicodeDecodeError) as error:
            reason = str(error) if isinstance(error, LabelError) else _os_reason(error)
            skipped.append({"target": locator, "reason": reason})
    return {
        "changed": len(changed),
        "documents": changed[:_LISTED],
        "unchanged": unchanged,
        "skipped": skipped[:_LISTED],
        "skipped_total": len(skipped),
    }


def _os_reason(error: Exception) -> str:
    if isinstance(error, OSError):
        return f"the file cannot be changed: {error.strerror or error}"
    return "the file is not UTF-8 text"


def _reachable(
    folder: Path,
    known: Mapping[str, Sections],
    locator: str,
    targets: list[Target],
    skipped: list[dict[str, str]],
) -> list[Target]:
    """The targets whose section exists, in a document that has a file.

    Raises:
        LabelError: the document has no file in the folder.
    """
    if locator not in known:
        raise LabelError("not a document of the index")
    parsed = locators.parse(locator)
    if parsed.scheme != locators.FILE_SCHEME:
        raise LabelError("not a file: this document was added by a program")
    path = folder / parsed.path
    if not path.is_file():
        raise LabelError("the file is gone: run index")
    if not is_inside(path, folder) or not is_inside(sidematter_path(path), folder):
        raise LabelError("the file is outside the folder of the documents")
    held = known[locator]
    valid = []
    for target in targets:
        if target.section is None or target.section in held.sections | held.pages:
            valid.append(target)
        elif target.section == "" and not held.sections | held.pages:
            # A document without headings is one section, without a name.
            valid.append(Target(locator=locator))
        elif target.section == "":
            reason = "text before the first heading: label the whole document"
            skipped.append({"target": locator, "reason": reason})
        else:
            skipped.append({"target": str(target), "reason": "no such section"})
    return valid


def _assign_one(
    folder: Path,
    known: Sections,
    targets: list[Target],
    kind: str,
    label: str,
    remove: bool,
    dry_run: bool,
) -> bool:
    """Change one sidematter file; tells whether it changes."""
    document = folder / locators.path_of(targets[0].locator)
    side = sidematter_path(document)
    text = read_text(side)
    sidematter = load_mapping(text)
    current = sidematter.get(ASSIGNED_KEY)
    if current is not None and not isinstance(current, dict):
        raise LabelError(f"the key {ASSIGNED_KEY!r} is used for something else")
    if not remove:
        targets = _without_given(document, sidematter, targets, known, kind, label)
    wanted = change_assigned(current, targets, known, kind, label, remove)
    if wanted == (current or {}):
        return False
    edited = set_block(text, ASSIGNED_KEY, wanted)
    if dry_run:
        return True
    if edited.strip():
        replace_file(side, edited)
    else:
        side.resolve().unlink()
    return True


def assigned_labels(
    folder: Path,
    kind: Literal["topic", "concept"],
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> Iterator[tuple[Path, str]]:
    """Every label of one kind in the ``assigned`` keys, with its document.

    A document that ``index`` leaves out by name, under ``rules``, is not listed.
    """
    files = list_files(folder, recursive)
    walk = RepositoryWalk(folder, rules or WalkRules(), entries=files)
    for side in files:
        if not side.name.endswith(SIDEMATTER_SUFFIX):
            continue
        document = side.with_name(side.name.removesuffix(SIDEMATTER_SUFFIX))
        if walk.reason(document) is not None:
            continue
        assigned = read_sidematter(document).get(ASSIGNED_KEY)
        if not isinstance(assigned, dict):
            continue
        entries = [assigned]
        for place in ("sections", "pages"):
            held = assigned.get(place)
            entries += held.values() if isinstance(held, dict) else []
        labels = [label for entry in entries for label in _labels_at(entry, kind)]
        for label in dict.fromkeys(labels):
            yield document, label
