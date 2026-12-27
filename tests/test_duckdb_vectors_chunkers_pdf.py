"""PdfChunker: page-aware chunks, OCR fallback, threshold routing, lifecycle.

All tests run fully offline — the RapidOCR engine is always stubbed, so no OCR
model is ever downloaded or invoked. Fixtures are tiny PDFs built at test time
with pypdf (born-digital pages carry a real text layer; scanned pages carry
none), so no PDF binaries are committed.
"""

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.locator import local_path


def _add_text_page(writer: PdfWriter, words: str) -> None:
    """Append a page carrying ``words`` as a real embedded text layer."""
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject()
    font[NameObject("/Type")] = NameObject("/Font")
    font[NameObject("/Subtype")] = NameObject("/Type1")
    font[NameObject("/BaseFont")] = NameObject("/Helvetica")
    resources = DictionaryObject()
    fonts = DictionaryObject()
    fonts[NameObject("/F1")] = writer._add_object(font)
    resources[NameObject("/Font")] = fonts
    page[NameObject("/Resources")] = resources
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 24 Tf 72 700 Td ({words}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)


def _write_born_digital(path: Path, pages: list[str]) -> Path:
    writer = PdfWriter()
    for words in pages:
        _add_text_page(writer, words)
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


def _write_scanned(path: Path, page_count: int = 1) -> Path:
    """Write blank, text-layer-free pages to force the OCR branch."""
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


class _StubEngine:
    """Stand in for RapidOCR: returns canned lines, counts calls."""

    def __init__(self, lines: list[str] | None = None) -> None:
        self.lines = lines if lines is not None else ["scanned text recovered"]
        self.calls = 0

    def __call__(self, image):
        self.calls += 1
        return SimpleNamespace(txts=tuple(self.lines) or None)


def test_handles_matches_pdf_case_insensitively():
    chunker = PdfChunker()
    assert chunker.handles(Path("doc.pdf")) is True
    assert chunker.handles(Path("DOC.PDF")) is True
    assert chunker.handles(Path("notes.md")) is False
    assert chunker.handles(Path("notes.txt")) is False


def test_resolve_chunker_returns_pdf_chunker():
    chunker = resolve_chunker("pdf")
    assert isinstance(chunker, PdfChunker)


def test_born_digital_pages_in_order_with_page_scoped_ids(tmp_path):
    pdf = _write_born_digital(
        tmp_path / "born.pdf",
        ["Alpha content for the first page", "Beta content for the second page"],
    )
    chunker = PdfChunker()
    chunker._engine = _StubEngine()  # must not be used for born-digital text
    chunks = list(chunker.chunk_folder(tmp_path, recursive=False))

    assert [c.metadata["page"] for c in chunks] == [1, 2]
    source = pdf.name
    assert [local_path(c.locator) for c in chunks] == [source, source]
    assert [c.chunk_id for c in chunks] == [
        f"{source}#p1:0",
        f"{source}#p2:0",
    ]
    assert [c.position for c in chunks] == [0, 1]
    assert [c.title for c in chunks] == ["Page 1", "Page 2"]
    assert "Alpha" in chunks[0].text
    assert "Beta" in chunks[1].text
    assert chunker._engine.calls == 0


def test_scanned_page_routes_through_ocr(tmp_path):
    pdf = _write_scanned(tmp_path / "scanned.pdf", page_count=1)
    stub = _StubEngine(["recognized line one", "recognized line two"])
    chunker = PdfChunker()
    chunker._engine = stub
    chunks = list(chunker.chunk_file(pdf))

    assert stub.calls == 1
    assert len(chunks) == 1
    assert chunks[0].metadata["page"] == 1
    assert "recognized line one" in chunks[0].text
    assert "recognized line two" in chunks[0].text


def test_a_scanned_page_with_no_text_gives_no_chunk(tmp_path):
    pdf = _write_scanned(tmp_path / "blank.pdf", page_count=1)
    stub = _StubEngine([])
    chunker = PdfChunker()
    chunker._engine = stub

    assert list(chunker.chunk_file(pdf)) == []
    assert stub.calls == 1


def test_the_engine_logs_errors_only(tmp_path, monkeypatch):
    # RapidOCR logs its model files and each blank page on stderr by default.
    built = {}

    class _Recording(_StubEngine):
        def __init__(self, params=None):
            super().__init__()
            built.update(params or {})

    monkeypatch.setattr("rapidocr.RapidOCR", _Recording, raising=False)
    pdf = _write_scanned(tmp_path / "scanned.pdf", page_count=1)
    list(PdfChunker().chunk_file(pdf))
    assert built["Global.log_level"] == "error"


def test_threshold_routes_below_min_chars_to_ocr(tmp_path):
    pdf = _write_born_digital(tmp_path / "short.pdf", ["hi"])
    stub = _StubEngine(["ocr text"])
    chunker = PdfChunker(min_chars=16)
    chunker._engine = stub
    chunks = list(chunker.chunk_file(pdf))

    assert stub.calls == 1
    assert "ocr text" in chunks[0].text


def test_threshold_keeps_embedded_text_above_min_chars(tmp_path):
    pdf = _write_born_digital(
        tmp_path / "long.pdf", ["plenty of real embedded words here"]
    )
    stub = _StubEngine(["should not appear"])
    chunker = PdfChunker(min_chars=16)
    chunker._engine = stub
    chunks = list(chunker.chunk_file(pdf))

    assert stub.calls == 0
    assert "embedded" in chunks[0].text
    assert "should not appear" not in chunks[0].text


@pytest.fixture
def counting_engine(monkeypatch):
    """Count the RapidOCR engines built, with stubbed recognition."""
    built = {"count": 0}

    class _Counting(_StubEngine):
        def __init__(self, *args, **kwargs):
            super().__init__()
            built["count"] += 1

    monkeypatch.setattr("rapidocr.RapidOCR", _Counting, raising=False)
    return built


def test_a_run_without_scanned_pages_builds_no_engine(tmp_path, counting_engine):
    # The engine loads onnxruntime, which an injected old msvcp140.dll crashes:
    # a run over Markdown or born-digital PDF files must not load it (#148).
    pdf = _write_born_digital(
        tmp_path / "long.pdf", ["plenty of real embedded words here"]
    )
    chunker = PdfChunker()
    chunker.begin_indexing()
    list(chunker.chunk_file(pdf))
    chunker.end_indexing()
    assert counting_engine["count"] == 0


def test_the_engine_is_built_once_per_run_and_released(tmp_path, counting_engine):
    first = _write_scanned(tmp_path / "first.pdf", page_count=2)
    second = _write_scanned(tmp_path / "second.pdf", page_count=1)
    chunker = PdfChunker()
    chunker.begin_indexing()
    assert chunker._engine is None
    list(chunker.chunk_file(first))
    engine = chunker._engine
    list(chunker.chunk_file(second))
    assert chunker._engine is engine
    assert counting_engine["count"] == 1
    chunker.end_indexing()
    assert chunker._engine is None


def test_chunk_text_is_not_supported():
    with pytest.raises(NotImplementedError):
        PdfChunker().chunk("text", "doc.pdf")


def test_document_information_is_exposed_in_chunk_metadata(tmp_path):
    writer = PdfWriter()
    _add_text_page(writer, "Alpha content for the first page")
    _add_text_page(writer, "Beta content for the second page")
    writer.add_metadata(
        {"/Title": "Crossing the chasm", "/Author": "Ada", "/Subject": "  "}
    )
    with open(tmp_path / "info.pdf", "wb") as handle:
        writer.write(handle)
    chunks = list(PdfChunker().chunk_folder(tmp_path, recursive=False))
    for chunk in chunks:
        assert chunk.metadata["title"] == "Crossing the chasm"
        assert chunk.metadata["author"] == "Ada"
        assert "subject" not in chunk.metadata  # blank values are dropped
    assert [c.metadata["page"] for c in chunks] == [1, 2]


def test_pdf_without_document_information_keeps_the_page_metadata(tmp_path):
    _write_born_digital(tmp_path / "plain.pdf", ["Alpha content for the first page"])
    chunks = list(PdfChunker().chunk_folder(tmp_path, recursive=False))
    assert set(chunks[0].metadata) == {"page", "local_pos", "document"}


def test_pdf_title_is_projected_as_a_tag(tmp_path):
    from duckdb_vectors.tagging import parse_tag_fields, project_tags

    writer = PdfWriter()
    _add_text_page(writer, "Alpha content for the first page")
    writer.add_metadata({"/Title": "Crossing the chasm"})
    with open(tmp_path / "info.pdf", "wb") as handle:
        writer.write(handle)
    chunk = next(PdfChunker().chunk_folder(tmp_path, recursive=False))
    tags = project_tags(chunk.metadata, parse_tag_fields(["title: $.title"]))
    assert tags == [("title", "Crossing the chasm")]


def _chunks_with_sidematter(tmp_path, sidematter: str, pages=("alpha", "beta")):
    pdf = _write_born_digital(tmp_path / "report.pdf", list(pages))
    (tmp_path / "report.pdf.sidematter.yaml").write_text(sidematter)
    chunker = PdfChunker()
    chunker._engine = _StubEngine()
    return list(chunker.chunk_file(pdf))


def test_sidematter_top_level_keys_apply_to_every_page(tmp_path):
    chunks = _chunks_with_sidematter(
        tmp_path, "retrieval:\n  company: Cedar Holdings\n  period: FY2025\n"
    )
    assert [c.metadata["page"] for c in chunks] == [1, 2]
    for chunk in chunks:
        assert chunk.metadata["retrieval"] == {
            "company": "Cedar Holdings",
            "period": "FY2025",
        }
        assert "pages" not in chunk.metadata


def test_sidematter_pages_entries_apply_to_their_page_by_integer_or_text_key(
    tmp_path,
):
    chunks = _chunks_with_sidematter(
        tmp_path,
        "retrieval:\n  company: Cedar\npages:\n"
        "  1:\n    retrieval:\n      context: First page.\n"
        "  '2':\n    retrieval:\n      context: Second page.\n",
    )
    first, second = chunks
    assert first.metadata["retrieval"] == {"company": "Cedar", "context": "First page."}
    assert second.metadata["retrieval"]["context"] == "Second page."


def test_sidematter_page_entry_beyond_the_last_page_is_reported(tmp_path, caplog):
    _chunks_with_sidematter(
        tmp_path, "pages:\n  9:\n    retrieval:\n      context: Nowhere.\n"
    )
    assert "match no page: 9" in caplog.text


def test_document_information_wins_over_the_sidematter(tmp_path, caplog):
    pdf = _write_born_digital(tmp_path / "report.pdf", ["alpha"])
    from pypdf import PdfReader

    writer = PdfWriter(clone_from=PdfReader(pdf))
    writer.add_metadata({"/Title": "Native title"})
    with open(pdf, "wb") as handle:
        writer.write(handle)
    (tmp_path / "report.pdf.sidematter.yaml").write_text(
        "title: Sidematter title\nsubject: From the sidematter\n"
    )
    chunker = PdfChunker()
    chunker._engine = _StubEngine()
    chunk = next(chunker.chunk_file(pdf))
    assert chunk.metadata["title"] == "Native title"
    assert chunk.metadata["subject"] == "From the sidematter"
    assert "title differs in the sidematter" in caplog.text


def test_pdf_without_a_sidematter_file_has_the_same_metadata(tmp_path):
    pdf = _write_born_digital(tmp_path / "report.pdf", ["alpha"])
    chunker = PdfChunker()
    chunker._engine = _StubEngine()
    chunk = next(chunker.chunk_file(pdf))
    assert chunk.metadata == {
        "page": 1,
        "local_pos": 0,
        "document": {"title": "report"},
    }


# Repeated page lines (issue #116)


def _write_lines(path: Path, pages: list[list[str]]) -> Path:
    """Write pages that each carry several lines of embedded text."""
    writer = PdfWriter()
    for lines in pages:
        _add_text_page(writer, "")
        page = writer.pages[-1]
        shown = " T* ".join(f"({line}) Tj" for line in lines)
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 14 TL 72 700 Td {shown} ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


def _footed(tmp_path: Path) -> Path:
    pages = [
        [f"Body of page {n} about {word}", f"Acme notice - page {n}"]
        for n, word in enumerate(["ant", "bee", "cat", "dog", "eel", "fox"], 1)
    ]
    return _write_lines(tmp_path / "footed.pdf", pages)


def test_the_footer_is_dropped_from_the_chunks(tmp_path, caplog):
    chunker = PdfChunker()
    chunker._engine = _StubEngine()
    with caplog.at_level("INFO", logger="duckdb_vectors.chunkers.pdf"):
        chunks = list(chunker.chunk_file(_footed(tmp_path)))
    assert len(chunks) == 6
    assert all("Acme notice" not in chunk.text for chunk in chunks)
    assert "Body of page 4" in chunks[3].text
    assert "Acme notice - page 1" in caplog.text


def test_the_footer_is_kept_when_the_option_is_off(tmp_path):
    chunker = PdfChunker(drop_repeated_lines=False)
    chunker._engine = _StubEngine()
    chunks = list(chunker.chunk_file(_footed(tmp_path)))
    assert all("Acme notice" in chunk.text for chunk in chunks)


def test_page_texts_read_the_pages_as_the_chunks(tmp_path):
    pdf = _footed(tmp_path)
    chunker = PdfChunker()
    chunker._engine = _StubEngine()
    texts = chunker.page_texts(pdf)
    chunks = list(chunker.chunk_file(pdf))
    assert {c.metadata["page"]: c.text for c in chunks} == {
        n: t.strip() for n, t in texts.items()
    }


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("pdf", True),
        ("pdf:drop_repeated_lines=false", False),
        ("pdf:drop_repeated_lines=true", True),
    ],
)
def test_the_pdf_spec_sets_the_option(spec, expected):
    chunker = resolve_chunker(spec)
    assert isinstance(chunker, PdfChunker)
    assert chunker.drop_repeated_lines is expected


@pytest.mark.parametrize("spec", ["pdf:drop_repeated_lines=maybe", "pdf:colour=blue"])
def test_a_wrong_pdf_option_fails(spec):
    with pytest.raises(ValueError, match="pdf chunker option"):
        resolve_chunker(spec)


def test_the_composite_gives_each_option_to_its_chunker():
    composite = resolve_chunker("composite:max_depth=5,drop_repeated_lines=false")
    members = {type(member).__name__: member for member in composite._chunkers}
    assert members["PdfChunker"].drop_repeated_lines is False
    assert members["MarkdownChunker"]._max_depth == 5


def test_digital_pdfs_are_chunked_in_parallel(tmp_path, monkeypatch):
    for number in range(4):
        _write_born_digital(
            tmp_path / f"doc-{number}.pdf",
            [f"Page one of document {number}.", "Page two with more words."],
        )
    threads = set()
    original = PdfChunker._page_text

    def recording(self, path, reader, index):
        threads.add(threading.current_thread().name)
        time.sleep(0.01)
        return original(self, path, reader, index)

    monkeypatch.setattr(PdfChunker, "_page_text", recording)
    serial_chunker = PdfChunker()
    serial_chunker.begin_indexing()
    serial = [
        (chunk.chunk_id, chunk.text)
        for chunk in serial_chunker.chunk_folder(tmp_path, workers=1)
    ]
    serial_chunker.end_indexing()
    threads.clear()
    overlap_chunker = PdfChunker()
    overlap_chunker.begin_indexing()
    overlap = [
        (chunk.chunk_id, chunk.text)
        for chunk in overlap_chunker.chunk_folder(tmp_path, workers=4)
    ]
    overlap_chunker.end_indexing()
    assert overlap == serial
    assert len(threads) > 1


def test_one_thread_at_a_time_renders_pages(tmp_path, monkeypatch, counting_engine):
    """PDFium is not thread-safe: two threads in it lose readable documents."""
    import numpy
    import pypdfium2

    inside, most = [], []

    class Slow:
        """A document, a page and a bitmap that notice another thread."""

        def __init__(self, *_arguments):
            self.enter()

        def enter(self):
            inside.append(1)
            most.append(len(inside))
            time.sleep(0.005)
            inside.pop()
            return self

        def __getitem__(self, _index):
            return self.enter()

        def render(self, scale):
            return self.enter()

        def to_numpy(self):
            return numpy.zeros((1, 1))

        def close(self):
            self.enter()

    monkeypatch.setattr(pypdfium2, "PdfDocument", Slow)
    for number in range(4):
        _write_scanned(tmp_path / f"{number}.pdf", page_count=2)
    list(PdfChunker().chunk_folder(tmp_path, workers=4))
    assert len(most) > 8
    assert max(most) == 1
