"""Steps of the HTML chunking scenarios in ``features/`` (#156)."""

from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"

scenarios(str(FEATURES / "a-html-page-chunks-by-heading.feature"))


@pytest.fixture
def world() -> dict:
    return {}


def _require_backend() -> None:
    pytest.importorskip("bs4")
    pytest.importorskip("markdownify")


@given(parsers.parse('the HTML file "{path}"'))
def the_html_file(world: dict, path: str) -> None:
    _require_backend()
    world["path"] = ROOT / path


@when("the HTML page is chunked")
def the_html_page_is_chunked(world: dict) -> None:
    from duckdb_vectors.chunkers.html import HtmlChunker

    chunker = HtmlChunker()
    try:
        world["chunks"] = list(chunker.chunk_file(world["path"]))
    finally:
        chunker.end_indexing()


@then(parsers.parse('a chunk has the section path "{path}"'))
def a_chunk_has_the_section_path(world: dict, path: str) -> None:
    assert path in [chunk.metadata["section_path"] for chunk in world["chunks"]]


@then(parsers.parse('a chunk holds "{text}"'))
def a_chunk_holds(world: dict, text: str) -> None:
    assert any(text in chunk.text for chunk in world["chunks"]), text


@then(parsers.parse('no chunk holds "{text}"'))
def no_chunk_holds(world: dict, text: str) -> None:
    assert all(text not in chunk.text for chunk in world["chunks"]), text
