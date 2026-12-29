"""Drafts of groups: saving, replacing, reading, and knowing when they are old."""

import asyncio
import inspect
import json
from typing import Literal, get_overloads

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from duckdb_vectors import (
    CatalogError as PublicCatalogError,
)
from duckdb_vectors import (
    ClusterDeletion,
    ClusterDescription,
    ClusterDraft,
    ClusterDrafts,
    ReadOnlyDatabaseError,
    Settings,
    build_server,
    catalog,
    cluster_documents,
    describe_clusters,
    drafts,
)
from duckdb_vectors.catalog import CatalogError
from duckdb_vectors.filters import FilterError
from duckdb_vectors.store import VectorStore

FAMILIES = {
    "engine": "turbine thrust compressor nozzle blade rotor",
    "wing": "airfoil lift flap spar slat aileron",
    "cabin": "seat galley window aisle luggage carpet",
}


def page(family: str, number: int, words: str = "") -> dict:
    return {
        "chunk_id": f"{family}-{number}.md:0",
        "text": f"{FAMILIES[family]} item{number} {words}",
        "metadata": {
            "locator": f"file://{family}-{number}.md",
            "topics": [family.title()] if number else [],
            "section_path": family,
        },
    }


def write(store: VectorStore, pages: list[dict]) -> None:
    store.add_texts(
        [item["chunk_id"] for item in pages],
        [item["text"] for item in pages],
        metadatas=[item["metadata"] for item in pages],
    )


@pytest.fixture
def store(tmp_path):
    with VectorStore(db_path=str(tmp_path / "kb.duckdb"), backend="hashing") as held:
        sizes = {"engine": 5, "wing": 4, "cabin": 3}
        write(
            held, [page(name, n) for name, size in sizes.items() for n in range(size)]
        )
        yield held


def saved(store, *args, **options) -> drafts.Draft:
    draft = drafts.make(store._con, *args, **options)
    drafts.save(store._con, draft)
    return draft


def documents(store, group: str) -> set[str]:
    answer = catalog.list_documents(store._con, {"cluster_group": {"eq": group}})
    return {
        item["locator"].split("//")[1].split("-")[0] for item in answer["documents"]
    }


def test_a_draft_holds_the_families(store):
    draft = saved(store, "categories", groups=3)
    groups = drafts.summary(draft, saved=True).groups
    assert [group.documents for group in groups] == [5, 4, 3]
    assert documents(store, "categories/1") == {"engine"}
    assert documents(store, "categories/2") == {"wing"}


@pytest.mark.requirement("170-knowledge-loop", "FR-005")
def test_a_draft_replaces_the_one_of_the_same_name_only(store):
    saved(store, "categories", groups=3)
    first = drafts.describe(store._con, "categories")
    draft = drafts.make(store._con, "categories", groups=2, name="other")
    assert drafts.save(store._con, draft) is False
    assert drafts.save(store._con, draft) is True
    assert drafts.describe(store._con, "categories") == first
    assert {item.name for item in drafts.listing(store._con).drafts} == {
        "categories",
        "other",
    }


@pytest.mark.requirement("170-knowledge-loop", "FR-008")
def test_deleting_a_draft_leaves_the_others(store):
    saved(store, "categories", groups=3)
    saved(store, "categories", groups=3, name="other")
    drafts.delete_draft(store._con, "other")
    assert documents(store, "categories/1") == {"engine"}
    with pytest.raises(FilterError, match="unknown group 'other/1'"):
        documents(store, "other/1")
    with pytest.raises(CatalogError, match="unknown draft 'other'"):
        drafts.delete_draft(store._con, "other")


@pytest.mark.parametrize("name", ["Bad", "a b", "a/b", "-a", "a" * 51, "é"])
def test_a_name_that_is_not_a_slug_is_refused(store, name):
    with pytest.raises(CatalogError, match="invalid name"):
        drafts.make(store._con, "categories", name=name)


@pytest.mark.requirement("170-knowledge-loop", "FR-007")
def test_the_limit_is_checked_before_the_work(store, monkeypatch):
    monkeypatch.setattr(drafts, "MAX_CHUNKS", 11)
    with pytest.raises(CatalogError, match="12 chunks to group, above the limit of 11"):
        drafts.make(store._con, "facets")
    monkeypatch.setattr(drafts, "MAX_CHUNKS", 100)
    monkeypatch.setattr(drafts, "MAX_REVISION_DOCUMENTS", 11)
    with pytest.raises(CatalogError, match="12 documents to group"):
        drafts.make(store._con, "revisions")


def test_a_filter_that_matches_nothing(store):
    with pytest.raises(CatalogError, match="no document matches"):
        drafts.make(store._con, "categories", {"locator": {"eq": "file://none.md"}})


def test_a_draft_cannot_replace_its_own_scope(store):
    saved(store, "categories", groups=3)
    own = {"cluster_group": {"in": ["categories/1", "categories/2"]}}
    with pytest.raises(CatalogError, match="give another name"):
        drafts.make(store._con, "categories", own)
    assert drafts.make(store._con, "categories", own, name="part").name == "part"


def state(store) -> str:
    return drafts.listing(store._con).drafts[0].state


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_changed_text_makes_the_draft_outdated(store):
    saved(store, "categories", groups=3)
    assert state(store) == "current"
    write(store, [page("engine", 1, "changed")])
    assert state(store) == "outdated"
    write(store, [page("engine", 1)])
    assert state(store) == "current"


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_document_that_leaves_the_scope_makes_the_draft_outdated(store):
    saved(store, "categories", groups=3)
    store.delete_vectors(["wing-1.md:0"])
    assert state(store) == "outdated"


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_label_alone_does_not_make_it_outdated(store):
    saved(store, "categories", groups=3)
    labelled = page("engine", 1)
    labelled["metadata"]["topics"] = ["New"]
    write(store, [labelled])
    assert state(store) == "current"


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_only_the_scope_counts(store):
    saved(store, "categories", {"topics": {"eq": "Engine"}}, 2)
    write(store, [page("wing", 1, "changed")])
    assert state(store) == "current"
    write(store, [page("engine", 9)])
    assert state(store) == "outdated"


def test_a_filter_that_no_longer_applies_is_outdated(store):
    saved(store, "categories", groups=3)
    saved(store, "categories", {"cluster_group": {"eq": "categories/1"}}, name="part")
    drafts.delete_draft(store._con, "categories")
    assert state(store) == "outdated"


@pytest.mark.requirement("170-knowledge-loop", "FR-009", "FR-010")
def test_the_description_has_the_evidence(store):
    saved(store, "categories", groups=3)
    answer = drafts.describe(store._con, "categories", ["categories/1", 3])
    assert [group.id for group in answer.groups] == [
        "categories/1",
        "categories/3",
    ]
    assert answer.more == 1
    group = answer.groups[0]
    assert set(group.terms) == set(FAMILIES["engine"].split())
    assert group.topics == {"Engine": 0.8}
    assert group.concepts == {}
    assert len(group.members) == 3
    assert all("turbine" in item.text for item in group.passages)


@pytest.mark.requirement("170-knowledge-loop", "FR-009")
def test_the_description_has_the_size_the_headings_and_the_concepts(store):
    rows = [page(name, n) for name in ("engine", "wing") for n in range(4)]
    titles: list[str] = []
    for row in rows:
        family = row["metadata"]["section_path"]
        titles.append(f"Care of the {family}")
        if family == "wing" and not row["chunk_id"].startswith("wing-3"):
            row["metadata"]["skos"] = {"subject": ["kb:lift"]}
    store.add_texts(
        [row["chunk_id"] for row in rows],
        [row["text"] for row in rows],
        metadatas=[row["metadata"] for row in rows],
        titles=titles,
    )
    held = {"locator": {"in": [row["metadata"]["locator"] for row in rows]}}
    saved(store, "categories", held, 2)
    groups = drafts.describe(store._con, "categories").groups
    wing = next(group for group in groups if "airfoil" in group.terms)
    assert wing.documents == 4
    assert wing.concepts == {"kb:lift": 0.75}
    assert wing.headings == ["Care of the wing"]


def test_an_unknown_group_is_named(store):
    saved(store, "categories", groups=3)
    for group in ("categories/9", "other/1", 0, "x"):
        with pytest.raises(CatalogError, match="categories/1 to categories/3"):
            drafts.describe(store._con, "categories", [group])


@pytest.mark.requirement("170-knowledge-loop", "FR-011")
def test_ungrouped_members_can_be_selected(store):
    write(store, [page("engine", 7) | {"text": "zebra giraffe"}])
    draft = saved(store, "categories", groups=4)
    assert len(draft.grouping.ungrouped) == 1
    assert catalog.count_documents(
        store._con, {"cluster_group": {"eq": "categories/0"}}
    ) == {"documents": 1, "chunks": 1}


@pytest.mark.requirement("170-knowledge-loop", "FR-011")
def test_a_facet_selects_sections(store):
    rows = []
    for number in range(6):
        for at, (name, words) in enumerate(FAMILIES.items()):
            rows.append(
                {
                    "chunk_id": f"book-{number}.md:{at}",
                    "text": f"{words} item{number}",
                    "metadata": {
                        "locator": f"file://book-{number}.md",
                        "section_path": f"book/{name}",
                    },
                }
            )
    write(store, rows)
    books = {"locator": {"prefix": "file://book"}}
    draft = saved(store, "facets", books, 3)
    assert [len(group.members) for group in draft.grouping.groups] == [6, 6, 6]
    answer = catalog.list_chunks(store._con, {"cluster_group": {"eq": "facets/1"}})
    assert answer["total"] == 6
    assert len({item["text"].split()[0] for item in answer["chunks"]}) == 1
    rest = {"cluster_group": {"nin": ["facets/1", "facets/2"]}, **books}
    assert catalog.list_chunks(store._con, rest)["total"] == 6
    described = drafts.describe(store._con, "facets", ["1"]).groups[0]
    assert described.sections == 6
    assert described.members[0].count("#book/") == 1


def test_a_new_draft_makes_the_cursor_of_its_members_stale(store):
    saved(store, "categories", groups=3)
    selected = {"cluster_group": {"eq": "categories/1"}}
    first = catalog.list_documents(store._con, selected, limit=2)
    everything = catalog.list_documents(store._con, limit=2)
    saved(store, "categories", groups=2)
    with pytest.raises(CatalogError, match="stale"):
        catalog.list_documents(
            store._con, selected, limit=2, cursor=first["next_cursor"]
        )
    assert catalog.list_documents(
        store._con, limit=2, cursor=everything["next_cursor"]
    )["documents"]


def test_a_store_without_draft(store):
    assert drafts.listing(store._con).drafts == []
    with pytest.raises(CatalogError, match="call cluster_documents first"):
        drafts.describe(store._con, "categories")
    with pytest.raises(FilterError, match="call cluster_documents first"):
        documents(store, "categories/1")


@pytest.mark.requirement("170-knowledge-loop", "FR-010")
@pytest.mark.parametrize("kind", ["categories", "facets"])
def test_ten_groups_fit_in_a_short_answer(store, kind):
    """SC-005: at most 3,000 tokens for ten groups."""
    words = [[f"w{group}x{word}" for word in range(40)] for group in range(12)]
    rows = [
        {
            "chunk_id": f"g{group}-{number}.md:{group if kind == 'facets' else 0}",
            "text": " ".join(words[group]) + " long text" * 50,
            "metadata": {
                "locator": f"file://folder/of/documents/{page}.md",
                "section_path": f"a-long-title-of-the-document/section-{group}/"
                "and-the-long-title-of-one-of-its-parts",
                "topics": [f"Topic {label} of the group" for label in range(6)],
            },
        }
        for group in range(12)
        for number in range(4)
        for page in [f"n{number}" if kind == "facets" else f"g{group}-{number}"]
    ]
    write(store, rows)
    saved(store, kind, {"locator": {"prefix": "file://folder"}}, 12)
    answer = drafts.describe(store._con, kind)
    assert len(answer.groups) == 10
    assert len(json.dumps(answer.model_dump(), indent=2)) // 4 <= 3000


@pytest.mark.requirement("170-knowledge-loop", "FR-002")
def test_only_the_documents_of_the_filter_are_grouped(store):
    engines = {"topics": {"in": ["Engine", "Wing"]}}
    draft = drafts.make(store._con, "categories", engines, groups=2)
    answer = drafts.summary(draft, saved=False)
    assert answer.members == 7  # the first page of each family has no topic
    held = sum(group.documents for group in answer.groups)
    assert held + answer.ungrouped == answer.members


@pytest.mark.requirement("170-knowledge-loop", "FR-005", "FR-008")
def test_the_list_of_drafts_has_their_request_and_date(store):
    wings = {"topics": {"eq": "Wing"}}
    saved(store, "categories", groups=3)
    chunks = store._con.execute("SELECT * FROM chunks ORDER BY chunk_id").fetchall()
    saved(store, "revisions", wings, name="wings")
    latest, first = drafts.listing(store._con).drafts
    assert (latest.name, latest.kind) == ("wings", "revisions")
    assert (first.name, first.kind) == ("categories", "categories")
    assert latest.created_at >= first.created_at
    assert latest.state == first.state == "current"
    requests = store._con.execute(
        "SELECT request FROM cluster_drafts ORDER BY name"
    ).fetchall()
    assert [json.loads(request) for (request,) in requests] == [
        {"filters": None, "groups": 3},
        {"filters": wings, "groups": None},
    ]
    assert chunks == (
        store._con.execute("SELECT * FROM chunks ORDER BY chunk_id").fetchall()
    )


@pytest.mark.requirement("170-knowledge-loop", "FR-001")
def test_a_facet_selects_the_pages_of_a_pdf(store):
    rows = [
        {
            "chunk_id": f"report-{number}.pdf:{page_number}",
            "text": f"{words} item{number}",
            "metadata": {
                "locator": f"file://report-{number}.pdf",
                "page": page_number,
            },
        }
        for number in range(5)
        for page_number, words in enumerate(FAMILIES.values(), start=1)
    ]
    write(store, rows)
    draft = saved(store, "facets", {"locator": {"prefix": "file://report"}}, 3)
    assert [len(group.members) for group in draft.grouping.groups] == [5, 5, 5]
    chunks = catalog.list_chunks(
        store._con, {"cluster_group": {"eq": "facets/1"}}, attributes=["page"]
    )["chunks"]
    assert len({chunk["attributes"]["page"] for chunk in chunks}) == 1


# The public functions (issue #181): the MCP tools, on a store.


def test_grouping_from_python_saves_a_draft(store):
    answer = cluster_documents(store, groups=3)
    assert (answer.saved, answer.replaced) == (True, False)
    assert (answer.name, answer.kind, answer.members) == (
        "categories",
        "categories",
        12,
    )
    assert [group.documents for group in answer.groups] == [5, 4, 3]
    assert cluster_documents(store, groups=2).replaced is True
    described = describe_clusters(store, "categories")
    assert described.state == "current"
    assert [group.id for group in described.groups] == ["categories/1", "categories/2"]
    assert [item.name for item in describe_clusters(store).drafts] == ["categories"]


def test_a_dry_run_from_python_saves_nothing(store):
    answer = cluster_documents(store, groups=3, dry_run=True)
    assert answer.saved is False
    assert answer.replaced is None
    assert len(answer.groups) == 3
    assert describe_clusters(store).drafts == []


def test_deleting_from_python_takes_a_name(store):
    cluster_documents(store, groups=3)
    with pytest.raises(CatalogError, match="give the name of the draft to delete"):
        cluster_documents(store, delete=True)
    kept = cluster_documents(store, name="categories", delete=True, dry_run=True)
    assert (kept.name, kept.deleted) == ("categories", False)
    assert len(describe_clusters(store).drafts) == 1
    assert cluster_documents(store, name="categories", delete=True).deleted is True
    assert describe_clusters(store).drafts == []
    for dry_run in (False, True):
        with pytest.raises(CatalogError, match="no draft yet"):
            cluster_documents(store, name="categories", delete=True, dry_run=dry_run)


def test_an_unknown_kind_is_named(store):
    with pytest.raises(CatalogError, match="unknown kind 'topics'.*categories, facets"):
        cluster_documents(store, kind="topics")


def test_an_empty_database_says_that_nothing_was_indexed(tmp_path):
    with VectorStore(db_path=str(tmp_path / "empty.duckdb"), backend="hashing") as held:
        for ask in (cluster_documents, describe_clusters):
            with pytest.raises(CatalogError, match="no document was indexed"):
                ask(held)


def test_a_read_only_database_can_be_grouped_but_not_changed(
    store, tmp_path, monkeypatch
):
    cluster_documents(store, groups=3)
    store.close()
    path = tmp_path / "kb.duckdb"
    path.chmod(0o444)
    with VectorStore(db_path=str(path), backend="hashing") as held:
        assert len(cluster_documents(held, groups=2, dry_run=True).groups) == 2
        assert describe_clusters(held, "categories").state == "current"
        with pytest.raises(ReadOnlyDatabaseError):
            cluster_documents(held, name="categories", delete=True)
        # The refusal comes before the work.
        monkeypatch.setattr(drafts, "make", None)
        with pytest.raises(ReadOnlyDatabaseError):
            cluster_documents(held)
    path.chmod(0o644)


def test_the_errors_are_public():
    assert PublicCatalogError is CatalogError


@pytest.fixture
def server(store, tmp_path):
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    return build_server(settings)


@pytest.mark.parametrize("function", [cluster_documents, describe_clusters])
def test_python_takes_the_arguments_of_the_mcp_tool(server, function):
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    schema = tools[function.__name__].input_schema
    expected = {
        name: item.get("default") for name, item in schema["properties"].items()
    }
    parameters = dict(inspect.signature(function).parameters)
    assert next(iter(parameters)) == "store"
    del parameters["store"]
    assert {name: item.default for name, item in parameters.items()} == expected


def _without_dates(answer: dict) -> dict:
    """``answer`` without the time when each draft was made."""
    answer.pop("created_at", None)
    for item in answer.get("drafts", []):
        del item["created_at"]
    return answer


def test_python_and_mcp_give_the_same_answers(store, server):
    """The same calls, in the same order, on a base left as it was."""
    wings = {"topics": {"eq": "Wing"}}
    calls = [
        (cluster_documents, {"groups": 3, "dry_run": True}),
        (cluster_documents, {"groups": 3}),
        (cluster_documents, {"groups": 3}),
        (cluster_documents, {"kind": "facets", "groups": 2, "name": "parts"}),
        (cluster_documents, {"kind": "revisions", "filters": wings}),
        (describe_clusters, {}),
        (describe_clusters, {"name": "categories"}),
        (describe_clusters, {"name": "categories", "groups": ["categories/2", 3]}),
        (describe_clusters, {"name": "parts"}),
        (describe_clusters, {"name": "none"}),
        (describe_clusters, {"name": "parts", "groups": [9]}),
        (cluster_documents, {"name": "Bad"}),
        (cluster_documents, {"filters": {"topik": {"eq": "x"}}}),
        (cluster_documents, {"kind": "revisions", "groups": 2}),
        (cluster_documents, {"delete": True}),
        (cluster_documents, {"delete": True, "name": "none"}),
        (cluster_documents, {"delete": True, "name": "parts", "dry_run": True}),
        (cluster_documents, {"delete": True, "name": "parts"}),
        (cluster_documents, {"delete": True, "name": "revisions"}),
        (cluster_documents, {"delete": True, "name": "categories"}),
    ]

    def from_python(function, arguments):
        try:
            return _without_dates(function(store, **arguments).model_dump())
        except ValueError as error:
            return str(error)

    def from_mcp(function, arguments):
        try:
            result = asyncio.run(server.call_tool(function.__name__, arguments))
            return _without_dates(json.loads(result.content[0].text))
        except ToolError as error:
            return str(error).removeprefix(
                f"Error executing tool {function.__name__}: "
            )

    ours = [from_python(*call) for call in calls]
    store.close()
    theirs = [from_mcp(*call) for call in calls]
    for call, mine, other in zip(calls, ours, theirs, strict=True):
        assert mine == other, call


@pytest.mark.parametrize(
    ("model", "optional"),
    [
        (ClusterDraft, {"replaced"}),
        (ClusterDeletion, set()),
        (ClusterDescription, set()),
        (ClusterDrafts, set()),
    ],
)
def test_the_schema_of_an_answer_has_its_fields(model, optional):
    """An application that returns an answer can document it."""
    schema = model.model_json_schema(mode="serialization")
    assert set(schema["properties"]) == set(model.model_fields)
    assert set(schema["required"]) == set(model.model_fields) - optional


def test_delete_can_be_a_variable():
    """A type checker accepts ``delete=flag``, and gives both answers."""
    accepted = {
        item.__annotations__["delete"]: item.__annotations__["return"]
        for item in get_overloads(cluster_documents)
    }
    assert accepted == {
        Literal[False]: ClusterDraft,
        Literal[True]: ClusterDeletion,
        bool: ClusterDraft | ClusterDeletion,
    }
