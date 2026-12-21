"""The office chunker turns Office and OpenDocument files into Markdown chunks."""

from pathlib import Path

import pytest

from duckdb_vectors.chunkers.office import OfficeChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.locator import local_path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "office"
SUFFIXES = (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp")


def office_chunker(**options) -> OfficeChunker:
    """An OfficeChunker on the office readers shipped with the package."""
    return OfficeChunker(**options)


@pytest.fixture
def chunker():
    """An OfficeChunker whose run-scoped Markdown connection is released."""
    instance = office_chunker()
    yield instance
    instance.end_indexing()


def chunks_of(chunker, path: Path) -> list:
    return list(chunker.chunk_file(path))


def test_the_office_chunker_is_registered():
    assert resolve_chunker("office").__class__.__name__ == "OfficeChunker"


def test_the_composite_still_resolves():
    assert resolve_chunker("composite").__class__.__name__ == "CompositeChunker"


def test_every_office_suffix_is_claimed():
    chunker = office_chunker()
    for suffix in SUFFIXES:
        assert chunker.handles(FIXTURES / f"sample{suffix}"), suffix


def test_other_formats_are_not_claimed():
    chunker = office_chunker()
    for name in ("sample.md", "sample.pdf", "legacy.doc", "legacy.xls"):
        assert not chunker.handles(FIXTURES / name), name


def test_a_missing_backend_is_not_claimed_and_raises_when_used(monkeypatch):
    chunker = OfficeChunker()
    monkeypatch.setattr(chunker, "_available", False)
    assert not chunker.handles(FIXTURES / "sample.docx")
    with pytest.raises(ImportError, match=r"pip install duckdb-vectors"):
        chunks_of(chunker, FIXTURES / "sample.docx")


def test_the_composite_skips_office_files_without_the_backend(monkeypatch):
    composite = resolve_chunker("composite")
    members = [c for c in composite._chunkers if isinstance(c, OfficeChunker)]
    assert members
    for member in members:
        monkeypatch.setattr(member, "_available", False)
    assert not composite.handles(FIXTURES / "sample.docx")


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_every_format_yields_chunks(chunker, suffix):
    chunks = chunks_of(chunker, FIXTURES / f"sample{suffix}")
    assert chunks
    assert all(
        local_path(chunk.locator).endswith(f"sample{suffix}") for chunk in chunks
    )


def test_the_folder_walk_assigns_sources_and_ids(chunker):
    try:
        chunks = list(chunker.chunk_folder(FIXTURES, recursive=True))
    finally:
        chunker.end_indexing()
    assert chunks
    assert all(local_path(chunk.locator) for chunk in chunks)
    assert all(
        chunk.chunk_id.startswith(local_path(chunk.locator) + ":") for chunk in chunks
    )


def test_word_keeps_the_heading_chain_and_the_table(chunker):
    chunks = chunks_of(chunker, FIXTURES / "sample.docx")
    sections = [chunk.metadata["section_path"] for chunk in chunks]
    assert "office-sample/scope" in sections
    assert any("| Region | Q1 |" in chunk.text for chunk in chunks)
    assert chunks[0].metadata["document"]["title"] == "Office sample"


def test_spreadsheet_puts_the_sheet_in_the_section_path(chunker):
    chunks = chunks_of(chunker, FIXTURES / "sample.xlsx")
    glossary = [
        chunk
        for chunk in chunks
        if chunk.metadata["section_path"].startswith("glossary")
    ]
    assert glossary
    assert any("gross margin" in chunk.text for chunk in glossary)


def test_presentation_carries_slide_number_title_and_notes(chunker):
    chunks = chunks_of(chunker, FIXTURES / "sample.pptx")
    sections = [chunk.metadata["section_path"] for chunk in chunks]
    assert any(section.startswith("slide-2-results") for section in sections)
    assert any(
        "Speaker note" in chunk.text
        and chunk.metadata["section_path"].startswith("slide-2-results/notes")
        for chunk in chunks
    )


def test_opendocument_text_keeps_headings_and_tables(chunker):
    chunks = chunks_of(chunker, FIXTURES / "sample.odt")
    sections = [chunk.metadata["section_path"] for chunk in chunks]
    assert any(section.startswith("scope") for section in sections)
    assert any("| Region | Q1 |" in chunk.text for chunk in chunks)


def test_opendocument_spreadsheet_and_presentation(chunker):
    sheets = chunks_of(chunker, FIXTURES / "sample.ods")
    assert any(
        chunk.metadata["section_path"].startswith("glossary") for chunk in sheets
    )
    slides = chunks_of(chunker, FIXTURES / "sample.odp")
    assert any(
        chunk.metadata["section_path"].startswith("slide-2-results") for chunk in slides
    )


def test_rechunking_is_deterministic(chunker):
    first = [(c.chunk_id, c.text) for c in chunks_of(chunker, FIXTURES / "sample.xlsx")]
    second = [
        (c.chunk_id, c.text) for c in chunks_of(chunker, FIXTURES / "sample.xlsx")
    ]
    assert first == second


def test_an_empty_document_yields_no_chunks(chunker, tmp_path):
    from docx import Document

    path = tmp_path / "empty.docx"
    Document().save(path)
    assert chunks_of(chunker, path) == []


def test_a_corrupt_file_is_skipped_by_the_walk(chunker, tmp_path):
    (tmp_path / "broken.pptx").write_bytes(b"not an archive")
    (tmp_path / "good.docx").write_bytes((FIXTURES / "sample.docx").read_bytes())
    chunks = list(chunker.chunk_folder(tmp_path))
    assert chunks
    assert chunker.skipped.get("unreadable") == 1


def test_an_archive_that_expands_too_much_is_refused(chunker, monkeypatch):
    import duckdb_vectors.chunkers.office as office

    monkeypatch.setattr(office, "MAX_UNCOMPRESSED_BYTES", 10)
    with pytest.raises(ValueError, match="expands to"):
        chunks_of(chunker, FIXTURES / "sample.docx")


def test_composite_options_reach_the_office_chunker():
    composite = resolve_chunker("composite:max_depth=5")
    member = next(c for c in composite._chunkers if isinstance(c, OfficeChunker))
    assert member._markdown._max_depth == 5


def test_office_files_are_chunked_in_parallel(tmp_path, monkeypatch):
    import shutil
    import threading
    import time

    for number, suffix in enumerate(SUFFIXES):
        shutil.copy(FIXTURES / f"sample{suffix}", tmp_path / f"doc-{number}{suffix}")
    threads = set()
    original = OfficeChunker.chunk_file

    def recording(self, path):
        threads.add(threading.current_thread().name)
        time.sleep(0.01)
        yield from original(self, path)

    monkeypatch.setattr(OfficeChunker, "chunk_file", recording)
    serial_chunker = office_chunker()
    serial_chunker.begin_indexing()
    serial = [
        (chunk.chunk_id, chunk.text)
        for chunk in serial_chunker.chunk_folder(tmp_path, workers=1)
    ]
    serial_chunker.end_indexing()
    threads.clear()
    overlap_chunker = office_chunker()
    overlap_chunker.begin_indexing()
    overlap = [
        (chunk.chunk_id, chunk.text)
        for chunk in overlap_chunker.chunk_folder(tmp_path, workers=4)
    ]
    overlap_chunker.end_indexing()
    assert overlap == serial
    assert len(threads) > 1
