"""Steps of the get scenarios in ``features/`` (issue #136)."""

from pathlib import Path

import pytest
from pytest_bdd import given, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
scenarios(str(FEATURES / "a-document-is-fetched-by-reference.feature"))

INTRO = "# Intro\nalpha line\nbeta line\ngamma line\ndelta line\n"


@pytest.fixture
def world(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "intro.md").write_text(INTRO)
    db = str(tmp_path / "get.duckdb")
    writer = VectorStore(db_path=db, backend="hashing")
    writer.put_vectors(
        [
            Chunk(
                chunk_id="intro.md:0",
                text="# Intro\nalpha line",
                locator="file://intro.md",
                position=0,
            ),
            Chunk(
                chunk_id="intro.md:1",
                text="beta line\ngamma line",
                locator="file://intro.md",
                position=1,
            ),
            Chunk(
                chunk_id="intro.md:2",
                text="delta line",
                locator="file://intro.md",
                position=2,
            ),
        ]
    )
    writer.close()
    box: dict = {"pages": pages, "db": db, "store": None}
    yield box
    if box["store"] is not None:
        box["store"].close()


def _store(world: dict) -> VectorStore:
    if world["store"] is None:
        world["store"] = VectorStore(
            settings=Settings(
                db_path=world["db"],
                backend="hashing",
                manifest=Manifest(pages=str(world["pages"])),
            )
        )
    return world["store"]


@given("an indexed document on disk")
def indexed_document(world):
    _store(world)


@when("the document is fetched by its slug")
def fetch_by_slug(world):
    world["document"] = _store(world).get_document("intro")


@then("the text carries every line, numbered")
def every_line_numbered(world):
    lines = world["document"].text.splitlines()
    assert len(lines) == 5
    assert lines[0].startswith("     1  ")


@then("the result is not reassembled")
def not_reassembled(world):
    assert world["document"].reassembled is False


@when("the document is fetched from its second fragment")
def fetch_fragment(world):
    world["document"] = _store(world).get_document("intro#2")


@then("the text starts at the second chunk")
def starts_at_second_chunk(world):
    assert world["document"].text.splitlines()[0].endswith("beta line")


@then("the fragment is reported")
def fragment_reported(world):
    assert world["document"].fragment == "intro#2"


@when("the document is fetched with a two-line cap")
def fetch_with_cap(world):
    world["document"] = _store(world).get_document("intro", max_lines=2)


@then("the text carries two lines")
def two_lines(world):
    assert len(world["document"].text.splitlines()) == 2


@then("the result reports a truncation and the next line")
def truncation_reported(world):
    assert world["document"].truncated is True
    assert world["document"].truncation_reason == "max_lines"
    assert world["document"].next_from_line == 3


@when("its source file is removed and the document is fetched")
def remove_source_and_fetch(world):
    (world["pages"] / "intro.md").unlink()
    world["document"] = _store(world).get_document("intro")


@then("the result is marked reassembled")
def marked_reassembled(world):
    assert world["document"].reassembled is True
