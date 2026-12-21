"""Steps of the text chunker scenarios in ``features/`` (issue #126)."""

from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "plain-text-is-chunked-by-structure.feature"))


@pytest.fixture
def world():
    return {}


def _write_pdf(path: Path) -> None:
    writer = PdfWriter()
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
    stream.set_data(b"BT /F1 24 Tf 72 700 Td (DuckDB is an in-process database.) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    with open(path, "wb") as handle:
        writer.write(handle)


@given("a mixed folder with a Markdown, a text and a PDF document")
def mixed_folder(world, tmp_path):
    docs = tmp_path / "mixed"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nMarkdown body.\n")
    (docs / "b.txt").write_text("A text block.\n\nAnother one.\n")
    _write_pdf(docs / "c.pdf")
    world["docs"] = docs


@when("the mixed folder is indexed")
def mixed_indexed(world, tmp_path):
    store = VectorStore(db_path=str(tmp_path / "mixed.duckdb"), backend="hashing")
    try:
        index_folder(store, world["docs"])
        world["sources"] = sorted(
            {local_path(chunk.locator) for chunk in store.list_vectors()}
        )
    finally:
        store.close()


@then(parsers.parse('the collected sources are "{first}", "{second}" and "{third}"'))
def sources(world, first, second, third):
    assert world["sources"] == [first, second, third]


@given("a text with a heading, a paragraph, a list and a fenced block")
def structured_text(world):
    world["text"] = (
        "# Title\n\nIntro paragraph.\n\n- one\n- two\n\n```\ncode\n\nmore\n```\n"
    )


@when(parsers.parse("it is chunked with target {target:d} and overlap {overlap:d}"))
def chunked(world, target, overlap):
    world["chunks"] = TextChunker(target_words=target, overlap_words=overlap).chunk(
        world["text"], "a.txt"
    )


@then("the first chunk merges the heading and the paragraph")
def heading_merged(world):
    assert world["chunks"][0].text == "# Title\n\nIntro paragraph."


@then("the list is one chunk")
def list_chunk(world):
    assert "- one\n- two" in [chunk.text for chunk in world["chunks"]]


@then("the fenced block keeps its inner blank line")
def fence_chunk(world):
    fence = next(
        chunk.text for chunk in world["chunks"] if chunk.text.startswith("```")
    )
    assert "code\n\nmore" in fence


@given("one text block of 10 words")
def ten_words(world):
    world["text"] = " ".join(f"w{index}" for index in range(10))


@then("it yields 3 windows")
def three_windows(world):
    assert len(world["chunks"]) == 3


@then(parsers.parse("consecutive windows share {count:d} words"))
def shared_words(world, count):
    first, second = world["chunks"][0].text.split(), world["chunks"][1].text.split()
    assert first[-count:] == second[:count]


@when(parsers.parse('the chunker spec "{spec}" is resolved'))
def spec_resolved(world, spec):
    world["chunker"] = resolve_chunker(spec)


@then(
    parsers.parse("the text chunker reads {target:d} words with {overlap:d} of overlap")
)
def chunker_options(world, target, overlap):
    chunker = world["chunker"]
    assert isinstance(chunker, TextChunker)
    assert (chunker.target_words, chunker.overlap_words) == (target, overlap)


@then(
    parsers.parse(
        "the default text chunker reads {target:d} words with {overlap:d} of overlap"
    )
)
def default_options(target, overlap):
    chunker = resolve_chunker("text")
    assert (chunker.target_words, chunker.overlap_words) == (target, overlap)


@given("a CRLF text file and a file with an undecodable byte")
def odd_files(world, tmp_path):
    crlf = tmp_path / "crlf.txt"
    crlf.write_bytes(b"one\r\n\r\ntwo\r\n")
    bad = tmp_path / "bad.txt"
    bad.write_bytes(b"good \xff text")
    world["files"] = [crlf, bad]


@when("both files are chunked")
def both_chunked(world):
    world["file_chunks"] = [
        chunk for path in world["files"] for chunk in TextChunker().chunk_file(path)
    ]


@then("the chunks carry no carriage return")
def no_carriage_return(world):
    assert all("\r" not in chunk.text for chunk in world["file_chunks"])


@then("the bad byte becomes a replacement character")
def replacement(world):
    assert any("\ufffd" in chunk.text for chunk in world["file_chunks"])


@given("an empty text")
def empty_text(world):
    world["text"] = ""


@when("it is chunked")
def plain_chunked(world):
    world["chunks"] = TextChunker().chunk(world["text"], "a.txt")


@then("it yields no chunk")
def no_chunk(world):
    assert world["chunks"] == []


@when(parsers.parse('the composite chunker handles "{first}" and "{second}"'))
def composite_handles(world, first, second):
    composite = resolve_chunker("composite")
    world["handled"] = {name: composite.handles(Path(name)) for name in (first, second)}


@then("it does not claim them")
def unclaimed(world):
    assert not any(world["handled"].values())
