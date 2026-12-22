"""Tests for the read-only queries of the MCP data surface (issue #170)."""

import datetime

import duckdb
import pytest

from duckdb_vectors import catalog
from duckdb_vectors.attribute_stats import rebuild
from duckdb_vectors.filters import FilterError
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

# The background of features/the-agent-counts-and-lists-documents.feature.
SECTIONS = [
    ("a.md", "One", ["x"]),
    ("a.md", "Two", ["y"]),
    ("b.md", "One", ["x"]),
    ("b.md", "Two", []),
    ("c.md", "One", []),
]


def _chunks():
    positions: dict[str, int] = {}
    for name, title, topics in SECTIONS:
        position = positions[name] = positions.get(name, -1) + 1
        yield Chunk(
            chunk_id=f"{name}:{position}",
            text=f"section {title} of {name}",
            locator=f"file://{name}",
            position=position,
            title=title,
            metadata={"topics": topics} if topics else {},
        )


@pytest.fixture
def store(tmp_path):
    with VectorStore(db_path=str(tmp_path / "kb.duckdb"), backend="hashing") as opened:
        opened.put_vectors(list(_chunks()))
        rebuild(opened)
        yield opened


def _page(store, **changes):
    options = {
        "tool": "list_chunks",
        "order": "reading",
        "arguments": {"filters": None},
        "limit": 2,
        "cursor": None,
    } | changes
    return catalog.page(
        store._con,
        "SELECT chunk_id, locator, position FROM chunks",
        "locator, position, chunk_id",
        **options,
    )


@pytest.mark.parametrize("limit", [1, 2, 4, 5, 50])
def test_following_the_cursor_returns_each_item_once(store, limit):
    seen, totals, cursor = [], set(), None
    while True:
        rows, page = _page(store, limit=limit, cursor=cursor)
        assert page["returned"] == len(rows) <= limit
        seen += [row[0] for row in rows]
        totals.add(page["total"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == ["a.md:0", "a.md:1", "b.md:0", "b.md:1", "c.md:0"]
    assert totals == {5}


def test_an_empty_list_has_no_cursor(store):
    rows, page = catalog.page(
        store._con,
        "SELECT chunk_id FROM chunks WHERE false",
        "chunk_id",
        tool="list_chunks",
        order="reading",
        arguments={},
        limit=2,
        cursor=None,
    )
    assert rows == []
    assert page == {"returned": 0, "total": 0, "next_cursor": None}


def test_the_page_size_may_change_between_pages(store):
    _, first = _page(store, limit=1)
    rows, _ = _page(store, limit=3, cursor=first["next_cursor"])
    assert [row[0] for row in rows] == ["a.md:1", "b.md:0", "b.md:1"]


@pytest.mark.parametrize(
    "change",
    [
        {"tool": "list_documents"},
        {"order": "indexed_at"},
        {"arguments": {"filters": {"topics": "x"}}},
    ],
    ids=["tool", "order", "arguments"],
)
def test_a_cursor_is_refused_when_the_request_changes(store, change):
    _, first = _page(store)
    with pytest.raises(catalog.CatalogError, match="start again"):
        _page(store, cursor=first["next_cursor"], **change)


def test_a_cursor_is_refused_when_a_job_wrote_chunks(store):
    # The statistics are rebuilt at the end of a job: they do not tell yet.
    _, first = _page(store)
    store.put_vectors([next(_chunks())])
    with pytest.raises(catalog.CatalogError, match="start again"):
        _page(store, cursor=first["next_cursor"])


def test_a_cursor_is_refused_when_a_chunk_is_gone(store):
    _, first = _page(store)
    store._con.execute("DELETE FROM chunks WHERE chunk_id = 'a.md:0'")
    with pytest.raises(catalog.CatalogError, match="start again"):
        _page(store, cursor=first["next_cursor"])


@pytest.mark.parametrize("cursor", ["", "x", "bm90IGpzb24=", "W10=", "e30="])
def test_a_malformed_cursor_is_refused(store, cursor):
    with pytest.raises(catalog.CatalogError, match="cursor"):
        _page(store, cursor=cursor)


def test_an_index_without_chunk_is_not_an_index(tmp_path, store):
    catalog.require_index(store._con)
    with duckdb.connect() as con:
        with pytest.raises(catalog.CatalogError, match="no index yet"):
            catalog.require_index(con)
    with VectorStore(
        db_path=str(tmp_path / "empty.duckdb"), backend="hashing"
    ) as empty:
        with pytest.raises(catalog.CatalogError, match="no index yet"):
            catalog.require_index(empty._con)


def test_concepts_have_the_name_that_chunks_store(store):
    assert catalog.concept_iris(store._con) is None
    rows = {
        "concepts": [("urn:kb:database", "database", "", "")],
        "concept_edges": [],
        "chunk_subjects": [("a.md:0", "urn:kb:database")],
    }
    store.refresh_graph(rows, "urn:kb:")
    assert catalog.concept_iris(store._con) is None, "no prefix: an earlier release"
    store.refresh_graph(rows, "urn:kb:", {"kb": "urn:kb:"})
    assert catalog.concept_iris(store._con) == {"kb:database": "urn:kb:database"}


def test_times_are_given_in_utc():
    stamp = datetime.datetime(2026, 12, 22, 21, 46, 47, 814422)
    assert catalog.utc_text(stamp) == "2026-12-22T21:46:47.814422Z"
    assert catalog.utc_text(None) is None


def test_the_overview_counts_documents_and_keeps_to_ten(tmp_path):
    with VectorStore(db_path=str(tmp_path / "o.duckdb"), backend="hashing") as big:
        big.put_vectors(
            [
                Chunk(
                    chunk_id=f"{n}:{part}",
                    text="passage",
                    locator=f"file://f{n % 12:02}/d{n}.md" if n else "file://root.md",
                    position=part,
                    metadata={
                        "topics": [f"t{n % 11:02}"],
                        "document": {"title": "T" * 90},
                    }
                    if n
                    else {},
                )
                for n in range(36)
                for part in range(2)
            ]
        )
        answer = catalog.overview(big._con)
        assert (answer["documents"], answer["chunks"]) == (36, 72)
        assert answer["folders"][0] == {"value": "file://f01/", "documents": 3}
        assert len(answer["folders"]) == len(answer["topics"]) == 10
        # 35 documents over 11 topics: t01 and t02 have four, the others three.
        assert answer["topics"][:2] == [
            {"value": "t01", "documents": 4},
            {"value": "t02", "documents": 4},
        ]
        assert max(len(title) for title in answer["sample_titles"]) <= 60
        assert answer["attributes"] == 2
        assert answer["concepts"] == 0
        assert answer["clustering"] is None
        assert catalog.overview(big._con) == answer


@pytest.fixture
def library(tmp_path):
    """Three documents with titles, typed attributes and distinct times."""
    documents = {
        "z/one.md": [{"document": {"title": "Beta"}, "size": 3, "tags": ["b", "a"]}],
        "a/two.md": [
            {"document": {"title": "Alpha"}, "size": 3, "draft": True},
            {"document": {"title": "Alpha"}, "size": 4, "tags": ["a", "c"]},
        ],
        "m/three.md": [{"title": "own title"}],
    }
    with VectorStore(db_path=str(tmp_path / "l.duckdb"), backend="hashing") as opened:
        for day, (name, sections) in enumerate(documents.items(), start=1):
            chunks = [
                Chunk(
                    chunk_id=f"{name}:{n}",
                    text="passage",
                    locator=f"file://{name}",
                    position=n,
                    metadata=metadata,
                )
                for n, metadata in enumerate(sections)
            ]
            vectors = opened.embedder.embed([chunk.text for chunk in chunks])
            opened._write_rows(
                [(c, c.chunk_id, v) for c, v in zip(chunks, vectors, strict=True)],
                datetime.datetime(2026, 12, day, tzinfo=datetime.UTC),
            )
        rebuild(opened)
        yield opened._con


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        ("locator", ["a/two.md", "m/three.md", "z/one.md"]),
        ("title", ["a/two.md", "z/one.md", "m/three.md"]),
        ("indexed_at", ["m/three.md", "a/two.md", "z/one.md"]),
    ],
)
def test_documents_come_in_three_orders(library, order, expected):
    seen, cursor = [], None
    while True:
        answer = catalog.list_documents(library, order=order, limit=1, cursor=cursor)
        seen += [
            item["locator"].removeprefix("file://") for item in answer["documents"]
        ]
        cursor = answer["next_cursor"]
        if cursor is None:
            break
    assert seen == expected


def test_a_listed_document_has_its_figures_and_typed_attributes(library):
    answer = catalog.list_documents(
        library, attributes=["size", "tags", "draft", "$.title", "document.title"]
    )
    two, three, one = answer["documents"]
    assert two == {
        "locator": "file://a/two.md",
        "title": "Alpha",
        "chunks": 2,
        "indexed_at": "2026-12-02T00:00:00Z",
        "attributes": {
            "size": [3, 4],
            "tags": ["a", "c"],
            "draft": True,
            "document.title": "Alpha",
        },
    }
    assert three["title"] == "three.md"
    assert three["attributes"] == {"$.title": "own title"}
    assert one["attributes"] == {
        "size": 3,
        "tags": ["a", "b"],
        "document.title": "Beta",
    }
    assert "attributes" not in catalog.list_documents(library)["documents"][0]


def test_attributes_must_exist(library):
    with pytest.raises(FilterError, match="unknown attribute 'sizes'.*size"):
        catalog.list_documents(library, attributes=["sizes"])
    with pytest.raises(FilterError, match="built-in field.*'\\$.title'"):
        catalog.list_documents(library, attributes=["title"])


def test_documents_are_counted_with_all_their_chunks(library):
    assert catalog.count_documents(library) == {"documents": 3, "chunks": 4}
    draft = {"draft": {"eq": True}}
    assert catalog.count_documents(library, draft) == {"documents": 1, "chunks": 2}


@pytest.fixture
def irregular(tmp_path):
    """Attributes as people write them: one topic or a list, and long texts."""
    sections = [
        {"topics": "sql", "title": "own", "summary": "s" * 500, "code": 7},
        {"topics": ["sql", "etl"], "sources": [{"name": "n1"}], "code": "7"},
        {"topics": ["etl"], "my key": 3},
    ]
    with VectorStore(db_path=str(tmp_path / "i.duckdb"), backend="hashing") as opened:
        opened.put_vectors(
            [
                Chunk(
                    chunk_id=f"{n}",
                    text="passage",
                    locator=f"file://{n}.md",
                    metadata=metadata,
                )
                for n, metadata in enumerate(sections)
            ]
        )
        yield opened._con


def test_one_attribute_written_two_ways_is_one_attribute(irregular):
    (item,) = catalog.describe_attributes(irregular, ["topics"])["attributes"]
    assert (item["list"], item["documents"], item["missing"]) == (True, 3, 0)
    values = catalog.list_values(irregular, "topics")["values"]
    assert [(v["value"], v["documents"]) for v in values] == [("etl", 2), ("sql", 2)]
    for value in values:
        counted = catalog.count_documents(irregular, {"topics": {"eq": value["value"]}})
        assert counted["documents"] == value["documents"]


def test_every_described_name_and_example_can_be_used(irregular):
    names = [
        item["name"] for item in catalog.describe_attributes(irregular)["attributes"]
    ]
    assert "$.title" in names, "the built-in field owns the bare name"
    assert {"sources[*].name", "my key"} <= set(names)
    for item in catalog.describe_attributes(irregular, names)["attributes"]:
        assert item["name"] in names
        found = catalog.count_documents(irregular, item["example"])
        assert found["documents"] > 0, item


def test_types_are_kept_apart(irregular):
    (item,) = catalog.describe_attributes(irregular, ["code"])["attributes"]
    assert item["type"] == "mixed"
    values = catalog.list_values(irregular, "code")["values"]
    assert {(type(v["value"]), v["value"]) for v in values} == {(int, 7), (str, "7")}


def test_long_values_do_not_flood_the_answer(irregular):
    (item,) = catalog.describe_attributes(irregular, ["summary"])["attributes"]
    assert item["top_values"] == []
    assert item["example"] == {"summary": {"exists": True}}
    (value,) = catalog.list_values(irregular, "summary")["values"]
    assert value["truncated"] is True and len(value["value"]) == 200


def test_values_are_filtered_by_prefix(irregular):
    values = catalog.list_values(irregular, "topics", prefix="SQ")
    assert [value["value"] for value in values["values"]] == ["sql"]
    assert values["total"] == 1


def test_an_unknown_attribute_has_no_values(irregular):
    for call in (
        lambda: catalog.list_values(irregular, "topik"),
        lambda: catalog.describe_attributes(irregular, ["topik"]),
    ):
        with pytest.raises(FilterError, match="unknown attribute 'topik'.*topics"):
            call()
