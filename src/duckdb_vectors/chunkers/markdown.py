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

Footnote definitions are indexed where they are written. The ``breadcrumbs``
and ``notes`` of a section are derived by ``annotate`` from :meth:`outline`,
written to the sidematter, and merged here like any other ``sections`` entry.
"""

import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path

import duckdb
import yaml
from pydantic import BaseModel

from duckdb_vectors import extensions
from duckdb_vectors.chunkers.filesystem import (
    DOCUMENT_KEY,
    FilesystemChunker,
    reserve,
)
from duckdb_vectors.chunkers.footnotes import CALL
from duckdb_vectors.chunkers.sidematter import (
    merge_native,
    read_sidematter,
    resolve_sections,
    union_subjects,
    union_topics,
    with_subjects,
    with_topics,
    without_assigned,
)
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.models import Chunk

DEFAULT_TARGET_WORDS = 300
DEFAULT_OVERLAP_WORDS = 0
MIN_CHARS = 1
FRONTMATTER_FENCE = "---"
FRONTMATTER_SCAN_LIMIT = 1024 * 1024
"""How far into a file the frontmatter is searched before the rest is body."""
SECTIONS_KEY = "sections"
REMOVED_OPTIONS = {
    "footnotes": (
        "footnote options are gone: notes are derived by annotate into the "
        "notes attribute; project them with suffix.fields, such as "
        "'notes: $.notes'"
    ),
    "note_words": (
        "note_words is gone: notes are derived by annotate into the notes "
        "attribute, uncapped; project them with suffix.fields"
    ),
}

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


class Section(BaseModel):
    """One section of a page, as :meth:`MarkdownChunker.outline` gives it.

    ``breadcrumbs`` holds the heading titles from the top of the page down to
    the heading that opens the section, note calls removed.
    """

    path: str
    title: str
    body: str
    breadcrumbs: list[str]


def _breadcrumbs(section_path: str, titles: dict[str, tuple[int, str]]) -> list[str]:
    """The heading titles of a section and its ancestors, from the top down.

    ``section_path`` is a slug chain; each prefix of it names an ancestor
    heading whose title is looked up in ``titles``. A prefix with no heading
    (never expected) falls back to its slug. Note calls are removed.
    """
    parts = section_path.split("/") if section_path else []
    lines = []
    for end in range(1, len(parts) + 1):
        prefix = "/".join(parts[:end])
        title = titles.get(prefix, (0, ""))[1] or parts[end - 1]
        line = " ".join(CALL.sub("", title).split())
        if line:
            lines.append(line)
    return lines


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
    heading level that opens a new section.

    As a :class:`~duckdb_vectors.chunkers.filesystem.FilesystemChunker`, it
    claims ``text/markdown`` files during a folder walk and reads each one in
    ``chunk_file``; the text-level ``chunk`` method stays available for direct
    text input and carries the windowing logic.
    """

    mimetypes = frozenset({"text/markdown"})
    options = frozenset({"max_depth", "overlap_words"})
    parallel_safe = True
    """The shared connection is read-only, and each thread gets its own cursor."""

    def __init__(
        self,
        target_words: int = DEFAULT_TARGET_WORDS,
        overlap_words: int = DEFAULT_OVERLAP_WORDS,
        max_depth: int = 3,
    ) -> None:
        if not 1 <= max_depth <= 6:
            raise ValueError(f"max_depth is between 1 and 6, not {max_depth}")
        if not 0 <= overlap_words < target_words:
            raise ValueError("overlap_words must be between 0 and target_words")
        self._target_words = target_words
        self._overlap_words = overlap_words
        self._max_depth = max_depth
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._cursors: dict[int, duckdb.DuckDBPyConnection] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_variant(cls, variant: str | None) -> "MarkdownChunker":
        """A chunker from a variant such as ``max_depth=5``.

        Raises ``ValueError`` for an unknown key or a bad value; a removed
        option names its replacement.
        """
        options: dict = {}
        for item in filter(None, (variant or "").split(",")):
            key, _, value = item.partition("=")
            key = key.strip()
            if key in REMOVED_OPTIONS:
                raise ValueError(REMOVED_OPTIONS[key])
            if key in ("max_depth", "overlap_words"):
                options[key] = int(value)
            else:
                raise ValueError(f"unknown markdown chunker option {key!r}")
        return cls(**options)

    def _connect(self) -> duckdb.DuckDBPyConnection:
        """Return this thread's connection, loading the extension once per run.

        Opening a connection and loading the ``markdown`` extension cost about
        20 ms per file, roughly 85% of chunking time, so the extension is
        loaded once on the run's root connection and each thread reads through
        its own cursor - a connection to the same in-memory database, so the
        loaded extension is shared - and the cursors are closed in
        :meth:`end_indexing`. The queries only read, so concurrent cursors do
        not contend on a write.
        """
        ident = threading.get_ident()
        with self._lock:
            con = self._cursors.get(ident)
            if con is not None:
                return con
            if self._connection is None:
                root = extensions.connect()
                root.execute("INSTALL markdown FROM community")
                root.execute("LOAD markdown")
                self._connection = root
            con = self._connection.cursor()
            self._cursors[ident] = con
            return con

    def end_indexing(self) -> None:
        """Close the pooled connections at the end of an indexing run."""
        with self._lock:
            for con in self._cursors.values():
                con.close()
            self._cursors.clear()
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
        directory = tempfile.mkdtemp(prefix="duckdb_vectors_")
        path = os.path.join(directory, "document.md")
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            return self._query(Path(path))
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def _query(
        self, path: Path
    ) -> tuple[list[tuple[str, str, str]], dict[str, tuple[int, str]]]:
        """Parse the markdown file at ``path`` on the pooled connection.

        Returns the folded sections and the ``{section_path: (level, title)}``
        of every heading, including those whose own body is empty.
        """
        con = self._connect()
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
            [str(path)],
        ).fetchall()
        titles: dict[str, tuple[int, str]] = {}
        for section_path, level, title, _ in rows:
            titles.setdefault(section_path, (level, title))
        return _fold_deep_sections(rows, self._max_depth), titles

    def _stage(self, path: Path) -> tuple[dict, Path, str | None]:
        """The frontmatter of ``path`` and a file holding its markdown body.

        The body file is ``path`` itself when the page has no frontmatter, so
        the parser reads the document in place. Otherwise the body is streamed
        to a temporary file, frontmatter removed, without holding the document
        in memory; the temporary directory is returned for the caller to
        remove. A frontmatter block that does not close within
        :data:`FRONTMATTER_SCAN_LIMIT` bytes is body text, as an unclosed block
        is for :func:`_split_frontmatter`.
        """
        with path.open(encoding="utf-8", errors="replace") as source:
            first = source.readline()
            if first.rstrip("\r\n") != FRONTMATTER_FENCE:
                return {}, path, None
            head = [first]
            scanned = len(first)
            while scanned <= FRONTMATTER_SCAN_LIMIT:
                line = source.readline()
                if not line:
                    break
                head.append(line)
                scanned += len(line)
                if line.rstrip("\r\n") != FRONTMATTER_FENCE:
                    continue
                block = "".join(head[1:-1])
                try:
                    parsed = yaml.safe_load(block)
                except yaml.YAMLError:
                    parsed = None
                if isinstance(parsed, dict):
                    directory = tempfile.mkdtemp(prefix="duckdb_vectors_")
                    target = Path(directory) / "document.md"
                    with target.open("w", encoding="utf-8") as sink:
                        shutil.copyfileobj(source, sink)
                    return parsed, target, directory
                break
            directory = tempfile.mkdtemp(prefix="duckdb_vectors_")
            target = Path(directory) / "document.md"
            with target.open("w", encoding="utf-8") as sink:
                sink.write("".join(head))
                shutil.copyfileobj(source, sink)
            return {}, target, directory

    def outline(self, text: str) -> list[Section]:
        """The sections of a page, frontmatter removed, with their breadcrumbs.

        This is the one boundary function: :meth:`chunk` cuts these sections
        into windows, and ``annotate`` writes contexts, breadcrumbs and notes
        for them. They come in page order; ``max_depth`` bounds the headings
        that open a section and deeper ones are folded into their parent. The
        ``path`` is the key a ``sections`` entry must use. Sections with an
        empty body are skipped.
        """
        _, body_text = _split_frontmatter(text)
        parsed, titles = self._parse(body_text)
        return [
            Section(
                path=path,
                title=title,
                body=body,
                breadcrumbs=_breadcrumbs(path, titles),
            )
            for path, title, body in parsed
            if body
        ]

    def sections(self, text: str) -> list[tuple[str, str, str]]:
        """Return ``(section_path, title, body)`` of :meth:`outline`."""
        return [(item.path, item.title, item.body) for item in self.outline(text)]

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
        parsed, titles = self._parse(body_text)
        return self._build(parsed, titles, frontmatter, source, sidematter)

    def _build(
        self,
        parsed: list[tuple[str, str, str]],
        titles: dict[str, tuple[int, str]],
        frontmatter: dict,
        source: str,
        sidematter: dict | None = None,
    ) -> list[Chunk]:
        """Turn parsed sections into chunks, merging page and section metadata."""
        if sidematter:
            frontmatter = merge_native(frontmatter, sidematter, source)
        page, per_section = _split_sections(frontmatter, source)
        document_title = _document_title(page, titles, source)
        section_paths = [path for path, _, body in parsed if body]
        per_section, unknown = resolve_sections(per_section, section_paths)
        chunks: list[Chunk] = []
        position = 0
        for section_path, title, body in parsed:
            if not body:
                continue
            entry = per_section.get(section_path, {})
            base = with_topics(
                with_subjects(_deep_merge(page, entry), union_subjects(page, entry)),
                union_topics(page, entry),
            )
            for window in self._windows(body):
                metadata = {**base, "section_path": section_path}
                reserve(metadata, DOCUMENT_KEY, {"title": document_title})
                chunks.append(
                    Chunk(
                        chunk_id=f"{source}:{position}",
                        text=window,
                        locator=source,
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

        Reads with ``errors="replace"`` exactly as the folder indexer did, but
        streams the document to the parser instead of holding it in memory, and
        produces the same chunks as the text-level ``chunk``. The placeholder
        ``source`` given here is overwritten by
        :meth:`FilesystemChunker.chunk_folder` with the folder-relative path.
        """
        frontmatter, body, directory = self._stage(path)
        try:
            parsed, titles = self._query(body)
        finally:
            if directory is not None:
                shutil.rmtree(directory, ignore_errors=True)
        yield from self._build(
            parsed,
            titles,
            frontmatter,
            str(path),
            without_assigned(read_sidematter(path)),
        )
