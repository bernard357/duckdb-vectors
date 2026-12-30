"""Section attributes: the breadcrumbs and the notes of every section of a page.

``annotate`` writes them into the sidematter file of each Markdown page, beside
the contexts, under the reserved ``sections`` mapping::

    sections:
      setup/retries:
        breadcrumbs: |-
          Setup
          Retries
        notes: |-
          [^retry]: Retries stop after three attempts ...

The sections are those of :meth:`MarkdownChunker.outline`, the boundary
function of the index, so the attributes describe the chunks that are indexed.
``breadcrumbs`` holds the heading titles from the top of the page down to the
heading that opens the section, one per line. ``notes`` holds one
``[^label]: text`` line for every note that the heading or the body of the
section calls, and for every note those notes call, in order of first call.

Derivation is deterministic and needs no model, so every run rewrites the
attributes of every page and an unchanged page yields an unchanged file. A
value that the page's own front matter sets is never written to the
sidematter: the front matter owns it, and it prevails at chunking.
"""

from pathlib import Path

from duckdb_vectors.annotation.documents import (
    markdown_chunker,
    pages,
    read_front_matter,
    split_front_matter,
    write_sidematter,
)
from duckdb_vectors.chunkers.footnotes import DEFINITION, extract_footnotes, labels_in
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import read_sidematter, resolve_sections
from duckdb_vectors.indexing import WalkRules

BREADCRUMBS = "breadcrumbs"
NOTES = "notes"
ATTRIBUTES = (BREADCRUMBS, NOTES)


def _calling_text(body: str) -> str:
    """The body without its definition lines, so a definition is not a call."""
    return "\n".join(
        line for line in body.splitlines() if not DEFINITION.match(line.strip())
    )


def section_attributes(
    text: str, chunker: MarkdownChunker
) -> dict[str, dict[str, str]]:
    """``{section_path: {"breadcrumbs": ..., "notes": ...}}`` of one page.

    An empty value is left out, and so is a section with no value. A path that
    the page repeats is described once, its bodies joined.
    """
    _, body = _front_and_body(text)
    _, footnotes = extract_footnotes(body)
    crumbs: dict[str, list[str]] = {}
    calls: dict[str, list[str]] = {}
    for section in chunker.outline(text):
        crumbs.setdefault(section.path, section.breadcrumbs)
        calls.setdefault(section.path, [section.title]).append(
            _calling_text(section.body)
        )
    result: dict[str, dict[str, str]] = {}
    for path, lines in crumbs.items():
        entry: dict[str, str] = {}
        if lines:
            entry[BREADCRUMBS] = "\n".join(lines)
        labels = labels_in(" ".join(calls[path]), footnotes)
        if labels:
            entry[NOTES] = "\n".join(
                f"[^{label}]: {footnotes.notes[label]}" for label in labels
            )
        if entry:
            result[path] = entry
    return result


def _front_and_body(text: str) -> tuple[dict, str]:
    """The parsed front matter and the body of a page."""
    _, body = split_front_matter(text)
    return read_front_matter(text), body


def owned_by_front_matter(text: str, paths: list[str]) -> dict[str, set[str]]:
    """The attributes that the page's front matter sets, per section path.

    Keys of the front matter ``sections`` mapping are matched to ``paths`` the
    way the chunker matches them, punctuation aside.
    """
    front, _ = _front_and_body(text)
    sections = front.get("sections")
    if not isinstance(sections, dict):
        return {}
    entries = {
        str(key): value for key, value in sections.items() if isinstance(value, dict)
    }
    resolved, _ = resolve_sections(entries, paths)
    return {
        path: {key for key in ATTRIBUTES if key in entry}
        for path, entry in resolved.items()
        if any(key in entry for key in ATTRIBUTES)
    }


def page_attributes(text: str, chunker: MarkdownChunker) -> dict[str, dict[str, str]]:
    """The attributes to write to the sidematter of one page.

    Those that the front matter owns are left out.
    """
    derived = section_attributes(text, chunker)
    owned = owned_by_front_matter(text, list(derived))
    result: dict[str, dict[str, str]] = {}
    for path, entry in derived.items():
        kept = {
            key: value
            for key, value in entry.items()
            if key not in owned.get(path, set())
        }
        if kept:
            result[path] = kept
    return result


def merge_attributes(existing: object, attributes: dict[str, dict[str, str]]) -> dict:
    """The ``sections`` mapping with ``attributes`` in place of the old ones.

    Other keys of existing entries, such as ``retrieval``, are kept; an entry
    left empty is dropped. New entries follow the existing ones, in page order.
    """
    merged: dict = {}
    if isinstance(existing, dict):
        for path, entry in existing.items():
            if not isinstance(entry, dict):
                continue
            kept = {key: value for key, value in entry.items() if key not in ATTRIBUTES}
            if kept:
                merged[str(path)] = kept
    for path, values in attributes.items():
        merged[path] = {**merged.get(path, {}), **values}
    return merged


def _stored(meta: dict) -> dict[str, dict[str, str]]:
    """The attributes stored in a sidematter mapping."""
    sections = meta.get("sections")
    if not isinstance(sections, dict):
        return {}
    result: dict[str, dict[str, str]] = {}
    for path, entry in sections.items():
        if not isinstance(entry, dict):
            continue
        values = {key: entry[key] for key in ATTRIBUTES if key in entry}
        if values:
            result[str(path)] = values
    return result


def _attributes_of(path: Path, chunking: dict | None) -> dict[str, dict[str, str]]:
    chunker = markdown_chunker(chunking)
    try:
        return page_attributes(path.read_text(encoding="utf-8"), chunker)
    finally:
        chunker.end_indexing()


def apply_attributes(
    folder: Path,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> int:
    """Write the attributes of every Markdown page of ``folder``; returns the
    sidematter files changed.
    """
    changed = 0
    for path in pages(folder, exclude, rules, recursive):
        attributes = _attributes_of(path, chunking)
        merged = merge_attributes(read_sidematter(path).get("sections"), attributes)
        changed += write_sidematter(path, {"sections": merged or None})
    return changed


def stale_attributes(
    folder: Path,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[str]:
    """Pages whose stored attributes differ from those derived from the text."""
    stale = []
    for path in pages(folder, exclude, rules, recursive):
        if _stored(read_sidematter(path)) != _attributes_of(path, chunking):
            stale.append(path.relative_to(folder).as_posix())
    return stale
