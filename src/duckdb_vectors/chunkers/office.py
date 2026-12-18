"""Office document chunking on native readers.

One :class:`OfficeChunker` claims the six Office and OpenDocument formats and
turns each file into Markdown: Word and OpenDocument text keep their heading
chain, worksheets become ``## <sheet>`` sections of tables, slides become
``## Slide N: <title>`` sections with their notes. The Markdown is then handed
to an owned :class:`~duckdb_vectors.chunkers.markdown.MarkdownChunker`, so
``section_path``, the reserved ``document.*`` metadata and the chunk ids stay
owned by one implementation, exactly as for a plain Markdown page.

The readers (``python-docx``, ``python-pptx``, ``openpyxl``, ``odfdo``) ship
with the base install but are imported lazily, per file, so a core import
never loads them. A broken environment still makes the chunker claim nothing,
so one composite walk never fails on an import, and a direct call raises an
``ImportError`` naming the reinstall command.

    >>> resolve_chunker("office:max_depth=5")
"""

import importlib.util
import re
import zipfile
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime
from pathlib import Path

import yaml

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.models import Chunk

SUFFIXES = (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp")
"""The file suffixes this chunker claims."""

_BACKENDS = ("docx", "pptx", "openpyxl", "odfdo")
_INSTALL = (
    "The 'office' chunker requires python-docx, python-pptx, openpyxl and "
    "odfdo. They ship with the base install; reinstall with "
    "'pip install duckdb-vectors'."
)
MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
"""Refuse an archive that declares more uncompressed content than this."""

TARGET_WORDS = 300
"""Soft word budget used when a reader pre-splits a table."""

_HEADING_STYLE = re.compile(r"^Heading\s*(\d)$", re.IGNORECASE)
_SLIDE_TITLE_MAX = 120


def _readers_installed() -> bool:
    """Whether every reader can be imported, without importing it."""
    try:
        return all(importlib.util.find_spec(name) is not None for name in _BACKENDS)
    except (ImportError, ValueError):  # pragma: no cover - broken environment
        return False


def _guard_archive(path: Path) -> None:
    """Refuse an Office or OpenDocument archive that would expand enormously.

    ``indexing.max_file_bytes`` caps the compressed file only, so a small zip
    could still exhaust memory. The declared member sizes are summed before any
    reader opens the file; an over-limit archive raises ``ValueError`` and the
    walk reports it as unreadable.
    """
    with zipfile.ZipFile(path) as archive:
        total = sum(member.file_size for member in archive.infolist())
    if total > MAX_UNCOMPRESSED_BYTES:
        raise ValueError(
            f"{path}: archive expands to {total} bytes, over the "
            f"{MAX_UNCOMPRESSED_BYTES}-byte limit"
        )


def _frontmatter(**values: object) -> str:
    """A YAML frontmatter block for the non-empty ``values``, or an empty string.

    The Markdown chunker parses it, so document properties reach the chunk
    metadata through the existing path and no new field is introduced.
    """
    entries = {key: value for key, value in values.items() if value not in (None, "")}
    if not entries:
        return ""
    dumped = yaml.safe_dump(entries, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{dumped}\n---\n"


def _cell_text(value: object) -> str:
    """One table cell as text: dates in ISO 8601, floats without a fake .0."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _clean_cell(value: object) -> str:
    """Escape a cell so it cannot break the Markdown table it sits in."""
    text = _cell_text(value).replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("|", "\\|").replace("\n", "<br>").strip()


def _render_table(rows: list[list[str]]) -> list[str]:
    """A GFM table from already-cleaned rows of equal width."""
    width = max(len(row) for row in rows)
    padded = [row + [""] * (width - len(row)) for row in rows]
    lines = [
        "| " + " | ".join(padded[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in padded[1:])
    return lines


def _table_markdown(
    rows: Sequence[Sequence[object]], target_words: int = TARGET_WORDS
) -> list[str]:
    """Render rows as GFM tables, splitting a long one on row boundaries.

    A table that fits the word budget is emitted whole. A longer one is cut
    into blocks that each repeat the header row and open with a
    ``### Rows N-M`` sub-heading, so no window starts in the middle of a row
    and every block stays readable on its own.
    """
    cleaned = [[_clean_cell(cell) for cell in row] for row in rows]
    cleaned = [row for row in cleaned if any(row)]
    if not cleaned:
        return []
    words = [len(" ".join(row).split()) for row in cleaned]
    if sum(words) <= target_words:
        return _render_table(cleaned)
    header, body = cleaned[0], cleaned[1:]
    if not body:
        return _render_table([header])
    lines: list[str] = []
    block: list[list[str]] = []
    start = 1

    def flush(end: int) -> None:
        if not block:
            return
        lines.append(f"### Rows {start}-{end}")
        lines.extend(_render_table([header, *block]))
        lines.append("")

    for index, row in enumerate(body, 1):
        block.append(row)
        if sum(words[0] + len(" ".join(row).split()) for row in block) >= target_words:
            flush(index)
            block = []
            start = index + 1
    flush(len(body))
    return lines


def _trim_rows(rows: list[list[str]]) -> list[list[str]]:
    """Drop empty leading and trailing rows, and empty trailing columns."""
    while rows and not any(rows[0]):
        rows.pop(0)
    while rows and not any(rows[-1]):
        rows.pop()
    if not rows:
        return rows
    width = max(
        (index + 1 for row in rows for index, value in enumerate(row) if value),
        default=0,
    )
    return [row[:width] for row in rows]


# --- .docx -----------------------------------------------------------------


def _docx_paragraph_text(paragraph) -> str:
    """The paragraph text in order, with hyperlinks rendered as Markdown links."""
    parts: list[str] = []
    for item in paragraph.iter_inner_content():
        text = getattr(item, "text", "") or ""
        address = getattr(item, "address", None)
        if address:
            parts.append(f"[{text.strip()}]({address})")
        else:
            parts.append(text)
    return " ".join("".join(parts).split())


def _docx_paragraph(paragraph) -> list[str]:
    """One Word paragraph as Markdown: heading, bullet or text line."""
    text = _docx_paragraph_text(paragraph)
    if not text:
        return []
    style = paragraph.style
    style_id = (style.style_id or "") if style is not None else ""
    style_name = (style.name or "") if style is not None else ""
    match = _HEADING_STYLE.match(style_id) or _HEADING_STYLE.match(style_name)
    level = int(match.group(1)) if match else 0
    if style_id == "Title":
        level = 1
    if level:
        return ["#" * min(level, 6) + " " + text]
    properties = paragraph._p.pPr
    numbering = properties.numPr if properties is not None else None
    if numbering is not None or style_id.startswith("List"):
        level = 0
        if numbering is not None and numbering.ilvl is not None:
            level = int(numbering.ilvl.val or 0)
        return ["  " * level + "- " + text]
    return [text]


def _read_docx(path: Path) -> str:
    """Word text as Markdown: headings, lists, tables and properties."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = Document(str(path))
    properties = document.core_properties
    lines = [
        _frontmatter(
            title=properties.title,
            author=properties.author,
            subject=properties.subject,
            created=properties.created.isoformat(sep=" ")
            if properties.created
            else None,
        )
    ]
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            lines.extend(_docx_paragraph(Paragraph(child, document)))
        elif child.tag == qn("w:tbl"):
            rows = [
                [cell.text for cell in row.cells] for row in Table(child, document).rows
            ]
            lines.extend(_table_markdown(rows))
            lines.append("")
    return "\n".join(lines)


# --- .pptx -----------------------------------------------------------------


def _pptx_shape(shape) -> list[str]:
    """One PowerPoint shape as Markdown lines, recursing into groups."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        lines: list[str] = []
        for child in shape.shapes:
            lines.extend(_pptx_shape(child))
        return lines
    if getattr(shape, "has_table", False):
        rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
        return [*_table_markdown(rows), ""]
    if getattr(shape, "has_chart", False):
        chart = shape.chart
        title = ""
        if getattr(chart, "has_title", False):
            title = " ".join(chart.chart_title.text_frame.text.split())
        return [f"[Chart: {title}]"] if title else []
    if getattr(shape, "has_text_frame", False):
        lines = []
        for paragraph in shape.text_frame.paragraphs:
            text = " ".join(run.text for run in paragraph.runs).strip()
            if not text:
                continue
            level = paragraph.level or 0
            lines.append("  " * level + ("- " if level else "") + text)
        return lines
    return []


def _read_pptx(path: Path) -> str:
    """Presentation text as Markdown, one section per slide plus its notes."""
    from pptx import Presentation

    presentation = Presentation(str(path))
    properties = presentation.core_properties
    lines = [
        _frontmatter(
            title=properties.title,
            author=properties.author,
            subject=properties.subject,
            created=properties.created.isoformat(sep=" ")
            if properties.created
            else None,
        )
    ]
    for number, slide in enumerate(presentation.slides, 1):
        title_shape = slide.shapes.title
        title = ""
        if title_shape is not None and title_shape.has_text_frame:
            title = " ".join(title_shape.text_frame.text.split())
        heading = f"## Slide {number}"
        lines.append(f"{heading}: {title}" if title else heading)
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            lines.extend(_pptx_shape(shape))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.extend(["### Notes", notes])
    return "\n".join(lines)


# --- .xlsx -----------------------------------------------------------------


def _merged_values(sheet) -> dict[tuple[int, int], object]:
    """The value of every cell covered by a merged range, keyed by position."""
    filled: dict[tuple[int, int], object] = {}
    for merged in sheet.merged_cells.ranges:
        value = sheet.cell(merged.min_row, merged.min_col).value
        if value is None:
            continue
        for row in range(merged.min_row, merged.max_row + 1):
            for column in range(merged.min_col, merged.max_col + 1):
                filled[(row, column)] = value
    return filled


def _read_xlsx(path: Path) -> str:
    """Workbook text as Markdown: one section per sheet, one table per range."""
    from openpyxl import load_workbook

    values = load_workbook(str(path), data_only=True)
    formulas = load_workbook(str(path), data_only=False)
    properties = values.properties
    lines = [
        _frontmatter(
            title=properties.title,
            author=properties.creator,
            subject=properties.subject,
            created=properties.created.isoformat(sep=" ")
            if properties.created
            else None,
        )
    ]
    for sheet in values.worksheets:
        lines.append(f"## {sheet.title}")
        formula_sheet = formulas[sheet.title]
        merged = _merged_values(sheet)
        rows: list[list[str]] = []
        for row in sheet.iter_rows():
            cells = []
            for cell in row:
                value = cell.value
                if value is None:
                    value = merged.get((cell.row, cell.column))
                if value is None:
                    candidate = formula_sheet[cell.coordinate].value
                    if isinstance(candidate, str) and candidate.startswith("="):
                        value = candidate
                cells.append(_cell_text(value))
            rows.append(cells)
        lines.extend(_table_markdown(_trim_rows(rows)))
        lines.append("")
    return "\n".join(lines)


# --- OpenDocument ----------------------------------------------------------


def _odf_text(element) -> str:
    """The full text of an ODF element, spans included, whitespace collapsed."""
    return " ".join((element.inner_text or "").split())


def _odf_table_rows(table) -> list[list[str]]:
    """The expanded rows of an ODF table as text cells."""
    rows: list[list[str]] = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            value = cell.value
            cells.append(_cell_text(value if value is not None else cell.text))
        rows.append(cells)
    return _trim_rows(rows)


def _walk_odf(element, lines: list[str], list_level: int = 0) -> None:
    """Append an ODF text document's content to ``lines`` in document order."""
    for child in element.children:
        tag = child.tag
        if tag == "text:h":
            level = child.get_attribute("outline_level") or 1
            text = _odf_text(child)
            if text:
                lines.append("#" * min(int(level), 6) + " " + text)
        elif tag == "text:p":
            text = _odf_text(child)
            if text:
                prefix = "  " * max(list_level - 1, 0) + "- " if list_level else ""
                lines.append(prefix + text)
        elif tag == "text:list":
            _walk_odf(child, lines, list_level + 1)
        elif tag == "table:table":
            lines.extend(_table_markdown(_odf_table_rows(child)))
            lines.append("")
        elif tag in ("office:annotation", "text:note-body"):
            continue
        else:
            _walk_odf(child, lines, list_level)


def _slide_items(element, items: list[tuple[str, object]], notes: list[str]) -> None:
    """Collect a slide's text and tables in order, keeping notes apart."""
    for child in element.children:
        tag = child.tag
        if tag == "presentation:notes":
            text = _odf_text(child)
            if text:
                notes.append(text)
        elif tag in ("draw:page-thumbnail", "office:annotation"):
            continue
        elif tag == "text:h":
            text = _odf_text(child)
            if text:
                items.append(("h", text))
        elif tag == "text:p":
            text = _odf_text(child)
            if text:
                items.append(("p", text))
        elif tag == "table:table":
            items.append(("t", child))
        else:
            _slide_items(child, items, notes)


def _read_odf(path: Path) -> str:
    """OpenDocument text, spreadsheet or presentation as Markdown."""
    from odfdo import Document

    document = Document(str(path))
    meta = document.meta
    lines = [
        _frontmatter(
            title=meta.title,
            author=meta.creator,
            subject=meta.description,
            created=meta.creation_date.isoformat()
            if isinstance(meta.creation_date, (date, datetime))
            else meta.creation_date,
        )
    ]
    suffix = path.suffix.lower()
    if suffix == ".ods":
        for table in document.body.get_tables():
            lines.append(f"## {table.name}")
            lines.extend(_table_markdown(_odf_table_rows(table)))
            lines.append("")
    elif suffix == ".odp":
        for number, page in enumerate(document.body.get_draw_pages(), 1):
            items: list[tuple[str, object]] = []
            notes: list[str] = []
            _slide_items(page, items, notes)
            title = ""
            if (
                items
                and items[0][0] in ("h", "p")
                and len(str(items[0][1])) <= _SLIDE_TITLE_MAX
            ):
                title = str(items.pop(0)[1])
            heading = f"## Slide {number}"
            lines.append(f"{heading}: {title}" if title else heading)
            for kind, payload in items:
                if kind == "t":
                    lines.extend(_table_markdown(_odf_table_rows(payload)))
                elif kind == "h":
                    lines.append("### " + str(payload))
                else:
                    lines.append(str(payload))
            if notes:
                lines.extend(["### Notes", *notes])
    else:
        _walk_odf(document.body, lines)
    return "\n".join(lines)


_READERS: dict[str, Callable[[Path], str]] = {
    ".docx": _read_docx,
    ".pptx": _read_pptx,
    ".xlsx": _read_xlsx,
    ".odt": _read_odf,
    ".ods": _read_odf,
    ".odp": _read_odf,
}


class OfficeChunker(FilesystemChunker):
    """Turn Office and OpenDocument files into Markdown, then chunk them.

    ``max_depth`` and ``overlap_words`` are forwarded to the owned
    :class:`~duckdb_vectors.chunkers.markdown.MarkdownChunker`. The readers are
    imported per file, never at import time, and a broken environment makes
    :meth:`handles` return False rather than fail a composite walk.
    """

    options = frozenset({"max_depth", "overlap_words"})
    parallel_safe = True
    """The readers build one document per call, and the owned Markdown chunker
    is itself safe (one read-only cursor per thread)."""

    def __init__(self, max_depth: int = 3, overlap_words: int = 0) -> None:
        self._markdown = MarkdownChunker(
            max_depth=max_depth, overlap_words=overlap_words
        )
        self._available: bool | None = None

    @classmethod
    def from_variant(cls, variant: str | None) -> "OfficeChunker":
        """Build from ``max_depth=N,overlap_words=M``; unknown keys are rejected."""
        options: dict[str, int] = {}
        for item in filter(None, (variant or "").split(",")):
            key, _, value = item.partition("=")
            key = key.strip()
            if key not in cls.options:
                raise ValueError(f"unknown office chunker option {key!r}")
            options[key] = int(value)
        return cls(**options)

    def available(self) -> bool:
        """Whether the readers are importable, probed once per run."""
        if self._available is None:
            self._available = _readers_installed()
        return self._available

    def handles(self, path: Path) -> bool:
        """Claim one of the six suffixes when the office support is installed."""
        return path.suffix.lower() in SUFFIXES and self.available()

    def configure(self, rules) -> None:
        """Adopt the walk rules here and on the owned Markdown chunker."""
        super().configure(rules)
        self._markdown.configure(rules)

    def begin_indexing(self) -> None:
        """Open the owned Markdown chunker's resources for the run."""
        self._markdown.begin_indexing()

    def end_indexing(self) -> None:
        """Release the owned Markdown chunker's resources."""
        self._markdown.end_indexing()

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Convert ``path`` to Markdown and yield its chunks.

        A broken environment raises an ``ImportError`` naming the reinstall
        command; in a composite walk such a file is simply not claimed. An
        unreadable archive or document raises and is reported by the walk.
        """
        if not self.available():
            raise ImportError(_INSTALL)
        _guard_archive(path)
        markdown = _READERS[path.suffix.lower()](path)
        yield from self._markdown.chunk(markdown, source=str(path))
