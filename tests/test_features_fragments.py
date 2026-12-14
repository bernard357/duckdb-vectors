"""Steps of the fragment scenarios in ``features/`` (issue #135)."""

from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.fragments import parse_fragment, slug_registry
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "a-fragment-addresses-a-chunk.feature"))

runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})


@pytest.fixture
def world():
    return {}


@given(parsers.parse('the source "{source}"'))
def one_source(world, source):
    world["sources"] = [source]


@given(parsers.parse('the sources "{first}" and "{second}"'))
def two_sources(world, first, second):
    world["sources"] = [first, second]


@when("its slug is computed")
@when("their slugs are computed")
def slugs_computed(world):
    world["registry"] = slug_registry(world["sources"])


@then(parsers.parse('the slug is "{slug}"'))
def slug_is(world, slug):
    assert world["registry"][world["sources"][0]] == slug


@then("the two slugs differ")
def slugs_differ(world):
    assert len(set(world["registry"].values())) == 2


@then(parsers.parse('each slug starts with "{prefix}"'))
def slugs_start(world, prefix):
    assert all(slug.startswith(prefix) for slug in world["registry"].values())


@given(parsers.parse('the fragment "{value}"'))
def one_fragment(world, value):
    world["fragment"] = value


@when("the fragment is parsed")
def fragment_parsed(world):
    world["parsed"] = parse_fragment(world["fragment"])


@then(parsers.parse('the parsed slug is "{slug}" and the number is {number:d}'))
def parsed_fields(world, slug, number):
    assert world["parsed"] == (slug, number)


@given("an indexed folder with one document")
def indexed_folder(world, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "getting-started.md").write_text(
        "# Title\n\nA first passage.\n\n## Next\n\nA second passage.\n"
    )
    world["db"] = str(tmp_path / "fragments.duckdb")
    store = VectorStore(db_path=world["db"], backend="hashing")
    try:
        index_folder(store, docs)
    finally:
        store.close()


@when("the user runs get on the first fragment")
def run_get(world):
    world["result"] = runner.invoke(
        app,
        ["get", "getting-started#1", "--db", world["db"], "--backend", "hashing"],
    )


@then("the output is numbered text from the first line")
def get_output(world):
    assert world["result"].exit_code == 0, world["result"].output
    first = world["result"].output.splitlines()[0]
    assert first.startswith("     1  ")
