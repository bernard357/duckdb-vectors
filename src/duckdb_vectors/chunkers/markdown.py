"""Markdown-aware chunking powered by the DuckDB ``markdown`` extension.

The extension parses a document into heading-scoped sections. Each section
becomes one chunk, carrying its heading breadcrumb (``section_path``) as the
title so the embedded text keeps its context. Chunk ids are stable per source
position (``{source}:{position}``) so re-indexing a document upserts in place.

Sections longer than a soft word budget are split into word windows with a
small overlap, keeping each chunk near the target size for good embedding
differentiation.

The frontmatter may carry a reserved ``sections`` mapping from a section's
``section_path`` to metadata for that section only. It is merged into the
chunks of that section, so a curator can attach a tag, such as an offline
context string, to one part of a page instead of the whole page.

A sidematter file next to the page (``page.md.sidematter.yaml``) is merged into
the frontmatter before the sections are split, ``sections`` included. The
frontmatter wins on a collision, with a warning.

With ``footnotes="attach"``, the default, the definition of every called
footnote is taken out of the body before the sections are split, and each chunk
ends with the notes of the labels it calls (see
:mod:`duckdb_vectors.chunkers.footnotes`). ``"keep"`` indexes definitions where
they are written.
"""

import logging
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import duckdb
import yaml

from duckdb_vectors.chunkers.filesystem import (
    DOCUMENT_KEY,
    SECTION_KEY,
    FilesystemChunker,
    reserve,
)
from duckdb_vectors.chunkers.footnotes import (
    DEFAULT_NOTE_WORDS,
    Footnotes,
    extract_footnotes,
    notes_trailer,
)
from duckdb_vectors.chunkers.sidematter import (
    merge_native,
    read_sidematter,
    resolve_sections,
)
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.models import Chunk

DEFAULT_TARGET_WORDS = 300
DEFAULT_OVERLAP_WORDS = 40
MIN_CHARS = 1
FRONTMATTER_FENCE = "---"
SECTIONS_KEY = "sections"
FOOTNOTE_MODES = ("keep", "attach")

logger = logging.getLogger(__name__)


def _split_frontmatter(text: str) -> tuple[dict, str]:
    """Split a leading YAML frontmatter block from the body.

    Returns the parsed mapping and the body with the block stripped. If there
    is no block, the mapping is empty and the body is the original text. A
    block that fails to parse or does not yield a mapping is treated as
    ordinary body text (empty mapping, original text) so one malformed page
    never breaks indexing.
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != FRONTMATTER_FENCE:
        return {}, text
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r\n") != FRONTMATTER_FENCE:
            continue
        block = "".join(lines[1:index])
        try:
            parsed = yaml.safe_load(block)
        except yaml.YAMLError:
            return {}, text
        if not isinstance(parsed, dict):
            return {}, text
        return parsed, "".join(lines[index + 1 :])
    return {}, text


def _deep_merge(base: dict, extra: dict) -> dict:
    """Merge ``extra`` into a copy of ``base``; nested mappings merge too."""
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _split_sections(frontmatter: dict, source: str) -> tuple[dict, dict[str, dict]]:
    """Take the reserved ``sections`` mapping out of the page's frontmatter.

    Returns the page-level frontmatter and ``{section_path: metadata}``. A
    ``sections`` key that is not a mapping is ordinary page metadata and is left
    in place. An entry whose value is not a mapping is ignored with a warning.
    """
    sections = frontmatter.get(SECTIONS_KEY)
    if not isinstance(sections, dict):
        return frontmatter, {}
    page = {key: value for key, value in frontmatter.items() if key != SECTIONS_KEY}
    kept: dict[str, dict] = {}
    for path, metadata in sections.items():
        if isinstance(metadata, dict):
            kept[str(path)] = metadata
        else:
            logger.warning(
                "%s: sections entry %r is not a mapping and is ignored", source, path
            )
    return page, kept


def _headings(section_path: str, titles: dict[str, tuple[int, str]]) -> str:
    """The heading texts of a section, from the top heading down, joined by `` > ``.

    ``section_path`` is a slug chain; each prefix of it names an ancestor
    heading whose text is looked up in ``titles``. A prefix with no heading
    (never expected) falls back to its slug.
    """
    parts = section_path.split("/") if section_path else []
    texts = []
    for end in range(1, len(parts) + 1):
        prefix = "/".join(parts[:end])
        texts.append(titles.get(prefix, (0, parts[end - 1]))[1] or parts[end - 1])
    return " > ".join(texts)


def _fold_deep_sections(
    rows: list[tuple[str, int, str, str]], max_depth: int
) -> list[tuple[str, str, str]]:
    """Fold sections deeper than ``max_depth`` into their nearest open ancestor.

    ``rows`` are ``(section_path, level, title, body)`` in document order, where
    each body stops at the next heading of any level. A section of level at most
    ``max_depth`` opens a section of its own; a deeper one is appended to the
    last open section whose path is a prefix of its own, as its title line then
    its body, so the text under deep headings is indexed and stays readable. A
    deep section with no such ancestor (a page that starts at ``####``) opens a
    section of its own rather than being lost. Sections whose merged body is
    shorter than ``MIN_CHARS`` once stripped are left out.
    """
    sections: list[tuple[str, str, list[str]]] = []
    for section_path, level, title, body in rows:
        text = body.strip()
        if level > max_depth and sections:
            open_path, _, parts = sections[-1]
            if section_path.startswith(f"{open_path}/"):
                parts.extend(part for part in (title.strip(), text) if part)
                continue
        sections.append((section_path, title, [text] if text else []))
    merged = [(path, title, "\n\n".join(parts)) for path, title, parts in sections]
    return [item for item in merged if len(item[2]) >= MIN_CHARS]


def _document_title(page: dict, titles: dict[str, tuple[int, str]], source: str) -> str:
    """The page title: front matter ``title``, else the first H1, else file name."""
    declared = page.get("title")
    if declared is not None and str(declared).strip():
        return str(declared).strip()
    for level, title in titles.values():
        if level == 1 and title.strip():
            return title.strip()
    return Path(source).stem


class MarkdownChunker(FilesystemChunker):
    """Split markdown into heading-scoped chunks via the DuckDB extension.

    ``target_words`` is the soft upper bound per chunk; longer sections are
    windowed with ``overlap_words`` of overlap. ``max_depth`` bounds the
    heading level that opens a new section. ``footnotes`` is ``"attach"``, the
    default, or ``"keep"``; with ``"attach"``, each note in a chunk is cut to
    ``note_words`` words.

    As a :class:`~duckdb_vectors.chunkers.filesystem.FilesystemChunker`, it
    claims ``text/markdown`` files during a folder walk and reads each one in
    ``chunk_file``; the text-level ``chunk`` method stays available for direct
    text input and carries the windowing logic.
    """

    mimetypes = frozenset({"text/markdown"})

    def __init__(
        self,
        target_words: int = DEFAULT_TARGET_WORDS,
        overlap_words: int = DEFAULT_OVERLAP_WORDS,
        max_depth: int = 3,
        footnotes: str = "attach",
        note_words: int = DEFAULT_NOTE_WORDS,
    ) -> None:
        if footnotes not in FOOTNOTE_MODES:
            raise ValueError(f"footnotes is keep or attach, not {footnotes!r}")
        if note_words < 1:
            raise ValueError(f"note_words must be positive, not {note_words}")
        if not 1 <= max_depth <= 6:
            raise ValueError(f"max_depth is between 1 and 6, not {max_depth}")
        self._target_words = target_words
        self._overlap_words = overlap_words
        self._max_depth = max_depth
        self._footnotes = footnotes
        self._note_words = note_words
        self._connection: duckdb.DuckDBPyConnection | None = None

    @classmethod
    def from_variant(cls, variant: str | None) -> "MarkdownChunker":
        """A chunker from a variant such as ``footnotes=attach,max_depth=5``.

        Raises ``ValueError`` for an unknown key or a bad value.
        """
        options: dict = {}
        for item in filter(None, (variant or "").split(",")):
            key, _, value = item.partition("=")
            key = key.strip()
            if key == "footnotes":
                options[key] = value.strip()
            elif key in ("note_words", "max_depth"):
                options[key] = int(value)
            else:
                raise ValueError(f"unknown markdown chunker option {key!r}")
        return cls(**options)

    def _take_footnotes(self, body: str) -> tuple[str, Footnotes]:
        """The body and its notes, the notes taken out when attaching."""
        if self._footnotes != "attach":
            return body, Footnotes()
        return extract_footnotes(body)

    def _connect(self) -> duckdb.DuckDBPyConnection:
        """Return the pooled in-memory connection, loading the extension once.

        Opening a connection and loading the ``markdown`` extension cost about
        20 ms per file, roughly 85% of chunking time, so one connection is kept
        for every file in a run and closed in :meth:`end_indexing`.
        """
        if self._connection is None:
            con = duckdb.connect()
            con.execute("INSTALL markdown FROM community")
            con.execute("LOAD markdown")
            self._connection = con
        return self._connection

    def end_indexing(self) -> None:
        """Close the pooled connection at the end of an indexing run."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        super().end_indexing()

    def _sections(self, text: str) -> list[tuple[str, str, str]]:
        """Parse into (section_path, title, body_text), in document order."""
        return self._parse(text)[0]

    def _parse(
        self, text: str
    ) -> tuple[list[tuple[str, str, str]], dict[str, tuple[int, str]]]:
        """Parse into the sections and the ``{section_path: (level, title)}`` of
        every heading, including those whose own body is empty.

        The parser reads from a path, so the text is staged to a temp file for
        the duration of the parse. The parse runs on the pooled connection.
        """
        con = self._connect()
        directory = tempfile.mkdtemp(prefix="duckdb_vectors_")
        path = os.path.join(directory, "document.md")
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            rows = con.execute(
                """
                SELECT COALESCE(section_path, '') AS section_path,
                       level,
                       COALESCE(title, '') AS title,
                       COALESCE(md_to_text(content), '') AS body
                FROM read_markdown_sections(?)
                WHERE level >= 1
                ORDER BY start_line
                """,
                [path],
            ).fetchall()
        finally:
            try:
                os.remove(path)
                os.rmdir(directory)
            except OSError:
                pass
        titles: dict[str, tuple[int, str]] = {}
        for section_path, level, title, _ in rows:
            titles.setdefault(section_path, (level, title))
        return _fold_deep_sections(rows, self._max_depth), titles

    def sections(self, text: str) -> list[tuple[str, str, str]]:
        """Return ``(section_path, title, body)`` of a page, frontmatter removed.

        These are the sections :meth:`chunk` cuts into chunks, in page order,
        before windowing; the ``section_path`` is the key a ``sections`` entry
        of the frontmatter must use. Sections with an empty body are skipped.
        """
        _, body_text = _split_frontmatter(text)
        body_text, _ = self._take_footnotes(body_text)
        return [item for item in self._sections(body_text) if item[2]]

    def _windows(self, body: str) -> list[str]:
        """Split a long body into overlapping word windows."""
        return split_windows(body, self._target_words, self._overlap_words)

    def chunk(
        self, text: str, source: str, sidematter: dict | None = None
    ) -> list[Chunk]:
        """Return heading-scoped, size-bounded chunks for one document.

        A leading YAML frontmatter block is parsed and merged into every
        chunk's metadata; the reserved ``section_path`` key always wins over
        frontmatter keys of the same name. The entry of the reserved
        ``sections`` mapping whose key is a chunk's ``section_path`` is merged
        on top, for that section's chunks only; the mapping itself is not
        copied into chunk metadata, and a key that matches no section is
        reported as a warning. ``sidematter`` is merged into the frontmatter first,
        which wins on a collision.
        """
        frontmatter, body_text = _split_frontmatter(text)
        if sidematter:
            frontmatter = merge_native(frontmatter, sidematter, source)
        page, per_section = _split_sections(frontmatter, source)
        body_text, footnotes = self._take_footnotes(body_text)
        parsed, titles = self._parse(body_text)
        document_title = _document_title(page, titles, source)
        section_paths = [path for path, _, body in parsed if body]
        per_section, unknown = resolve_sections(per_section, section_paths)
        chunks: list[Chunk] = []
        position = 0
        for section_path, title, body in parsed:
            if not body:
                continue
            base = _deep_merge(page, per_section.get(section_path, {}))
            for window in self._windows(body):
                if footnotes:
                    window += notes_trailer(window, title, footnotes, self._note_words)
                metadata = {**base, "section_path": section_path}
                reserve(metadata, DOCUMENT_KEY, {"title": document_title})
                reserve(
                    metadata,
                    SECTION_KEY,
                    {"headings": _headings(section_path, titles)},
                )
                chunks.append(
                    Chunk(
                        chunk_id=f"{source}:{position}",
                        text=window,
                        source=source,
                        position=position,
                        title=title or section_path,
                        metadata=metadata,
                    )
                )
                position += 1
        if unknown:
            logger.warning(
                "%s: %d sections entries match no section: %s",
                source,
                len(unknown),
                ", ".join(unknown),
            )
        return chunks

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read a markdown file and yield its chunks.

        Reads with ``errors="replace"`` exactly as the folder indexer did, then
        delegates to the text-level ``chunk`` so output is byte-identical. The
        placeholder ``source`` given here is overwritten by
        :meth:`FilesystemChunker.chunk_folder` with the folder-relative path.
        """
        text = path.read_text(encoding="utf-8", errors="replace")
        yield from self.chunk(text, source=str(path), sidematter=read_sidematter(path))
