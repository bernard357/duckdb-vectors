"""Steps of the chunk reassembly scenarios in ``features/`` (issue #134)."""

from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.manifest import ChunkingConfig

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "chunks-reassemble-into-the-source.feature"))


@pytest.fixture
def world():
    return {}


def _deoverlap(windows: list[str], overlap: int) -> str:
    words: list[str] = []
    for index, window in enumerate(windows):
        tokens = window.split()
        words.extend(tokens if index == 0 else tokens[overlap:])
    return " ".join(words)


@given("a text block long enough to be windowed")
def a_long_block(world):
    world["text"] = " ".join(f"w{index}" for index in range(20))


@when(parsers.parse("it is chunked with overlap {overlap:d}"))
def chunked(world, overlap):
    world["overlap"] = overlap
    world["chunks"] = TextChunker(target_words=5, overlap_words=overlap).chunk(
        world["text"], "a.txt"
    )


@then("the chunks reassemble into the source")
def reassembled(world):
    texts = [chunk.text for chunk in world["chunks"]]
    assert " ".join(texts).split() == world["text"].split()


@then("the chunks de-overlap into the source")
def deoverlapped(world):
    texts = [chunk.text for chunk in world["chunks"]]
    assert _deoverlap(texts, world["overlap"]).split() == world["text"].split()


@given(parsers.parse("a manifest that sets overlap_words to {overlap:d}"))
def overlap_manifest(world, overlap):
    world["config"] = ChunkingConfig(overlap_words=overlap)


@then(parsers.parse('the chunker spec is "{spec}"'))
def chunker_spec(world, spec):
    assert world["config"].spec() == spec


@then(
    parsers.parse("the Markdown, PDF and text chunkers read an overlap of {overlap:d}")
)
def chunkers_read(overlap):
    markdown = resolve_chunker(f"markdown:overlap_words={overlap}")
    pdf = resolve_chunker(f"pdf:overlap_words={overlap}")
    text = resolve_chunker(f"text:overlap_words={overlap}")
    assert markdown._overlap_words == overlap
    assert pdf._overlap_words == overlap
    assert text.overlap_words == overlap


@given("a Markdown page with frontmatter")
def frontmatter_page(world):
    world["page"] = "---\ntitle: The Doc\n---\n# H\n\nbody words"


@when("the page is chunked")
def page_chunked(world):
    chunker = MarkdownChunker()
    try:
        world["chunks"] = chunker.chunk(world["page"], "doc.md")
    finally:
        chunker.end_indexing()


@then("no chunk text holds the frontmatter")
def no_frontmatter(world):
    assert all("title: The Doc" not in chunk.text for chunk in world["chunks"])


@then("every chunk metadata holds its title")
def title_in_metadata(world):
    assert all(chunk.metadata["title"] == "The Doc" for chunk in world["chunks"])
