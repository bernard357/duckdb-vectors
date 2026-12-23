"""Sidematter: a YAML file next to a document, with metadata about it.

``report.md`` pairs with ``report.md.sidematter.yaml``, and ``report.pdf`` with
``report.pdf.sidematter.yaml``. The full document name is kept, so two
documents that differ only by extension never share a file. The chunkers read
the file and merge it into the metadata of the document, so tags written by
models or scripts need not touch the document, and a format with no front
matter, such as PDF, can still carry them.

The native metadata of a document wins: when a key path holds a different value
in both places, the native value is kept and a warning names the document and
the key path.
"""

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

SIDEMATTER_SUFFIX = ".sidematter.yaml"
# The concepts a page, a section or a PDF page is about: ``skos.subject``.
SKOS_KEY = "skos"
SUBJECT = "subject"
# The topics of a page, a section or a PDF page, from ``.topics.yaml``.
TOPICS_KEY = "topics"
# The labels that the MCP tool ``assign_labels`` writes, apart from the others.
ASSIGNED_KEY = "assigned"

logger = logging.getLogger(__name__)


def sidematter_path(document: Path) -> Path:
    """The path of the sidematter file that pairs with ``document``."""
    return document.with_name(document.name + SIDEMATTER_SUFFIX)


def read_sidematter(document: Path) -> dict:
    """The sidematter mapping of ``document``, or ``{}`` when there is none.

    A file that does not parse, or does not hold a mapping, is ignored with a
    warning, so one malformed file never breaks indexing. An impossible value,
    such as the date ``2026-13-45``, does not parse either.
    """
    path = sidematter_path(document)
    if not path.is_file():
        return {}
    try:
        parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, ValueError):  # a wrong encoding is a ValueError
        logger.warning("%s: sidematter does not parse and is ignored", path)
        return {}
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        logger.warning("%s: sidematter is not a mapping and is ignored", path)
        return {}
    return parsed


def without_assigned(sidematter: dict) -> dict:
    """``sidematter`` without the assigned labels, which are not metadata.

    A value that is not a mapping is one of the owner, and stays.
    """
    if not isinstance(sidematter.get(ASSIGNED_KEY), dict):
        return sidematter
    return {key: value for key, value in sidematter.items() if key != ASSIGNED_KEY}


class Assigned:
    """The labels assigned to one document, to its sections and to its pages.

    They add to the labels that the document and its sidematter give, for every
    format, and never replace one.
    """

    def __init__(self, mapping: Any = None) -> None:
        whole = mapping if isinstance(mapping, dict) else {}
        self._whole = whole
        sections = whole.get("sections")
        self._sections = sections if isinstance(sections, dict) else {}
        self._slugs: dict[str, list[str]] = {}
        for key in self._sections:
            self._slugs.setdefault(normalize_slug(str(key)), []).append(key)
        pages = whole.get("pages")
        self._pages = (
            {str(key): entry for key, entry in pages.items()}
            if isinstance(pages, dict)
            else {}
        )

    @classmethod
    def of(cls, document: Path) -> "Assigned":
        """The labels assigned to the document at ``document``."""
        path = sidematter_path(document)
        try:
            if not path.is_file() or ASSIGNED_KEY.encode() not in path.read_bytes():
                return cls()
        except OSError:
            return cls()
        return cls(read_sidematter(document).get(ASSIGNED_KEY))

    def _entries(self, metadata: dict) -> list[dict]:
        entries = [self._whole]
        section = metadata.get("section_path")
        if isinstance(section, str) and self._sections:
            key = section
            if key not in self._sections:
                slug = normalize_slug(section)
                named = self._slugs.get(slug, []) if slug else []
                key = named[0] if len(named) == 1 else ""
            entries.append(self._sections.get(key, {}))
        if "page" in metadata:
            entries.append(self._pages.get(str(metadata["page"]), {}))
        return [entry for entry in entries if isinstance(entry, dict)]

    def add_to(self, metadata: dict) -> dict:
        """``metadata`` of a chunk, with the labels assigned to it added."""
        if not self._whole:
            return metadata
        added: dict = {TOPICS_KEY: [], SKOS_KEY: {SUBJECT: []}}
        for entry in self._entries(metadata):
            added[TOPICS_KEY] += _topics(entry)
            added[SKOS_KEY][SUBJECT] += _subjects(entry)
        if added[TOPICS_KEY]:
            metadata = with_topics(metadata, union_topics(metadata, added))
        if added[SKOS_KEY][SUBJECT]:
            metadata = with_subjects(metadata, union_subjects(metadata, added))
        return metadata


def normalize_slug(path: str) -> str:
    """Reduce a section path to its letters and digits, folded to lower case.

    The chunker writes slugs such as ``skill.md-only`` and ``duckdbs3``, while
    sidematter producers write ``skill-md-only`` and ``duckdb-s3``. Comparing
    the normalized forms lets both conventions name the same section.
    """
    return "".join(char for char in path.lower() if char.isalnum())


def resolve_sections(
    entries: dict[str, dict], paths: Iterable[str]
) -> tuple[dict[str, dict], list[str]]:
    """Map section entries onto real section paths.

    Exact keys win. A key that differs only in punctuation is matched when its
    normalized form names exactly one section; an exact entry wins over such
    a match where both write the same value. Keys that match no section, or
    that match several after normalization, are returned as ``unknown`` and
    their metadata is not applied.
    """
    available = set(paths)
    by_slug: dict[str, list[str]] = {}
    for path in available:
        by_slug.setdefault(normalize_slug(path), []).append(path)
    resolved = {key: entries[key] for key in entries if key in available}
    unknown: list[str] = []
    for key in sorted(set(entries) - available):
        slug = normalize_slug(key)
        candidates = by_slug.get(slug, []) if slug else []
        if len(candidates) != 1:
            unknown.append(key)
            continue
        target = candidates[0]
        resolved[target] = deep_merge(entries[key], resolved.get(target, {}))
    return resolved, sorted(unknown)


def deep_merge(base: dict, extra: dict) -> dict:
    """Merge ``extra`` into a copy of ``base``; ``extra`` wins, mappings merge."""
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def merge_native(native: dict, sidematter: dict, source: str, _path: str = "") -> dict:
    """Merge ``sidematter`` into a copy of ``native``; native values win.

    Nested mappings merge key by key. Where both hold a different value for the
    same key path, the native value is kept and a warning is logged.
    """
    merged = dict(native)
    for key, value in sidematter.items():
        where = f"{_path}.{key}" if _path else str(key)
        if key not in merged:
            merged[key] = value
        elif isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = merge_native(merged[key], value, source, where)
        elif merged[key] != value:
            logger.warning(
                "%s: %s differs in the sidematter; the native value is kept",
                source,
                where,
            )
    return merged


def union_subjects(page: dict, entry: dict) -> list[str] | None:
    """The ``skos.subject`` of a chunk: those of the page, then those of its
    section or PDF page, without duplicates; ``None`` when neither has any.

    Merging a section entry replaces the page list, as it does for any list, so
    the chunkers call this on the two mappings before they are merged.
    """
    names = [*_subjects(page), *_subjects(entry)]
    return list(dict.fromkeys(names)) or None


def with_subjects(metadata: dict, subjects: list[str] | None) -> dict:
    """``metadata`` with ``skos.subject`` set to ``subjects``, when there are any.

    The ``skos`` mapping is copied, so chunks never share it.
    """
    if subjects is None:
        return metadata
    block = metadata.get(SKOS_KEY)
    kept = block if isinstance(block, dict) else {}
    return {**metadata, SKOS_KEY: {**kept, SUBJECT: subjects}}


def union_topics(page: dict, entry: dict) -> list[str] | None:
    """The ``topics`` of a chunk: those of the page, then those of its section
    or PDF page, without duplicates; ``None`` when neither has any.

    Like :func:`union_subjects`, a section adds to the page rather than
    replacing it, so the chunkers call this before the two mappings are merged.
    """
    names = [*_topics(page), *_topics(entry)]
    return list(dict.fromkeys(names)) or None


def with_topics(metadata: dict, topics: list[str] | None) -> dict:
    """``metadata`` with ``topics`` set to ``topics``, when there are any."""
    if topics is None:
        return metadata
    return {**metadata, TOPICS_KEY: topics}


def _names(value: Any) -> list[str]:
    """A list of names from a list, or from one name."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [
        str(item).strip() for item in value if item is not None and str(item).strip()
    ]


def _subjects(metadata: Any) -> list[str]:
    """The ``skos.subject`` list of a mapping: a list, or one name."""
    block = metadata.get(SKOS_KEY) if isinstance(metadata, dict) else None
    return _names(block.get(SUBJECT) if isinstance(block, dict) else None)


def _topics(metadata: Any) -> list[str]:
    """The ``topics`` list of a mapping: a list, or one label."""
    return _names(metadata.get(TOPICS_KEY) if isinstance(metadata, dict) else None)


def orphans(
    folder: Path,
    recursive: bool = True,
    entries: list[Path] | None = None,
) -> list[Path]:
    """Sidematter files under ``folder`` whose document does not exist.

    ``entries``, when given, is the file listing of the run: the check then
    uses that set instead of globbing the tree and stat-ing each document.
    """
    if entries is not None:
        known = set(entries)
        return [
            path
            for path in entries
            if path.name.endswith(SIDEMATTER_SUFFIX)
            and path.with_name(path.name[: -len(SIDEMATTER_SUFFIX)]) not in known
        ]
    pattern = f"**/*{SIDEMATTER_SUFFIX}" if recursive else f"*{SIDEMATTER_SUFFIX}"
    return [
        path
        for path in sorted(Path(folder).glob(pattern))
        if path.is_file()
        and not path.with_name(path.name[: -len(SIDEMATTER_SUFFIX)]).exists()
    ]


def page_entries(mapping: Any, source: str) -> dict[int, dict]:
    """The ``pages`` mapping of a PDF sidematter as ``{page_number: entry}``.

    A key may be an integer or text that reads as one. An entry that is not a
    mapping, or a key that is not a page number, is ignored with a warning.
    """
    if not isinstance(mapping, dict):
        return {}
    entries: dict[int, dict] = {}
    for key, entry in mapping.items():
        try:
            number = int(str(key))
        except ValueError:
            logger.warning("%s: pages key %r is not a page number", source, key)
            continue
        if isinstance(entry, dict):
            entries[number] = entry
        else:
            logger.warning("%s: pages entry %r is not a mapping", source, key)
    return entries
