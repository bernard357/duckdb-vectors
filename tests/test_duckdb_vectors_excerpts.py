"""Tests for the excerpts around the matches of a filter (issue #191)."""

import pytest

from duckdb_vectors import catalog
from duckdb_vectors.excerpts import MAX_EXCERPTS
from duckdb_vectors.filters import FilterError
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

pytestmark = pytest.mark.requirement("191-exact-matches", "FR-005")

FAR = " lorem ipsum" * 30
TEXTS = {
    "one": f"start{FAR} call compile_filters(x) here{FAR} end",
    "near": "compile_filters and compile_filters",
    "many": FAR.join(["my_name"] * 8),
    "edges": "name (a.b)\nsecond line é name",
}


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    path = tmp_path_factory.mktemp("excerpts") / "kb.duckdb"
    with VectorStore(db_path=str(path), embeddings="hashing") as store:
        store.put_vectors(
            [
                Chunk(chunk_id=name, text=text, locator=f"file://{name}.md")
                for name, text in TEXTS.items()
            ]
        )
        yield store._con


def ask(con, condition, **arguments):
    answer = catalog.list_chunks(con, {"text": condition}, excerpts=True, **arguments)
    return {item["chunk_id"]: item for item in answer["chunks"]}


def test_an_excerpt_replaces_the_text_and_shows_the_match(con):
    chunks = ask(con, {"contains": "compile_filters"})
    assert set(chunks) == {"one", "near"}
    assert all("text" not in item for item in chunks.values())
    (excerpt,) = chunks["one"]["excerpts"]
    assert "call compile_filters(x) here" in excerpt
    assert excerpt.startswith("…") and excerpt.endswith("…")
    assert len(excerpt) < 200
    assert "excerpts_truncated" not in chunks["one"]


def test_close_matches_share_an_excerpt(con):
    chunks = ask(con, {"contains": "compile_filters"})
    assert chunks["near"]["excerpts"] == [TEXTS["near"]]


def test_an_answer_says_that_matches_are_left_out(con):
    item = ask(con, {"contains": "my_name"})["many"]
    assert len(item["excerpts"]) == MAX_EXCERPTS
    assert item["excerpts_truncated"] is True


@pytest.mark.parametrize(
    "condition",
    [
        {"contains": "(a.b)\nsecond"},
        {"prefix": "NAME (", "caseInsensitive": True},
        {"matches": r"(?m)^second\b"},
        {"matches": "É", "caseInsensitive": True},
        {"matches": r"\(a|z\)", "contains": "line"},
    ],
)
def test_the_engine_finds_the_matches(con, condition):
    assert ask(con, condition)["edges"]["excerpts"] == [TEXTS["edges"]]


def test_an_excerpt_keeps_the_context_of_the_expression(con):
    """``name`` as a word is not the end of ``my_name``."""
    assert set(ask(con, {"matches": r"\bname\b"})) == {"edges"}
    assert ask(con, {"matches": "z*"})["near"]["excerpts"] == []


def test_a_very_long_match_is_cut(con):
    (excerpt,) = ask(con, {"matches": "(?s)start.*end"})["one"]["excerpts"]
    assert len(excerpt) < 500


@pytest.mark.parametrize(
    "filters", [None, {"locator": {"prefix": "file://"}}, {"text": {"ne": "x"}}]
)
def test_excerpts_need_a_condition_on_the_text(con, filters):
    with pytest.raises(FilterError, match="'excerpts'.*'contains'"):
        catalog.list_chunks(con, filters, excerpts=True)


def test_the_cursor_of_excerpts_is_not_the_one_of_texts(con):
    filters = {"text": {"contains": "name"}}
    first = catalog.list_chunks(con, filters, limit=1, excerpts=True)
    following = catalog.list_chunks(
        con, filters, limit=1, excerpts=True, cursor=first["next_cursor"]
    )
    assert following["chunks"][0]["excerpts"]
    with pytest.raises(catalog.CatalogError, match="stale"):
        catalog.list_chunks(con, filters, limit=1, cursor=first["next_cursor"])


@pytest.mark.requirement("191-exact-matches", "FR-009")
def test_nothing_is_stored_to_find_a_text(con):
    def stored():
        query = "SELECT table_name, column_name FROM duckdb_columns() ORDER BY ALL"
        return con.execute(query).fetchall()

    before = stored()
    assert ask(con, {"matches": r"\w+"})
    assert stored() == before
    columns = {column for table, column in before if table == "chunks"}
    assert "text" in columns
    assert not {name for name in columns if name.startswith("text_")}
