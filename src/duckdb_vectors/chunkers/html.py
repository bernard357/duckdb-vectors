"""HTML and XHTML chunking through a forgiving parser.

One :class:`HtmlChunker` claims ``.html``, ``.htm`` and ``.xhtml`` files,
parses them with BeautifulSoup's stdlib parser, drops boilerplate elements and
comments, turns the content into Markdown and hands it to an owned
:class:`~duckdb_vectors.chunkers.markdown.MarkdownChunker`, so ``section_path``,
the reserved ``document.*`` metadata and the chunk ids stay owned by one
implementation, exactly as for a plain Markdown page.

The parser and the converter (``beautifulsoup4``, ``markdownify``) ship with
the base install but are imported lazily, per document, so a core import never
loads them. A broken environment still makes the chunker claim nothing, so one
composite walk never fails on an import, and a direct call raises an
``ImportError`` naming the reinstall command.

Links keep their text and lose their target, and images keep their alt text,
because relative hrefs are meaningless in a local index. A page with no H1
gets its ``<title>`` as an H1, so ``document.title`` stays meaningful.

    >>> resolve_chunker("html:max_depth=5,drop_tags=nav+footer")
"""

import importlib.util
import re
from collections.abc import Iterator
from pathlib import Path

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.models import Chunk

SUFFIXES = (".html", ".htm", ".xhtml")
"""The file suffixes this chunker claims."""

DEFAULT_DROP_TAGS = "script,style,noscript,nav,footer,aside,iframe,svg"
"""Elements removed before the conversion, comma-separated."""

DROP_SEPARATOR = "+"
"""What separates tag names in a variant, since a comma separates options."""

_BACKENDS = ("bs4", "markdownify")
_LEADING_HEADING = re.compile(r"#{1,6}\s")
_INSTALL = (
    "The 'html' chunker requires beautifulsoup4 and markdownify. They ship "
    "with the base install; reinstall with 'pip install duckdb-vectors'."
)


class HtmlChunker(FilesystemChunker):
    """Chunk HTML and XHTML pages as Markdown sections.

    ``drop_tags`` names the elements removed before the conversion.
    ``max_depth`` and ``overlap_words`` are forwarded to the owned
    :class:`MarkdownChunker`; ``target_words`` keeps its default.

    As a :class:`~duckdb_vectors.chunkers.filesystem.FilesystemChunker`, it
    claims HTML files during a folder walk and reads each one in
    ``chunk_file``; the text-level ``chunk`` method accepts HTML text for
    direct input.
    """

    mimetypes = frozenset({"text/html", "application/xhtml+xml"})
    options = frozenset({"drop_tags", "max_depth", "overlap_words"})
    parallel_safe = True
    """Each file gets its own soup, and the owned Markdown chunker pools one
    connection per thread."""

    def __init__(
        self,
        drop_tags: str = DEFAULT_DROP_TAGS,
        max_depth: int = 3,
        overlap_words: int = 0,
    ) -> None:
        self.drop_tags = frozenset(
            tag.strip().lower() for tag in drop_tags.split(",") if tag.strip()
        )
        self._markdown = MarkdownChunker(
            max_depth=max_depth, overlap_words=overlap_words
        )
        self._available: bool | None = None

    @classmethod
    def from_variant(cls, variant: str | None) -> "HtmlChunker":
        """Build from ``drop_tags=nav+footer,max_depth=5,overlap_words=20``.

        Raises ``ValueError`` for an unknown key or a bad value.
        """
        options: dict = {}
        for item in filter(None, (variant or "").split(",")):
            key, _, value = item.partition("=")
            key = key.strip()
            if key == "drop_tags":
                options[key] = ",".join(
                    tag for tag in value.split(DROP_SEPARATOR) if tag.strip()
                )
            elif key in ("max_depth", "overlap_words"):
                options[key] = int(value)
            else:
                raise ValueError(f"unknown html chunker option {key!r}")
        return cls(**options)

    def available(self) -> bool:
        """Whether the parser and the converter are importable, probed once."""
        if self._available is None:
            try:
                self._available = all(
                    importlib.util.find_spec(name) is not None for name in _BACKENDS
                )
            except (ImportError, ValueError):  # pragma: no cover - broken env
                self._available = False
        return self._available

    def handles(self, path: Path) -> bool:
        """Claim an HTML suffix or MIME type when the backend is installed."""
        if not self.available():
            return False
        if path.suffix.lower() in SUFFIXES:
            return True
        return super().handles(path)

    def begin_indexing(self) -> None:
        """Open the owned Markdown chunker's resources for the run."""
        self._markdown.begin_indexing()

    def end_indexing(self) -> None:
        """Release the owned Markdown chunker's resources."""
        self._markdown.end_indexing()

    def to_markdown(self, html: str | bytes) -> str:
        """Convert one HTML document to Markdown, boilerplate removed.

        The bytes form lets the parser honor the document's declared charset;
        a string is taken as already decoded. Links keep their text, images
        their alt text, and a page with no H1 gets its ``<title>`` as an H1.
        """
        from bs4 import BeautifulSoup, Comment, ProcessingInstruction
        from markdownify import markdownify

        soup = BeautifulSoup(html, "html.parser")
        title = soup.title.get_text(strip=True) if soup.title else ""
        if soup.head is not None:
            soup.head.decompose()
        for element in soup.find_all(sorted(self.drop_tags)):
            element.decompose()
        for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
            comment.extract()
        for instruction in soup.find_all(
            string=lambda text: isinstance(text, ProcessingInstruction)
        ):
            instruction.extract()
        for anchor in soup.find_all("a"):
            anchor.unwrap()
        for image in soup.find_all("img"):
            alt = image.get("alt") or ""
            image.replace_with(" ".join(alt) if isinstance(alt, list) else alt)
        markdown = markdownify(str(soup), heading_style="ATX")
        if title and soup.find("h1") is None:
            markdown = f"# {title}\n\n{markdown}"
        return markdown.strip()

    def _lead(self, markdown: str, source: str) -> str:
        """Start the Markdown with a heading, so no text precedes a section.

        The Markdown chunker drops the text before the first heading, so a
        page whose title is empty and whose body has no heading would index
        nothing. The file name opens a section instead.
        """
        if _LEADING_HEADING.match(markdown):
            return markdown
        return f"# {Path(source).stem}\n\n{markdown}"

    def chunk(self, text: str, source: str) -> list[Chunk]:
        """Return the Markdown-section chunks of one HTML text."""
        return self._markdown.chunk(
            self._lead(self.to_markdown(text), source), source=source
        )

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read an HTML file and yield its chunks.

        Reads bytes so the parser honors the declared charset. A broken
        environment raises an ``ImportError`` naming the reinstall command;
        in a composite walk such a file is simply not claimed.
        """
        if not self.available():
            raise ImportError(_INSTALL)
        yield from self._markdown.chunk(
            self._lead(self.to_markdown(path.read_bytes()), str(path)),
            source=str(path),
        )
