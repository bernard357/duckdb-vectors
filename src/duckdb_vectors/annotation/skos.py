"""Concept subjects: the concepts of a SKOS scheme that each section is about.

``annotate`` writes them into the sidematter file of each document, beside the
contexts, breadcrumbs and notes::

    sections:
      storage/single-file:
        skos:
          subject:
            - kb:duckdb

A PDF file gets them per page, under ``pages.<n>.skos.subject``. A concept is
the subject of a section when the section's heading or body holds one of its
preferred, alternative or hidden labels (see :class:`~duckdb_vectors.skos.Matcher`).
Subjects are written as prefixed names of the scheme, in order of first match.

Matching is deterministic and needs no model, so every run rewrites the
subjects of every document and an unchanged folder yields unchanged files.
Page-level subjects, under the top-level ``skos.subject``, are written by people
and never touched. A section whose subjects the page's own front matter sets is
left out of the sidematter: the front matter owns it.
"""

import logging
from pathlib import Path
from typing import Any

from duckdb_vectors.annotation.documents import (
    documents,
    is_pdf,
    markdown_chunker,
    pdf_page_texts,
    read_front_matter,
    write_sidematter,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import (
    page_entries,
    read_sidematter,
    resolve_sections,
)
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.skos import SKOS_KEY, SUBJECT, Matcher, Scheme, subjects_of

logger = logging.getLogger(__name__)


def _names(scheme: Scheme, iris: list[str]) -> list[str]:
    return [scheme.compact(iri) for iri in iris]


def section_subjects(
    text: str, chunker: MarkdownChunker, scheme: Scheme, matcher: Matcher
) -> dict[str, list[str]]:
    """``{section_path: [subject, ...]}`` of one page; sections with none are
    left out. A path that the page repeats is described once."""
    found: dict[str, list[str]] = {}
    for section in chunker.outline(text):
        iris = matcher.find(f"{section.title}\n{section.body}")
        merged = found.setdefault(section.path, [])
        merged += [name for name in _names(scheme, iris) if name not in merged]
    return {path: names for path, names in found.items() if names}


def owned_sections(text: str, paths: list[str]) -> set[str]:
    """The sections whose subjects the page's front matter sets."""
    sections = read_front_matter(text).get("sections")
    if not isinstance(sections, dict):
        return set()
    entries = {
        str(key): value for key, value in sections.items() if isinstance(value, dict)
    }
    resolved, _ = resolve_sections(entries, paths)
    return {path for path, entry in resolved.items() if subjects_of(entry)}


def page_subjects(
    path: Path, chunker: MarkdownChunker, scheme: Scheme, matcher: Matcher
) -> dict[str, list[str]]:
    """The subjects to write to the sidematter of one Markdown page."""
    text = path.read_text(encoding="utf-8")
    derived = section_subjects(text, chunker, scheme, matcher)
    owned = owned_sections(text, [s.path for s in chunker.outline(text)])
    return {key: value for key, value in derived.items() if key not in owned}


def pdf_subjects(
    path: Path, scheme: Scheme, matcher: Matcher, chunking: dict | None = None
) -> dict[int, list[str]]:
    """``{page_number: [subject, ...]}`` of one PDF file; pages with none are
    left out."""
    found = {
        number: _names(scheme, matcher.find(text))
        for number, text in pdf_page_texts(path, chunking).items()
    }
    return {number: names for number, names in found.items() if names}


def _without_subjects(entry: Any) -> dict:
    """An entry with its ``skos.subject`` removed, and ``skos`` if left empty."""
    if not isinstance(entry, dict):
        return {}
    kept = dict(entry)
    block = kept.get(SKOS_KEY)
    if isinstance(block, dict):
        rest = {key: value for key, value in block.items() if key != SUBJECT}
        if rest:
            kept[SKOS_KEY] = rest
        else:
            kept.pop(SKOS_KEY)
    return kept


def merge_subjects(existing: Any, subjects: dict[Any, list[str]]) -> dict:
    """The ``sections`` or ``pages`` mapping with ``subjects`` in place of the
    old ones.

    Other keys of existing entries are kept; an entry left empty is dropped.
    New entries follow the existing ones, in document order.
    """
    merged: dict = {}
    if isinstance(existing, dict):
        for key, entry in existing.items():
            kept = _without_subjects(entry)
            if kept:
                merged[key] = kept
    for key, names in subjects.items():
        entry = merged.get(key, {})
        block = entry.get(SKOS_KEY) if isinstance(entry.get(SKOS_KEY), dict) else {}
        merged[key] = {**entry, SKOS_KEY: {**block, SUBJECT: names}}
    return merged


def _stored(meta: dict, key: str) -> dict[str, list[str]]:
    """The subjects stored under ``sections`` or ``pages`` of a sidematter."""
    entries = meta.get(key)
    if not isinstance(entries, dict):
        return {}
    stored = {str(name): subjects_of(entry) for name, entry in entries.items()}
    return {name: value for name, value in stored.items() if value}


def _derived(
    path: Path,
    chunker: MarkdownChunker,
    scheme: Scheme,
    matcher: Matcher,
    chunking: dict | None = None,
) -> tuple[str, dict]:
    """The key, ``sections`` or ``pages``, and the subjects of one document."""
    if is_pdf(path):
        return "pages", pdf_subjects(path, scheme, matcher, chunking)
    return "sections", page_subjects(path, chunker, scheme, matcher)


def _report_shared(matcher: Matcher) -> None:
    if matcher.shared:
        logger.warning(
            "%d labels are shared by several concepts and match none: %s",
            len(matcher.shared),
            ", ".join(matcher.shared),
        )


def apply_subjects(
    folder: Path,
    scheme: Scheme,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> int:
    """Write the subjects of every document of ``folder``; returns the
    sidematter files changed."""
    matcher = scheme.matcher()
    _report_shared(matcher)
    chunker = markdown_chunker(chunking)
    changed = 0
    try:
        for path in documents(folder, exclude, rules, recursive):
            key, subjects = _derived(path, chunker, scheme, matcher, chunking)
            existing = read_sidematter(path).get(key)
            if key == "pages":
                existing = page_entries(existing, str(path))
            merged = merge_subjects(existing, subjects)
            if key == "pages":
                merged = dict(sorted(merged.items()))
            changed += write_sidematter(path, {key: merged or None})
    finally:
        chunker.end_indexing()
    return changed


def concept_shares(
    folder: Path,
    scheme: Scheme,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> tuple[int, dict[str, int]]:
    """How many sections ``folder`` has, and how many of them each concept tags.

    Sections are counted as ``annotate`` sees them, the sections of Markdown
    pages and the pages of PDF files, and so are the concepts: from the labels
    of the scheme, whether or not ``annotate`` ran. Concepts that tag nothing
    are left out.
    """
    matcher = scheme.matcher()
    chunker = markdown_chunker(chunking)
    sections = 0
    counts: dict[str, int] = {}
    try:
        for path in documents(folder, exclude, rules, recursive):
            if is_pdf(path):
                sections += len(pdf_page_texts(path, chunking))
            else:
                text = path.read_text(encoding="utf-8")
                sections += len({s.path for s in chunker.outline(text)})
            _, subjects = _derived(path, chunker, scheme, matcher, chunking)
            for names in subjects.values():
                for name in names:
                    counts[name] = counts.get(name, 0) + 1
    finally:
        chunker.end_indexing()
    return sections, dict(sorted(counts.items(), key=lambda item: -item[1]))


def stale_subjects(
    folder: Path,
    scheme: Scheme,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[str]:
    """Documents whose stored subjects differ from those the scheme gives now."""
    matcher = scheme.matcher()
    chunker = markdown_chunker(chunking)
    stale = []
    try:
        for path in documents(folder, exclude, rules, recursive):
            key, subjects = _derived(path, chunker, scheme, matcher, chunking)
            wanted = {str(name): value for name, value in subjects.items()}
            if _stored(read_sidematter(path), key) != wanted:
                stale.append(path.relative_to(folder).as_posix())
    finally:
        chunker.end_indexing()
    return stale
