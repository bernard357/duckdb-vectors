"""Structure-aware chunking of XML documents.

A document is streamed with the standard library expat parser, never built as
a tree. An element whose local name is in ``section_tags`` opens one chunk:
its own text, plus the text of its non-section descendants, is emitted when
the element ends. A section nested inside another is emitted on its own and
its text is left out of the ancestor, so every word is indexed once. Deeper
than ``max_depth``, a section folds into its nearest kept ancestor, as
Markdown headings do.

Each section chunk carries the reserved ``element_path`` and ``tag`` metadata;
the base walk adds ``document.path``. Text outside any section, a document
with no section element, and a document that does not parse fall back to plain
text windows, so a configuration file or a broken export stays searchable.

Entity declarations are refused and external entities are never fetched, so an
untrusted document cannot expand a billion laughs or read a local file.

    >>> resolve_chunker("xml:section_tags=sec|chapter,max_depth=2")
"""

import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from xml.parsers import expat

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.models import Chunk

DEFAULT_SECTION_TAGS = ("sec", "section", "chapter", "div")
"""Element local names that open a chunk by default."""

DEFAULT_MAX_DEPTH = 6
"""Deepest section nesting kept as its own chunk; a deeper one folds."""

DEFAULT_TARGET_WORDS = 300
"""Soft word budget of a chunk."""

DEFAULT_OVERLAP_WORDS = 0
"""Words shared by two consecutive windows of a long section."""

_XML_ENCODING = re.compile(rb"^\s*<\?xml[^>]*encoding=[\"']([^\"']+)[\"']")
_DEFAULT_ENCODING = "utf-8"


class _RefusedXml(ValueError):
    """Raised when a document declares entities or external data."""


class _OpenSection:
    """The text collected for one open section element."""

    __slots__ = ("order", "parts", "path", "tag")

    def __init__(self, order: int, path: str, tag: str) -> None:
        self.order = order
        self.path = path
        self.tag = tag
        self.parts: list[str] = []


def _local_name(name: str) -> str:
    """The local part of an expat name.

    With namespace processing, expat hands back ``"uri local"``; a document
    without namespaces has no separator at all.
    """
    return name.rsplit(" ", 1)[-1]


def _decoded(data: bytes) -> str:
    """``data`` as text, honouring its encoding declaration when it is usable."""
    match = _XML_ENCODING.match(data)
    encoding = match.group(1).decode("ascii", "replace") if match else _DEFAULT_ENCODING
    try:
        return data.decode(encoding, errors="replace")
    except LookupError:
        return data.decode(_DEFAULT_ENCODING, errors="replace")


class XmlChunker(FilesystemChunker):
    """Split an XML document on section elements, or into text windows."""

    parallel_safe = True
    """One file is parsed with local state, so several files may run at once."""

    options = frozenset({"section_tags", "max_depth", "target_words", "overlap_words"})

    def __init__(
        self,
        section_tags: Iterable[str] = DEFAULT_SECTION_TAGS,
        max_depth: int = DEFAULT_MAX_DEPTH,
        target_words: int = DEFAULT_TARGET_WORDS,
        overlap_words: int = DEFAULT_OVERLAP_WORDS,
    ) -> None:
        tags = tuple(tag.strip() for tag in section_tags if tag.strip())
        if not tags:
            raise ValueError("section_tags must name at least one element")
        if max_depth <= 0:
            raise ValueError("max_depth must be positive")
        if target_words <= 0:
            raise ValueError("target_words must be positive")
        if not 0 <= overlap_words < target_words:
            raise ValueError("overlap_words must be between 0 and target_words")
        self.section_tags = frozenset(tags)
        self.max_depth = max_depth
        self.target_words = target_words
        self.overlap_words = overlap_words

    @classmethod
    def from_variant(cls, variant: str | None) -> "XmlChunker":
        """Build from ``section_tags=sec|chapter,max_depth=N,...``.

        ``section_tags`` items are separated by ``|`` because the variant
        itself is comma-separated. Unknown keys are ignored.
        """
        values: dict[str, str] = {}
        for item in (variant or "").split(","):
            key, separator, value = item.partition("=")
            key = key.strip()
            if separator and key in cls.options:
                values[key] = value.strip()
        kwargs: dict = {}
        if "section_tags" in values:
            kwargs["section_tags"] = values["section_tags"].split("|")
        for key in ("max_depth", "target_words", "overlap_words"):
            if key in values:
                kwargs[key] = int(values[key])
        return cls(**kwargs)

    def handles(self, path: Path) -> bool:
        """Claim ``.xml`` by suffix: MIME detection of XML varies by platform."""
        return path.suffix.lower() == ".xml"

    def _textual(self, path: Path) -> bool:
        """XML is text, so the size cap and the binary sniff apply to it."""
        return True

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read the file as bytes, so its declaration picks the encoding."""
        yield from self.chunk_bytes(path.read_bytes(), path.name)

    def chunk(self, text: str, source: str) -> list[Chunk]:
        """Chunk an XML document already decoded as ``text``."""
        return list(self.chunk_bytes(text.encode("utf-8"), source))

    def chunk_bytes(self, data: bytes, source: str) -> Iterator[Chunk]:
        """Stream ``data`` and yield its chunks, falling back to text."""
        sections: list[_OpenSection] = []
        counts: list[dict[str, int]] = [{}]
        elements: list[_OpenSection | None] = []
        paths: list[str] = []
        base: list[str] = []
        pending: list[tuple[tuple[int, int, int], Chunk]] = []
        started = 0
        at_boundary = True

        def append(buffer: list[str], text: str) -> None:
            """Add ``text`` to ``buffer``, keeping adjacent words apart."""
            nonlocal at_boundary
            if not text:
                return
            if (
                at_boundary
                and text[0].isalnum()
                and buffer
                and buffer[-1][-1:].isalnum()
            ):
                buffer.append(" ")
            buffer.append(text)
            at_boundary = False

        def flush_base() -> None:
            text = "".join(base).strip()
            base.clear()
            if not text:
                return
            chunker = TextChunker(self.target_words, self.overlap_words)
            for index, chunk in enumerate(chunker.chunk(text, source)):
                pending.append(((started, 2, index), chunk))

        def flush_section(section: _OpenSection) -> None:
            text = "".join(section.parts).strip()
            if not text:
                return
            windows = split_windows(text, self.target_words, self.overlap_words)
            for index, window in enumerate(windows):
                window = window.strip()
                if not window:
                    continue
                pending.append(
                    (
                        (section.order, 1, index),
                        Chunk(
                            chunk_id="",
                            text=window,
                            locator=source,
                            metadata={
                                "element_path": section.path,
                                "tag": section.tag,
                            },
                        ),
                    )
                )

        def start(name: str, _attributes: dict[str, str]) -> None:
            nonlocal at_boundary, started
            local = _local_name(name)
            level = counts[-1]
            index = level.get(local, 0) + 1
            level[local] = index
            segment = local if index == 1 else f"{local}[{index}]"
            path = "/".join([*paths, segment])
            section = None
            if local in self.section_tags and len(sections) < self.max_depth:
                flush_base()
                started += 1
                section = _OpenSection(started, path, local)
                sections.append(section)
            elements.append(section)
            paths.append(segment)
            counts.append({})
            at_boundary = True

        def end(_name: str) -> None:
            nonlocal at_boundary
            section = elements.pop()
            paths.pop()
            counts.pop()
            if section is not None:
                sections.pop()
                flush_section(section)
            at_boundary = True

        def characters(text: str) -> None:
            if sections:
                append(sections[-1].parts, text)
            else:
                append(base, text)

        def boundary(*_args: object) -> None:
            nonlocal at_boundary
            at_boundary = True

        def refuse(*_args: object) -> None:
            raise _RefusedXml("entity declarations are not supported")

        def refuse_external(*_args: object) -> int:
            raise _RefusedXml("external entities are not fetched")

        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True
        parser.StartElementHandler = start
        parser.EndElementHandler = end
        parser.CharacterDataHandler = characters
        parser.CommentHandler = boundary
        parser.ProcessingInstructionHandler = boundary
        parser.EntityDeclHandler = refuse
        parser.ExternalEntityRefHandler = refuse_external
        parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

        try:
            parser.Parse(data, True)
        except (expat.ExpatError, _RefusedXml):
            yield from TextChunker(self.target_words, self.overlap_words).chunk(
                _decoded(data), source
            )
            return

        flush_base()
        pending.sort(key=lambda item: item[0])
        for position, (_, chunk) in enumerate(pending):
            chunk.position = position
            chunk.chunk_id = f"{source}:{position}"
            yield chunk
