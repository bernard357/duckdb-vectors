"""Page-aware PDF chunking with a local OCR fallback for scanned pages.

A PDF is read one page at a time. A born-digital page carries an embedded text
layer, which :mod:`pypdf` extracts directly. A scanned page has no usable text
layer — its text sits inside a rasterised image — so when a page's embedded
text is shorter than ``min_chars`` the page is rendered to a bitmap with
:mod:`pypdfium2` and read with a local RapidOCR engine. Either way the page's
text is split into the same overlapping word windows the markdown chunker uses,
and one :class:`~duckdb_vectors.models.Chunk` is emitted per window. Before
that, the running headers and footers that the document repeats at the edge of
its pages are dropped, see :mod:`duckdb_vectors.chunkers.page_lines`; pass
``drop_repeated_lines=False`` to keep them.

Each chunk records its 1-based ``page`` in ``metadata``, together with the
document-information fields the file declares (``title``, ``author``,
``subject``, ``keywords``), so tagged retrieval can project them with the same
``$.title`` paths it uses on Markdown frontmatter. It also gets a page-scoped
``chunk_id`` of the form ``{source}#p{page}:{position}`` so re-indexing upserts
in place even as pages shift. The OCR engine is expensive to build, so it is
constructed once per indexing run, on the first page that needs it, and
released in :meth:`PdfChunker.end_indexing`. A run with no scanned page never
loads it, nor onnxruntime under it (#148).

A sidematter file next to the PDF (``report.pdf.sidematter.yaml``) adds metadata
to the whole document through its top-level keys, and to one page through the
entry of a reserved ``pages`` mapping keyed by the 1-based page number. The
document information wins on a collision, with a warning.

PDF support ships in the base install (``pypdf``, ``pypdfium2``, ``rapidocr``, on
the onnxruntime that ``fastembed`` brings), but the imports stay lazy so a core
import never drags the OCR stack in until a PDF is actually indexed.
"""

import logging
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from duckdb_vectors.chunkers.filesystem import (
    DOCUMENT_KEY,
    FilesystemChunker,
    reserve,
)
from duckdb_vectors.chunkers.page_lines import RepeatedLines, drop_repeated_lines
from duckdb_vectors.chunkers.sidematter import (
    deep_merge,
    merge_native,
    page_entries,
    read_sidematter,
    union_subjects,
    union_topics,
    with_subjects,
    with_topics,
    without_assigned,
)
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.models import Chunk

logger = logging.getLogger(__name__)

# PDFium is not thread-safe, whatever the document: two threads in the library
# make it fail to load pages, and readable files are then left out of the index.
_PDFIUM_LOCK = threading.Lock()

DEFAULT_TARGET_WORDS = 300
DEFAULT_OVERLAP_WORDS = 0
DEFAULT_MIN_CHARS = 16
DEFAULT_OCR_SCALE = 2.0

_IMPORT_ERROR = (
    "The 'pdf' chunker requires pypdf, pypdfium2, and rapidocr. "
    "They ship with the base install; reinstall with 'pip install duckdb-vectors'."
)


_DOCUMENT_INFO = ("title", "author", "subject", "keywords")


def _document_info(reader: Any) -> dict[str, str]:
    """Return the non-empty document-information fields of a PDF reader."""
    info = reader.metadata
    if info is None:
        return {}
    fields = {name: getattr(info, name, None) for name in _DOCUMENT_INFO}
    return {
        name: str(value).strip()
        for name, value in fields.items()
        if value and str(value).strip()
    }


class PdfChunker(FilesystemChunker):
    """Split PDF files into page-scoped chunks, OCR-ing scanned pages.

    ``target_words`` is the soft upper bound per chunk; longer pages are
    windowed with ``overlap_words`` of overlap. ``min_chars`` is the embedded
    text length at or below which a page is treated as scanned and routed
    through OCR. ``ocr_scale`` is the render scale for rasterising a scanned
    page before OCR. ``drop_repeated_lines`` drops the running headers and
    footers of the document before the pages are windowed.

    As a :class:`~duckdb_vectors.chunkers.filesystem.FilesystemChunker` it
    claims ``application/pdf`` files during a folder walk and reads each one in
    ``chunk_file``; the OCR engine is built once per run, on the first scanned
    page.
    """

    mimetypes = frozenset({"application/pdf"})
    options = frozenset({"drop_repeated_lines", "overlap_words"})
    parallel_safe = True
    """Files parse in parallel - each opens its own document - and the shared
    OCR engine is serialized by a lock, so a born-digital PDF never waits for
    a scanned one to finish OCR."""

    def __init__(
        self,
        target_words: int = DEFAULT_TARGET_WORDS,
        overlap_words: int = DEFAULT_OVERLAP_WORDS,
        min_chars: int = DEFAULT_MIN_CHARS,
        ocr_scale: float = DEFAULT_OCR_SCALE,
        drop_repeated_lines: bool = True,
    ) -> None:
        if not 0 <= overlap_words < target_words:
            raise ValueError("overlap_words must be between 0 and target_words")
        self._target_words = target_words
        self._overlap_words = overlap_words
        self._min_chars = min_chars
        self._ocr_scale = ocr_scale
        self.drop_repeated_lines = drop_repeated_lines
        self._engine: Any = None
        self._engine_lock = threading.Lock()

    @classmethod
    def from_variant(cls, variant: str | None) -> "PdfChunker":
        """A chunker from a variant such as ``drop_repeated_lines=false``.

        Raises ``ValueError`` for an unknown key or a value other than ``true``
        or ``false``.
        """
        options: dict = {}
        for item in filter(None, (variant or "").split(",")):
            key, _, value = item.partition("=")
            key, value = key.strip(), value.strip().lower()
            if key not in cls.options:
                raise ValueError(f"unknown pdf chunker option {key!r}")
            if key == "drop_repeated_lines":
                if value not in ("true", "false"):
                    raise ValueError(f"pdf chunker option {key!r} takes true or false")
                options[key] = value == "true"
            else:
                try:
                    options[key] = int(value)
                except ValueError:
                    raise ValueError(
                        f"pdf chunker option {key!r} takes an integer"
                    ) from None
        return cls(**options)

    def begin_indexing(self) -> None:
        """Start a run: the OCR engine waits for the first scanned page."""

    def _build_engine(self) -> None:
        """Build the local OCR engine, once for the whole run.

        Imports pypdf, pypdfium2, and RapidOCR lazily so a core import never
        pulls in the OCR stack. A missing dependency raises a clear
        ``ImportError`` naming the PDF requirements. The lock makes the lazy
        build safe when several files are chunked at once.
        """
        with self._engine_lock:
            if self._engine is not None:
                return
            try:
                import pypdf  # noqa: F401
                import pypdfium2  # noqa: F401
                from rapidocr import RapidOCR
            except ImportError as exc:  # pragma: no cover - import guard
                raise ImportError(_IMPORT_ERROR) from exc
            # By default it logs its model files and each blank page on stderr.
            self._engine = RapidOCR(params={"Global.log_level": "error"})

    def end_indexing(self) -> None:
        """Release the OCR engine at the end of the run."""
        self._engine = None

    def _chunk_id(self, source: str, chunk: Chunk) -> str:
        """Page-scope the id as ``{source}#p{page}:{local_pos}``.

        ``local_pos`` is the per-page window index carried in ``metadata`` so
        the id stays page-local even though ``position`` runs across the whole
        document.
        """
        return f"{source}#p{chunk.metadata['page']}:{chunk.metadata['local_pos']}"

    def _ocr_page(self, path: Path, index: int) -> str:
        """Rasterise one page and read it with the local OCR engine.

        ``index`` is 0-based. Returns the recognised text joined by newlines,
        or an empty string when OCR surfaces nothing.
        """
        self._build_engine()
        import pypdfium2 as pdfium

        with _PDFIUM_LOCK:
            document = pdfium.PdfDocument(str(path))
            try:
                page = document[index]
                bitmap = page.render(scale=self._ocr_scale)
                # A copy, since the array is a view of the memory of the bitmap.
                image = bitmap.to_numpy().copy()
                bitmap.close()
                page.close()
            finally:
                document.close()
        with self._engine_lock:
            lines = self._engine(image).txts
        return "\n".join(lines or ())

    def page_texts(self, path: Path) -> dict[int, str]:
        """The text of each page, ``{page_number: text}`` with 1-based numbers.

        The same reading :meth:`chunk_file` indexes: the embedded text layer,
        or local OCR for a page shorter than ``min_chars``, without the running
        headers and footers unless ``drop_repeated_lines`` is off. The OCR engine is
        built on the first scanned page, so a caller outside an indexing run
        should bracket the call with :meth:`begin_indexing` and
        :meth:`end_indexing` to release it.
        """
        import pypdf

        reader = pypdf.PdfReader(str(path))
        return self._read_pages(path, reader)

    def _read_pages(self, path: Path, reader: Any) -> dict[int, str]:
        """The text of every page, cleaned of its running headers and footers.

        Every page is read before any is windowed, since a repeated line is
        only known once the whole document has been seen. This is the
        whole-document form for :meth:`page_texts`; :meth:`chunk_file` streams
        the same reading through :class:`RepeatedLines` instead.
        """
        pages = {
            index + 1: self._page_text(path, reader, index)
            for index in range(len(reader.pages))
        }
        if not self.drop_repeated_lines:
            return pages
        cleaned, removed = drop_repeated_lines(pages)
        self._log_removed(path, removed)
        return cleaned

    def _page_text(self, path: Path, reader: Any, index: int) -> str:
        """The text of one 0-based page: embedded text, or OCR when scanned."""
        text = reader.pages[index].extract_text() or ""
        if len(text.strip()) < self._min_chars:
            text = self._ocr_page(path, index)
        return text

    def _log_removed(self, path: Path, removed: list[str]) -> None:
        if removed:
            logger.info(
                "%s: dropped repeated lines: %s",
                path,
                "; ".join(repr(line) for line in removed),
            )

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read a PDF page by page and yield one chunk per page window.

        For each page the embedded text is extracted first; a page whose text
        is shorter than ``min_chars`` is treated as scanned and read through
        OCR. Pages are spilled to a temporary file instead of being kept in
        memory: the first pass records the running headers and footers, the
        second cleans and windows each page. ``position`` runs across the whole
        document while ``chunk_id`` is page-scoped. The placeholder ``source``
        and ``chunk_id`` set here are re-derived by
        :meth:`FilesystemChunker.chunk_folder`.
        """
        import pypdf

        source = str(path)
        reader = pypdf.PdfReader(str(path))
        side = without_assigned(read_sidematter(path))
        entries = page_entries(side.pop("pages", None), source)
        native = _document_info(reader)
        total = len(reader.pages)
        if entries:
            unknown = sorted(set(entries) - set(range(1, total + 1)))
            if unknown:
                logger.warning(
                    "%s: pages entries match no page: %s",
                    source,
                    ", ".join(str(n) for n in unknown),
                )
        document_title = native.get("title") or path.stem
        position = 0
        stats = RepeatedLines()
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as spool:
            offsets: list[tuple[int, int]] = []
            for index in range(total):
                text = self._page_text(path, reader, index)
                offsets.append((spool.tell(), len(text)))
                spool.write(text)
                if self.drop_repeated_lines:
                    stats.add(index + 1, text)
            spool.flush()
            for index, (offset, length) in enumerate(offsets):
                spool.seek(offset)
                text = spool.read(length)
                page = index + 1
                if self.drop_repeated_lines:
                    text = stats.clean(page, text)
                for local_pos, window in enumerate(
                    split_windows(text, self._target_words, self._overlap_words)
                ):
                    if not window.strip():
                        continue
                    entry = entries.get(page, {})
                    merged = merge_native(native, deep_merge(side, entry), source)
                    metadata = {
                        **with_topics(
                            with_subjects(merged, union_subjects(side, entry)),
                            union_topics(side, entry),
                        ),
                        "page": page,
                        "local_pos": local_pos,
                    }
                    reserve(metadata, DOCUMENT_KEY, {"title": document_title})
                    yield Chunk(
                        chunk_id=f"{source}#p{page}:{local_pos}",
                        text=window,
                        locator=source,
                        position=position,
                        title=f"Page {page}",
                        metadata=metadata,
                    )
                    position += 1
        if self.drop_repeated_lines:
            self._log_removed(path, stats.removed())
