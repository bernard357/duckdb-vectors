"""The HTML chunker parses forgivably and reuses the Markdown section pipeline."""

from pathlib import Path

import pytest

from duckdb_vectors.chunkers.html import HtmlChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.locator import local_path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "html"


@pytest.fixture
def chunker():
    """An HtmlChunker whose run-scoped Markdown connection is released."""
    instance = HtmlChunker()
    yield instance
    instance.end_indexing()


def chunks_of(chunker, path: Path) -> list:
    return list(chunker.chunk_file(path))


def test_the_html_chunker_is_registered():
    assert resolve_chunker("html").__class__.__name__ == "HtmlChunker"


def test_the_composite_still_resolves():
    assert resolve_chunker("composite").__class__.__name__ == "CompositeChunker"


def test_html_suffixes_are_claimed(chunker, tmp_path):
    for name in ("a.html", "a.htm", "a.xhtml"):
        assert chunker.handles(tmp_path / name), name


def test_other_formats_are_not_claimed(chunker, tmp_path):
    for name in ("a.md", "a.xml", "a.txt", "a.json", "a.pdf"):
        assert not chunker.handles(tmp_path / name), name


def test_headings_open_sections_with_a_section_path(chunker):
    chunks = chunks_of(chunker, FIXTURES / "guide.html")
    sections = [chunk.metadata["section_path"] for chunk in chunks]
    assert "field-guide" in sections
    assert "field-guide/installation" in sections
    assert "field-guide/installation/optional-backends" in sections
    assert chunks[0].metadata["document"]["title"] == "Field guide"


def test_boilerplate_is_dropped(chunker):
    chunks = chunks_of(chunker, FIXTURES / "guide.html")
    text = " ".join(chunk.text for chunk in chunks)
    for boilerplate in (
        "Home",
        "buy the t-shirt",
        "Copyright",
        "tracking",
        "must not reach",
    ):
        assert boilerplate not in text, boilerplate
    assert "quartz" in text


def test_drop_tags_are_configurable():
    chunker = HtmlChunker(drop_tags="nav")
    try:
        chunks = chunker.chunk(
            "<nav>Menu</nav><aside>Sidebar</aside><p>Body.</p>", "x.html"
        )
    finally:
        chunker.end_indexing()
    text = " ".join(chunk.text for chunk in chunks)
    assert "Menu" not in text
    assert "Sidebar" in text


def test_the_variant_reads_drop_tags_and_depth():
    chunker = resolve_chunker("html:drop_tags=nav+footer,max_depth=1")
    try:
        chunks = chunker.chunk("<h1>Top</h1><h2>Deep</h2><p>Folded text.</p>", "x.html")
    finally:
        chunker.end_indexing()
    assert chunker.drop_tags == frozenset({"nav", "footer"})
    assert [chunk.metadata["section_path"] for chunk in chunks] == ["top"]


def test_an_unknown_option_is_rejected():
    with pytest.raises(ValueError, match="unknown html chunker option"):
        HtmlChunker.from_variant("bogus=1")


def test_malformed_html_is_recovered(chunker):
    chunks = chunks_of(chunker, FIXTURES / "malformed.html")
    sections = [chunk.metadata["section_path"] for chunk in chunks]
    assert "broken-page/still-readable" in sections
    text = " ".join(chunk.text for chunk in chunks)
    assert "unclosed tags" in text
    assert "Nested paragraph" in text


def test_xhtml_is_handled(chunker):
    chunks = chunks_of(chunker, FIXTURES / "page.xhtml")
    assert [chunk.metadata["section_path"] for chunk in chunks] == [
        "xhtml-sample/well-formed"
    ]
    assert chunks[0].metadata["document"]["title"] == "XHTML sample"
    assert "xml version" not in chunks[0].text


def test_a_heading_less_page_keeps_its_text(chunker):
    chunks = chunks_of(chunker, FIXTURES / "headingless.html")
    assert len(chunks) == 1
    assert chunks[0].metadata["section_path"] == "headingless"
    assert "Just a paragraph." in chunks[0].text


def test_the_title_opens_the_page_when_it_has_no_h1(chunker):
    chunks = chunker.chunk(
        "<html><head><title>Title only</title></head><body><p>Body.</p></body></html>",
        "x.html",
    )
    assert chunks[0].metadata["section_path"] == "title-only"
    assert chunks[0].metadata["document"]["title"] == "Title only"


def test_the_declared_charset_is_honored(chunker, tmp_path):
    path = tmp_path / "latin.html"
    path.write_bytes(
        '<html><head><meta charset="latin-1"></head>'
        "<body><h1>Café</h1><p>Good coffee.</p></body></html>".encode("latin-1")
    )
    chunks = chunks_of(chunker, path)
    assert chunks[0].title == "Café"
    assert "Good coffee." in chunks[0].text


def test_link_text_is_kept_and_the_target_dropped(chunker):
    chunks = chunker.chunk(
        '<p>See <a href="https://example.com/x">the guide</a>.</p>', "x.html"
    )
    text = " ".join(chunk.text for chunk in chunks)
    assert "the guide" in text
    assert "example.com" not in text


def test_images_keep_their_alt_text(chunker):
    chunks = chunker.chunk('<p><img src="x.png" alt="A diagram"></p>', "x.html")
    assert "A diagram" in chunks[0].text


def test_a_missing_backend_is_not_claimed_and_raises_when_used(monkeypatch, chunker):
    monkeypatch.setattr(chunker, "_available", False)
    assert not chunker.handles(FIXTURES / "guide.html")
    with pytest.raises(ImportError, match=r"pip install duckdb-vectors"):
        chunks_of(chunker, FIXTURES / "guide.html")


def test_the_composite_skips_html_files_without_the_backend(monkeypatch):
    composite = resolve_chunker("composite")
    members = [c for c in composite._chunkers if isinstance(c, HtmlChunker)]
    assert members
    for member in members:
        monkeypatch.setattr(member, "_available", False)
    assert not composite.handles(FIXTURES / "guide.html")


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
