"""Chunk reassembly: what joining chunk texts recovers, and what it loses.

The transformation matrix lives in ``documentation/chunkers-reference.md``.
These tests encode the promise: a known overlap de-overlaps back to the
whitespace-normalized source, and the losses are the documented ones.
"""

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.page_lines import drop_repeated_lines
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.manifest import ChunkingConfig

REPO_ROOT = Path(__file__).resolve().parent.parent
PDF_FIXTURES = REPO_ROOT / "fixtures" / "pdf"
SCANNED = PDF_FIXTURES / "synthetic-scanned.pdf"
BORN_DIGITAL = [path for path in sorted(PDF_FIXTURES.glob("*.pdf")) if path != SCANNED]

WORD = st.text(alphabet="abcde", min_size=1, max_size=5)
SETTINGS = settings(max_examples=20, deadline=None)


def deoverlap(windows: list[str], overlap: int) -> str:
    """The inverse of ``split_windows`` for a known overlap."""
    words: list[str] = []
    for index, window in enumerate(windows):
        tokens = window.split()
        words.extend(tokens if index == 0 else tokens[overlap:])
    return " ".join(words)


@given(st.lists(WORD, min_size=1, max_size=30), st.integers(1, 6), st.integers(0, 5))
@SETTINGS
def test_split_windows_deoverlaps_to_the_normalized_body(words, target, overlap):
    overlap = min(overlap, target - 1)
    windows = split_windows(" ".join(words), target, overlap)
    assert deoverlap(windows, overlap).split() == words


@given(st.lists(WORD, min_size=1, max_size=40), st.integers(0, 4))
@SETTINGS
def test_text_chunks_deoverlap_to_the_source(words, overlap):
    target = 5
    overlap = min(overlap, target - 1)
    text = "\n".join(words)
    chunks = TextChunker(target_words=target, overlap_words=overlap).chunk(
        text, "a.txt"
    )
    assert deoverlap([chunk.text for chunk in chunks], overlap).split() == text.split()


def test_text_blocks_keep_their_order_and_their_text():
    text = "first block\nwith two lines\n\nsecond block\n\n\nthird"
    chunks = TextChunker().chunk(text, "a.txt")
    assert [chunk.text for chunk in chunks] == [
        "first block\nwith two lines",
        "second block",
        "third",
    ]


@st.composite
def markdown_documents(draw):
    section = st.tuples(
        st.integers(1, 3), st.lists(WORD, min_size=1, max_size=10).map(" ".join)
    )
    sections = draw(st.lists(section, min_size=1, max_size=4))
    return "\n\n".join(
        f"{'#' * level} S{index}\n\n{body}"
        for index, (level, body) in enumerate(sections)
    )


@given(markdown_documents())
@SETTINGS
def test_markdown_chunks_are_windows_of_the_outline_bodies(document):
    overlap, target = 2, 6
    chunker = MarkdownChunker(target_words=target, overlap_words=overlap)
    try:
        sections = chunker.outline(document)
        chunks = chunker.chunk(document, "doc.md")
    finally:
        chunker.end_indexing()
    grouped: dict[str, list[str]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk.metadata["section_path"], []).append(chunk.text)
    assert list(grouped) == [section.path for section in sections]
    for section in sections:
        assert deoverlap(grouped[section.path], overlap).split() == section.body.split()


def test_markdown_frontmatter_is_metadata_not_text():
    page = "---\ntitle: The Doc\ntopic: alpha\n---\n# H\n\nbody words"
    chunks = MarkdownChunker().chunk(page, "doc.md")
    assert all("title: The Doc" not in chunk.text for chunk in chunks)
    assert chunks[0].metadata["title"] == "The Doc"
    assert chunks[0].metadata["topic"] == "alpha"


def test_pdf_chunks_deoverlap_to_the_page_texts():
    pytest.importorskip("pypdf")
    path = min(BORN_DIGITAL, key=lambda item: item.stat().st_size)
    overlap = 10
    chunker = PdfChunker(target_words=50, overlap_words=overlap, min_chars=0)
    try:
        pages = chunker.page_texts(path)
        chunks = list(chunker.chunk_file(path))
    finally:
        chunker.end_indexing()
    grouped: dict[int, list[str]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk.metadata["page"], []).append(chunk.text)
    assert set(grouped) <= set(pages)
    for page, texts in grouped.items():
        assert deoverlap(texts, overlap).split() == pages[page].split()


def test_repeated_pdf_lines_are_the_documented_loss():
    pages = {
        1: "The Book\nbody one\nPage 1 of 4",
        2: "The Book\nbody two\nPage 2 of 4",
        3: "The Book\nbody three\nPage 3 of 4",
        4: "The Book\nbody four\nPage 4 of 4",
    }
    cleaned, removed = drop_repeated_lines(pages)
    assert removed == ["The Book", "Page 1 of 4"]
    assert cleaned == {
        1: "body one",
        2: "body two",
        3: "body three",
        4: "body four",
    }


def test_the_overlap_knob_reaches_every_chunker():
    assert ChunkingConfig().overlap_words == 0
    config = ChunkingConfig(overlap_words=10)
    assert config.spec() == "composite:overlap_words=10"
    assert config.options() == {"max_depth": 3, "overlap_words": 10}
    assert resolve_chunker("markdown:overlap_words=0")._overlap_words == 0
    assert resolve_chunker("pdf:overlap_words=0")._overlap_words == 0
    assert resolve_chunker("text:overlap_words=0").overlap_words == 0
    assert resolve_chunker("composite:overlap_words=0") is not None


def test_the_default_chunks_are_unchanged():
    assert ChunkingConfig().spec() == "composite"
    chunks = MarkdownChunker().chunk("# T\n\none two three four five", "a.md")
    assert [(chunk.chunk_id, chunk.text) for chunk in chunks] == [
        ("a.md:0", "one two three four five")
    ]


@pytest.mark.parametrize(
    "make",
    [
        lambda: MarkdownChunker(overlap_words=300),
        lambda: PdfChunker(overlap_words=300),
        lambda: TextChunker(overlap_words=300),
    ],
)
def test_an_overlap_at_or_above_the_target_is_rejected(make):
    with pytest.raises(ValueError, match="overlap_words"):
        make()


@pytest.mark.parametrize(
    "spec", ["markdown:overlap_words=wide", "pdf:overlap_words=wide"]
)
def test_a_non_integer_overlap_is_rejected(spec):
    with pytest.raises(ValueError):
        resolve_chunker(spec)
