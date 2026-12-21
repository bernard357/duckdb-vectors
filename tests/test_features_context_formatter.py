"""Steps of the context formatter scenarios in ``features/`` (issue #126).

The formatter scenarios build ``SearchResult`` objects directly; the MCP
scenario builds an in-process server over a two-document folder with the
``hashing`` embedder, so no model and no network are needed.
"""

import asyncio
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.formatting import format_context
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.models import Chunk, SearchResult

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "a-context-block-cites-its-passages.feature"))


@pytest.fixture
def world():
    return {}


def _hit(chunk_id="a:0", text="alpha", source="a.md", title="A"):
    return SearchResult(
        chunk=Chunk(
            chunk_id=chunk_id, text=text, locator=f"file://{source}", title=title
        ),
        score=0.5,
    )


@given("two ranked search hits")
def two_hits(world):
    world["hits"] = [_hit("a:0", "alpha"), _hit("b:1", "beta")]


@given(
    parsers.parse(
        'a hit with the id "{chunk_id}", the file "{source}" and the title "{title}"'
    )
)
def one_hit(world, chunk_id, source, title):
    world["hits"] = [_hit(chunk_id, "refund text", source=source, title=title)]


@given("no search hit")
def no_hit(world):
    world["hits"] = []


@when("the hits are formatted as context")
def hits_formatted(world):
    world["block"] = format_context(world["hits"])


@when("the hit is formatted as context")
def hit_formatted(world):
    world["block"] = format_context(world["hits"])


@when("the hits are formatted without the instruction")
def hits_without_instruction(world):
    world["block"] = format_context(world["hits"], instruction=False)


@then(parsers.parse('the block numbers them "{first}" and "{second}" in that order'))
def numbered(world, first, second):
    entries = [line for line in world["block"].splitlines() if line[:1].isdigit()]
    assert entries[0].startswith(f"{first}. ")
    assert entries[1].startswith(f"{second}. ")


@then(parsers.parse('the block shows "{text}"'))
def block_shows(world, text):
    assert text in world["block"]


@then("the block shows the hit text")
def block_shows_hit_text(world):
    assert world["hits"][0].chunk.text in world["block"]


@then(parsers.parse('the citation escapes the source as "{source}"'))
def citation_escapes(world, source):
    assert f"citation#{world['hits'][0].chunk.chunk_id} '{source}'" in world["block"]


@then("the objective cites the marker")
def objective_marker(world):
    assert "citation#<chunk_id>" in world["block"]


@then("the example cites the first hit id")
def example_id(world):
    assert f"citation#{world['hits'][0].chunk.chunk_id}" in world["block"]


@then("the block has no objective")
def no_objective(world):
    assert "# Objective" not in world["block"]


@then("the block is empty")
def empty_block(world):
    assert world["block"] == ""


@given("a searchable folder of 2 documents")
def searchable_folder(world, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
    settings = Settings(db_path=str(tmp_path / "context.duckdb"), backend="hashing")
    world["server"] = build_server(settings, index_folder=str(docs), foreground=True)


@when(parsers.parse('the agent searches for "{query}" with format "{output}"'))
def search(world, query, output):
    world["result"] = asyncio.run(
        world["server"].call_tool("search", {"query": query, "format": output})
    )


@then("the search result is a JSON array")
def json_array(world):
    assert isinstance(world["result"].structured_content["result"], list)


@then(parsers.parse('the search result starts with "{text}"'))
def starts_with(world, text):
    assert world["result"].content[0].text.startswith(text)
