"""Tests for the read-only queries of the MCP data surface (issue #170)."""

import datetime
import json
from pathlib import Path

import duckdb
import pytest

from duckdb_vectors import catalog
from duckdb_vectors.attribute_stats import rebuild
from duckdb_vectors.config import Settings
from duckdb_vectors.filters import FilterError
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

# Three documents with topics at section level: some sections have none.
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-019")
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-020")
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-020")
def test_a_cursor_is_refused_when_a_job_wrote_chunks(store):
    # The statistics are rebuilt at the end of a job: they do not tell yet.
    _, first = _page(store)
    store.put_vectors([next(_chunks())])
    with pytest.raises(catalog.CatalogError, match="start again"):
        _page(store, cursor=first["next_cursor"])


@pytest.mark.requirement("170-mcp-data-surface", "FR-020")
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
    assert catalog.concept_iris(store._con) == {"urn:kb:database": "urn:kb:database"}
    store._con.execute("DELETE FROM index_state WHERE key = 'graph_prefixes'")
    assert catalog.concept_iris(store._con) is None, "an earlier release"
    store.refresh_graph(rows, "urn:kb:", {"kb": "urn:kb:"})
    assert catalog.concept_iris(store._con) == {"kb:database": "urn:kb:database"}


@pytest.mark.requirement("170-mcp-data-surface", "FR-024")
def test_times_are_given_in_utc():
    stamp = datetime.datetime(2026, 12, 22, 21, 46, 47, 814422)
    assert catalog.utc_text(stamp) == "2026-12-22T21:46:47.814422Z"
    assert catalog.utc_text(None) is None


@pytest.mark.requirement("170-mcp-data-surface", "FR-011")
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
        assert answer["cluster_drafts"] == []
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-015", "FR-019")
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-015")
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-014")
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-007")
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


@pytest.mark.requirement("170-mcp-data-surface", "FR-017")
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


def test_a_value_written_two_ways_is_listed_once(tmp_path):
    with VectorStore(db_path=str(tmp_path / "w.duckdb"), backend="hashing") as opened:
        opened.put_vectors(
            [
                Chunk(
                    chunk_id=f"{n}",
                    text="passage",
                    locator="file://a.md",
                    position=n,
                    metadata={"topics": topics},
                )
                for n, topics in enumerate(["sql", ["sql", "etl"]])
            ]
        )
        (item,) = catalog.list_documents(opened._con, attributes=["topics"])[
            "documents"
        ]
    assert sorted(item["attributes"]["topics"]) == ["etl", "sql"]


@pytest.fixture
def sections(tmp_path):
    """One document of 120 sections, the first one in three chunks."""
    titles = ["Part 0", "Part 0", *[f"Part {n}" for n in range(120)]]
    with VectorStore(db_path=str(tmp_path / "s.duckdb"), backend="hashing") as opened:
        opened.put_vectors(
            [
                Chunk(
                    chunk_id=f"a.md:{n}",
                    text="12345",
                    locator="file://a.md",
                    position=n,
                    title=title,
                    metadata={"step": n, "note": "n" * 500, "kind": "guide"},
                )
                for n, title in enumerate(titles)
            ]
        )
        yield opened._con


@pytest.mark.requirement("170-mcp-data-surface", "FR-013")
def test_a_described_document_is_bounded(sections):
    (item,) = catalog.describe_documents(sections, ["file://a.md"])["documents"]
    assert (item["title"], item["chunks"]) == ("a.md", 122)
    assert item["characters"] == 610
    assert item["outline"][:2] == [
        {"title": "Part 0", "position": 0, "chunks": 3},
        {"title": "Part 1", "position": 3, "chunks": 1},
    ]
    assert (len(item["outline"]), item["outline_truncated"]) == (100, True)
    assert item["attributes"]["kind"] == "guide"
    assert item["attributes"]["step"] == list(range(20))
    assert item["attributes"]["note"] == "n" * 200
    assert item["attributes_truncated"] == ["note", "step"]


def test_a_document_is_described_once(sections):
    answer = catalog.describe_documents(sections, ["file://a.md"] * 2)
    assert len(answer["documents"]) == 1


@pytest.mark.requirement("170-mcp-data-surface", "FR-022")
def test_chunks_carry_the_attributes_that_are_asked(irregular):
    chunks = catalog.list_chunks(irregular, attributes=["topics", "my key"])["chunks"]
    assert [item["attributes"] for item in chunks] == [
        {"topics": "sql"},
        {"topics": ["etl", "sql"]},
        {"topics": ["etl"], "my key": 3},
    ]


def test_chunks_match_one_by_one(irregular):
    filters = {"topics": {"eq": "sql"}, "position": {"eq": 0}}
    answer = catalog.list_chunks(irregular, filters, order="indexed_at", limit=1)
    assert (answer["returned"], answer["total"]) == (1, 2)
    assert answer["next_cursor"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-016")
@pytest.mark.parametrize(
    ("order", "expected"),
    [
        ("reading", ["a/two.md:0", "a/two.md:1", "m/three.md:0", "z/one.md:0"]),
        ("indexed_at", ["m/three.md:0", "a/two.md:0", "a/two.md:1", "z/one.md:0"]),
    ],
)
def test_chunks_come_in_two_orders(library, order, expected):
    chunks = catalog.list_chunks(library, order=order)["chunks"]
    assert [item["chunk_id"] for item in chunks] == expected
    assert all({"text", "title", "locator", "position"} <= set(c) for c in chunks)


def test_describing_many_documents_stays_small(tmp_path):
    """An attribute that changes with every section must not fill the answer."""
    with VectorStore(db_path=str(tmp_path / "m.duckdb"), backend="hashing") as opened:
        opened.put_vectors(
            [
                Chunk(
                    chunk_id=f"{name}:{n}",
                    text="passage",
                    locator=f"file://{name}.md",
                    position=n,
                    title=f"Part {n}",
                    metadata={"context": f"{n:03} " + "about this section " * 9},
                )
                for name in range(20)
                for n in range(30)
            ]
        )
        locators = [f"file://{name}.md" for name in range(20)]
        documents = catalog.describe_documents(opened._con, locators)["documents"]
        (alone,) = catalog.describe_documents(opened._con, locators[:1])["documents"]
    for item in documents:
        assert len(item["attributes"]["context"]) == 1
        assert item["attributes_truncated"] == ["context"]
        assert (len(item["outline"]), item["outline_truncated"]) == (20, True)
    assert (len(alone["outline"]), alone["outline_truncated"]) == (30, False)


@pytest.fixture
def scheme_store(tmp_path):
    """``fixtures/skos`` indexed with its scheme."""
    pages = Path(__file__).resolve().parent.parent / "fixtures" / "skos"
    settings = Settings(
        manifest=pages / "skos-hierarchy.yaml",
        db_path=str(tmp_path / "skos.duckdb"),
        backend="hashing",
    )
    with VectorStore(settings=settings) as opened:
        index_folder(opened, str(pages))
        yield opened._con


@pytest.mark.requirement("170-mcp-data-surface", "FR-006", "FR-018")
def test_every_listed_concept_counts_what_its_filter_finds(scheme_store):
    """SC-006: the figures and the filter agree, for every concept."""
    answer = catalog.list_concepts(scheme_store, depth=20, limit=200)
    stored = scheme_store.execute("SELECT count(*) FROM concepts").fetchone()
    assert answer["returned"] == answer["total"] == stored[0]
    assert max(item["level"] for item in answer["concepts"]) == 3
    assert any(item["documents_under"] for item in answer["concepts"])
    carried = {
        item["value"]
        for item in catalog.list_values(scheme_store, "skos.subject")["values"]
    }
    for item in answer["concepts"]:
        under = {"skos.subject": {"under": item["id"]}}
        found = catalog.count_documents(scheme_store, under)["documents"]
        assert found == item["documents_under"], item
        if item["id"] in carried:
            own = {"skos.subject": {"eq": item["id"]}}
            assert (
                catalog.count_documents(scheme_store, own)["documents"]
                == item["documents"]
            )
        else:
            assert item["documents"] == 0


@pytest.mark.requirement("170-mcp-data-surface", "FR-018")
def test_concepts_come_in_tree_order_and_are_bounded(scheme_store):
    everything = catalog.list_concepts(scheme_store, depth=20, limit=200)
    names = [item["id"] for item in everything["concepts"]]
    start = names.index("kb:database")
    assert names[start : start + 4] == [
        "kb:database",
        "kb:duckdb",
        "kb:extension",
        "kb:postgresql",
    ]
    first = catalog.list_concepts(scheme_store, depth=20, limit=2)
    assert (first["returned"], first["total"]) == (2, len(names))
    assert [item["id"] for item in first["concepts"]] == names[:2]
    tops = catalog.list_concepts(scheme_store, depth=1)["concepts"]
    assert {item["level"] for item in tops} == {1}


@pytest.mark.requirement("170-mcp-data-surface", "FR-018")
def test_a_root_is_an_id_or_an_iri(scheme_store):
    by_id = catalog.list_concepts(scheme_store, "kb:database")
    assert by_id == catalog.list_concepts(scheme_store, "urn:local:fixture:database")
    with pytest.raises(catalog.CatalogError, match="'kb:databse'.*kb:database"):
        catalog.list_concepts(scheme_store, "kb:databse")


def test_a_concept_keeps_its_shortest_level(tmp_path):
    """``leaf`` is under ``top`` directly, and through ``middle``."""
    broader = [("middle", "top"), ("leaf", "top"), ("leaf", "middle")]
    with VectorStore(db_path=str(tmp_path / "g.duckdb"), backend="hashing") as opened:
        opened.refresh_graph(
            {
                "concepts": [
                    (f"urn:{n}", n, "", "") for n in ("leaf", "middle", "top")
                ],
                "concept_edges": [
                    (f"urn:{a}", f"urn:{b}", "broader") for a, b in broader
                ],
                "chunk_subjects": [],
            },
            "urn:",
            {"k": "urn:"},
        )
        answer = catalog.list_concepts(opened._con, depth=2)
    levels = {item["id"]: item["level"] for item in answer["concepts"]}
    assert levels == {"k:top": 1, "k:leaf": 2, "k:middle": 2}
    (leaf,) = [item for item in answer["concepts"] if item["id"] == "k:leaf"]
    assert leaf["broader"] == ["k:middle", "k:top"]


def test_a_path_without_scheme_names_its_document(store):
    named = catalog.describe_documents(store._con, ["a.md", "file://b.md"])
    assert [item["locator"] for item in named["documents"]] == [
        "file://a.md",
        "file://b.md",
    ]
    with pytest.raises(catalog.CatalogError, match="unknown locator 'z.md'"):
        catalog.describe_documents(store._con, ["z.md"])


def test_attributes_described_together_are_those_described_alone(library):
    listed = catalog.describe_attributes(library)["attributes"]
    names = [item["name"] for item in listed]
    for filters in (None, {"locator": {"prefix": "file://"}}):
        together = catalog.describe_attributes(library, names[:10], filters)[
            "attributes"
        ]
        alone = [
            catalog.describe_attributes(library, [name], filters)["attributes"][0]
            for name in names[:10]
        ]
        assert together == alone


@pytest.fixture
def typed(tmp_path):
    """Attributes of each type, two of them different in each section."""
    ann = {"owner": "ann", "reviewed": True, "due": "2026-05-30"}
    bob = {"owner": "bob", "reviewed": False, "due": "2026-06-30"}
    sections = [
        ("a.md", 0, {**ann, "effort": 1, "topics": ["x", "y"]}),
        ("a.md", 1, {**ann, "effort": 9, "topics": ["y"]}),
        ("b.md", 0, {**bob, "effort": 5, "topics": ["y"]}),
        ("c.md", 0, {}),
    ]
    with VectorStore(db_path=str(tmp_path / "t.duckdb"), backend="hashing") as opened:
        opened.put_vectors(
            [
                Chunk(
                    chunk_id=f"{name}:{position}",
                    text="passage",
                    locator=f"file://{name}",
                    position=position,
                    metadata=metadata,
                )
                for name, position, metadata in sections
            ]
        )
        yield opened._con


@pytest.mark.requirement("170-mcp-data-surface", "FR-012")
def test_every_attribute_has_one_short_entry(typed):
    assert catalog.describe_attributes(typed)["attributes"] == [
        {"name": "due", "type": "string", "list": False, "documents": 2},
        {"name": "effort", "type": "number", "list": False, "documents": 2},
        {"name": "owner", "type": "string", "list": False, "documents": 2},
        {"name": "reviewed", "type": "boolean", "list": False, "documents": 2},
        {"name": "topics", "type": "string", "list": True, "documents": 2},
    ]


@pytest.mark.requirement("170-mcp-data-surface", "FR-012")
def test_a_named_attribute_is_described_in_detail(typed):
    names = ["owner", "effort", "reviewed", "due", "topics"]
    items = catalog.describe_attributes(typed, names)["attributes"]
    described = {item["name"]: item for item in items}
    assert {
        name: (item["type"], item["level"]) for name, item in described.items()
    } == {
        "owner": ("string", "document"),
        "effort": ("number", "section"),
        "reviewed": ("boolean", "document"),
        "due": ("string", "document"),
        "topics": ("string", "section"),
    }
    assert {(item["documents"], item["missing"]) for item in items} == {(2, 1)}
    assert described["effort"]["shape"] == {"min": 1, "median": 5, "max": 9}
    assert described["due"]["shape"] == {"first": "2026-05-30", "last": "2026-06-30"}
    assert described["topics"]["distinct"] == 2
    assert described["topics"]["top_values"] == [
        {"value": "y", "documents": 2},
        {"value": "x", "documents": 1},
    ]
    assert described["reviewed"]["top_values"] == [
        {"value": False, "documents": 1},
        {"value": True, "documents": 1},
    ]
    assert {"eq", "gt", "lte"} <= set(described["effort"]["operators"])
    assert {"prefix", "gte"} <= set(described["due"]["operators"])
    assert "all" in described["topics"]["operators"]
    assert "gt" not in described["owner"]["operators"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-007")
def test_the_example_of_each_type_finds_documents(typed):
    names = ["owner", "effort", "reviewed", "due", "topics"]
    for item in catalog.describe_attributes(typed, names)["attributes"]:
        assert catalog.count_documents(typed, item["example"])["documents"], item


@pytest.mark.requirement("170-mcp-data-surface", "FR-001", "FR-012", "FR-017")
def test_the_figures_of_an_attribute_follow_the_filter(typed):
    bob = {"owner": {"eq": "bob"}}
    (item,) = catalog.describe_attributes(typed, ["topics"], bob)["attributes"]
    assert (item["documents"], item["missing"], item["distinct"]) == (1, 0, 1)
    assert item["top_values"] == [{"value": "y", "documents": 1}]
    values = catalog.list_values(typed, "topics", filters=bob)["values"]
    assert values == [{"value": "y", "documents": 1, "chunks": 1}]


@pytest.mark.requirement("170-mcp-data-surface", "FR-017", "FR-019")
def test_every_value_is_returned_once_the_most_frequent_first(tmp_path):
    with VectorStore(db_path=str(tmp_path / "v.duckdb"), backend="hashing") as opened:
        opened.put_vectors(
            [
                Chunk(
                    chunk_id=f"v{n}.md:{part}",
                    text="passage",
                    locator=f"file://v{n}.md",
                    position=part,
                    metadata={"code": [f"c{n:03}", "all"]},
                )
                for n in range(60)
                for part in range(2)
            ]
        )
        pages, cursor = [], None
        while not pages or cursor:
            pages.append(catalog.list_values(opened._con, "code", cursor=cursor))
            cursor = pages[-1]["next_cursor"]
    assert len(pages) > 1
    values = [item for page in pages for item in page["values"]]
    assert [item["value"] for item in values] == [
        "all",
        *(f"c{n:03}" for n in range(60)),
    ]
    assert values[0] == {"value": "all", "documents": 60, "chunks": 120}
    assert values[1] == {"value": "c000", "documents": 1, "chunks": 2}
    assert {page["total"] for page in pages} == {61}


@pytest.mark.requirement("170-mcp-data-surface", "FR-011")
def test_the_overview_does_not_grow_with_the_documents(tmp_path):
    with VectorStore(db_path=str(tmp_path / "g.duckdb"), backend="hashing") as big:
        big.put_vectors(
            [
                Chunk(
                    chunk_id=f"{n}",
                    text="passage",
                    locator=f"file://{'guides' if n % 2 else 'notes'}/page-{n:03}.md",
                    metadata={
                        "topics": [f"topic-{n % 40}"],
                        "document": {"title": f"Page {n}"},
                    },
                )
                for n in range(500)
            ]
        )
        answer = catalog.overview(big._con)
    assert answer["documents"] == 500
    assert len(json.dumps(answer, default=str)) / 4 < 1000


@pytest.mark.requirement("170-mcp-data-surface", "FR-018")
@pytest.mark.parametrize(
    ("root", "depth", "expected"),
    [
        ("k:top", 2, [("k:top", 1), ("k:left", 2), ("k:right", 2)]),
        ("k:left", 2, [("k:left", 2), ("k:leaf", 3)]),
        ("k:leaf", 2, [("k:leaf", 3)]),
    ],
)
def test_a_branch_starts_at_any_level(tmp_path, root, depth, expected):
    edges = [("left", "top"), ("right", "top"), ("leaf", "left")]
    with VectorStore(db_path=str(tmp_path / "b.duckdb"), backend="hashing") as opened:
        opened.refresh_graph(_graph(edges, extra=["apart"]), "urn:", {"k": "urn:"})
        answer = catalog.list_concepts(opened._con, root, depth)
    assert [(item["id"], item["level"]) for item in answer["concepts"]] == expected
    assert answer["returned"] == answer["total"] == len(expected)


def _graph(edges, extra=(), subjects=()):
    """Rows of a scheme where each edge goes from a concept to a broader one."""
    names = sorted({name for edge in edges for name in edge} | set(extra))
    return {
        "concepts": [(f"urn:{name}", name, "", "") for name in names],
        "concept_edges": [(f"urn:{a}", f"urn:{b}", "broader") for a, b in edges],
        "chunk_subjects": [(chunk, f"urn:{name}") for chunk, name in subjects],
    }


@pytest.mark.requirement("170-mcp-data-surface", "FR-006", "FR-018")
@pytest.mark.parametrize(
    ("edges", "under"),
    [
        # A cycle: each concept is under the other one.
        ([("one", "two"), ("two", "one")], {"k:one": 2, "k:two": 2}),
        # Two parents: the document of the child counts once under each.
        ([("child", "one"), ("child", "two")], {"k:one": 2, "k:two": 2, "k:child": 1}),
    ],
)
def test_an_irregular_scheme_stays_finite(store, edges, under):
    subjects = [
        ("a.md:0", "one"),
        ("b.md:0", "two"),
        ("c.md:0", "child"),
        ("a.md:1", "child"),
    ]
    held = {name for edge in edges for name in edge}
    # In the second scheme, ``a.md`` has a concept and a narrower one.
    subjects = [item for item in subjects if item[1] in held]
    store.refresh_graph(_graph(edges, subjects=subjects), "urn:", {"k": "urn:"})
    concepts = catalog.list_concepts(store._con, depth=10)["concepts"]
    assert len(concepts) == len(held)
    for item in concepts:
        found = catalog.count_documents(
            store._con, {"skos.subject": {"under": item["id"]}}
        )
        assert item["documents_under"] == found["documents"], item


@pytest.mark.requirement("170-mcp-data-surface", "FR-011", "FR-018")
def test_concepts_that_cannot_be_read_say_why(store):
    answer = catalog.list_concepts(store._con)
    assert answer["available"] is False
    assert "no SKOS scheme" in answer["reason"]
    store.refresh_graph(_graph([("low", "top")]), "urn:", {"k": "urn:"})
    assert catalog.list_concepts(store._con)["available"] is True
    store._con.execute("DELETE FROM index_state WHERE key = 'graph_prefixes'")
    answer = catalog.list_concepts(store._con)
    assert answer["available"] is False
    assert "index the knowledge base again" in answer["reason"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-008")
@pytest.mark.parametrize(
    ("name", "advice"),
    [
        ("text", "`list_chunks` return it"),
        ("title", "`list_chunks` return"),
        ("locator", "`list_chunks` return"),
        ("position", "`list_chunks` returns it"),
        ("indexed_at", "`list_documents` returns it"),
        ("cluster_group", "`filters`"),
    ],
)
def test_the_error_for_a_built_in_field_gives_advice_that_works(typed, name, advice):
    with pytest.raises(FilterError) as caught:
        catalog.list_chunks(typed, attributes=[name])
    assert "built-in field" in str(caught.value)
    assert advice in str(caught.value)
    assert "$." not in str(caught.value), "no document has such an attribute"


def test_the_fields_named_in_the_advice_are_in_the_answers(typed):
    (document, *_) = catalog.list_documents(typed)["documents"]
    (chunk, *_) = catalog.list_chunks(typed)["chunks"]
    assert {"locator", "title", "indexed_at"} <= set(document)
    assert {"locator", "title", "position"} <= set(chunk)
