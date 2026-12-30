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
    cluster_chunks,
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
    draft = saved(store, groups=3)
    groups = drafts.summary(draft, saved=True).groups
    assert [group.documents for group in groups] == [5, 4, 3]
    assert documents(store, "corpus/1") == {"engine"}
    assert documents(store, "corpus/2") == {"wing"}


@pytest.mark.requirement("170-knowledge-loop", "FR-005")
def test_a_draft_replaces_the_one_of_the_same_name_only(store):
    saved(store, groups=3)
    first = drafts.describe(store._con, "corpus")
    draft = drafts.make(store._con, groups=2, name="other")
    assert drafts.save(store._con, draft) is False
    assert drafts.save(store._con, draft) is True
    assert drafts.describe(store._con, "corpus") == first
    assert {item.name for item in drafts.listing(store._con).drafts} == {
        "corpus",
        "other",
    }


@pytest.mark.requirement("170-knowledge-loop", "FR-008")
def test_deleting_a_draft_leaves_the_others(store):
    saved(store, groups=3)
    saved(store, groups=3, name="other")
    drafts.delete_draft(store._con, "other")
    assert documents(store, "corpus/1") == {"engine"}
    with pytest.raises(FilterError, match="unknown group 'other/1'"):
        documents(store, "other/1")
    with pytest.raises(CatalogError, match="unknown draft 'other'"):
        drafts.delete_draft(store._con, "other")


@pytest.mark.parametrize("name", ["Bad", "a b", "a/b", "-a", "a" * 51, "é"])
def test_a_name_that_is_not_a_slug_is_refused(store, name):
    with pytest.raises(CatalogError, match="invalid name"):
        drafts.make(store._con, name=name)


@pytest.mark.requirement("170-knowledge-loop", "FR-007")
def test_the_limit_is_checked_before_the_work(store, monkeypatch):
    monkeypatch.setattr(drafts, "MAX_CHUNKS", 11)
    with pytest.raises(CatalogError, match="12 chunks to group, above the limit of 11"):
        drafts.make(store._con)


def test_a_filter_that_matches_nothing(store):
    with pytest.raises(CatalogError, match="no chunk matches"):
        drafts.make(store._con, {"locator": {"eq": "file://none.md"}})


def test_a_draft_cannot_replace_its_own_scope(store):
    saved(store, groups=3)
    own = {"cluster_group": {"in": ["corpus/1", "corpus/2"]}}
    with pytest.raises(CatalogError, match="give another name"):
        drafts.make(store._con, own)
    assert drafts.make(store._con, own, name="part").name == "part"


def state(store) -> str:
    return drafts.listing(store._con).drafts[0].state


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_changed_text_makes_the_draft_outdated(store):
    saved(store, groups=3)
    assert state(store) == "current"
    write(store, [page("engine", 1, "changed")])
    assert state(store) == "outdated"
    write(store, [page("engine", 1)])
    assert state(store) == "current"


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_document_that_leaves_the_scope_makes_the_draft_outdated(store):
    saved(store, groups=3)
    store.delete_vectors(["wing-1.md:0"])
    assert state(store) == "outdated"


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_label_alone_does_not_make_it_outdated(store):
    saved(store, groups=3)
    labelled = page("engine", 1)
    labelled["metadata"]["topics"] = ["New"]
    write(store, [labelled])
    assert state(store) == "current"


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_only_the_scope_counts(store):
    saved(store, {"topics": {"eq": "Engine"}}, 2)
    write(store, [page("wing", 1, "changed")])
    assert state(store) == "current"
    write(store, [page("engine", 9)])
    assert state(store) == "outdated"


def test_a_filter_that_no_longer_applies_is_outdated(store):
    saved(store, groups=3)
    saved(store, {"cluster_group": {"eq": "corpus/1"}}, name="part")
    drafts.delete_draft(store._con, "corpus")
    assert state(store) == "outdated"


@pytest.mark.requirement("170-knowledge-loop", "FR-009", "FR-010")
def test_the_description_has_the_evidence(store):
    saved(store, groups=3)
    answer = drafts.describe(store._con, "corpus", ["corpus/1", 3])
    assert [group.id for group in answer.groups] == [
        "corpus/1",
        "corpus/3",
    ]
    assert answer.more == 1
    group = answer.groups[0]
    assert set(group.terms) == set(FAMILIES["engine"].split())
    assert group.topics == {"Engine": 0.8}
    assert group.concepts == {}
    assert (group.chunks, group.documents) == (5, 5)
    assert group.main_documents == [f"file://engine-{n}.md" for n in range(3)]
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
    saved(store, held, 2)
    groups = drafts.describe(store._con, "corpus").groups
    wing = next(group for group in groups if "airfoil" in group.terms)
    assert wing.documents == 4
    assert wing.concepts == {"kb:lift": 0.75}
    assert wing.headings == ["Care of the wing"]


def test_an_unknown_group_is_named(store):
    saved(store, groups=3)
    for group in ("corpus/9", "other/1", 0, "x"):
        with pytest.raises(CatalogError, match="corpus/1 to corpus/3"):
            drafts.describe(store._con, "corpus", [group])


@pytest.mark.requirement("170-knowledge-loop", "FR-011")
@pytest.mark.requirement("189-explore-corpus", "FR-001", "FR-007")
def test_a_group_selects_chunks_and_not_their_documents(store):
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
    draft = saved(store, books, 3, "books")
    assert [len(group.members) for group in draft.grouping] == [6, 6, 6]
    answer = catalog.list_chunks(store._con, {"cluster_group": {"eq": "books/1"}})
    assert answer["total"] == 6
    assert len({item["text"].split()[0] for item in answer["chunks"]}) == 1
    rest = {"cluster_group": {"nin": ["books/1", "books/2"]}, **books}
    assert catalog.list_chunks(store._con, rest)["total"] == 6
    described = drafts.describe(store._con, "books", ["1"]).groups[0]
    assert (described.chunks, described.documents) == (6, 6)
    part = drafts.make(store._con, {"cluster_group": {"eq": "books/1"}}, name="part")
    assert sum(len(group.members) for group in part.grouping) == 6


def test_a_new_draft_makes_the_cursor_of_its_members_stale(store):
    saved(store, groups=3)
    selected = {"cluster_group": {"eq": "corpus/1"}}
    first = catalog.list_documents(store._con, selected, limit=2)
    everything = catalog.list_documents(store._con, limit=2)
    saved(store, groups=2)
    with pytest.raises(CatalogError, match="stale"):
        catalog.list_documents(
            store._con, selected, limit=2, cursor=first["next_cursor"]
        )
    assert catalog.list_documents(
        store._con, limit=2, cursor=everything["next_cursor"]
    )["documents"]


def test_a_store_without_draft(store):
    assert drafts.listing(store._con).drafts == []
    with pytest.raises(CatalogError, match="call cluster_chunks first"):
        drafts.describe(store._con, "corpus")
    with pytest.raises(FilterError, match="call cluster_chunks first"):
        documents(store, "corpus/1")


@pytest.mark.requirement("170-knowledge-loop", "FR-010")
def test_ten_groups_fit_in_a_short_answer(store):
    """SC-005 of the spec: at most 3,000 tokens for ten groups."""
    words = [[f"w{group}x{word}" for word in range(40)] for group in range(12)]
    rows = [
        {
            "chunk_id": f"g{group}-{number}.md:0",
            "text": " ".join(words[group]) + " long text" * 50,
            "metadata": {
                "locator": f"file://folder/of/documents/g{group}-{number}.md",
                "section_path": f"a-long-title-of-the-document/section-{group}/"
                "and-the-long-title-of-one-of-its-parts",
                "topics": [f"Topic {label} of the group" for label in range(6)],
            },
        }
        for group in range(12)
        for number in range(4)
    ]
    write(store, rows)
    saved(store, {"locator": {"prefix": "file://folder"}}, 12)
    answer = drafts.describe(store._con, "corpus")
    assert len(answer.groups) == 10
    assert len(json.dumps(answer.model_dump(), indent=2)) // 4 <= 3000


@pytest.mark.requirement("170-knowledge-loop", "FR-002")
def test_only_the_chunks_of_the_filter_are_grouped(store):
    engines = {"topics": {"in": ["Engine", "Wing"]}}
    draft = drafts.make(store._con, engines, groups=2)
    answer = drafts.summary(draft, saved=False)
    assert (
        answer.chunks == answer.documents == 7
    )  # the first page of each family has no topic
    assert sum(group.chunks for group in answer.groups) == answer.chunks


@pytest.mark.requirement("170-knowledge-loop", "FR-005", "FR-008")
def test_the_list_of_drafts_has_their_request_and_date(store):
    wings = {"topics": {"eq": "Wing"}}
    saved(store, groups=3)
    chunks = store._con.execute("SELECT * FROM chunks ORDER BY chunk_id").fetchall()
    saved(store, wings, name="wings")
    latest, first = drafts.listing(store._con).drafts
    assert latest.name == "wings"
    assert first.name == "corpus"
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
def test_a_group_selects_the_pages_of_a_pdf(store):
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
    draft = saved(store, {"locator": {"prefix": "file://report"}}, 3, "books")
    assert [len(group.members) for group in draft.grouping] == [5, 5, 5]
    chunks = catalog.list_chunks(
        store._con, {"cluster_group": {"eq": "books/1"}}, attributes=["page"]
    )["chunks"]
    assert len({chunk["attributes"]["page"] for chunk in chunks}) == 1


# The public functions (issue #181): the MCP tools, on a store.


def test_grouping_from_python_saves_a_draft(store):
    answer = cluster_chunks(store, groups=3)
    assert (answer.saved, answer.replaced) == (True, False)
    assert (answer.name, answer.chunks, answer.documents) == ("corpus", 12, 12)
    assert [group.documents for group in answer.groups] == [5, 4, 3]
    assert cluster_chunks(store, groups=2).replaced is True
    described = describe_clusters(store, "corpus")
    assert described.state == "current"
    assert [group.id for group in described.groups] == ["corpus/1", "corpus/2"]
    assert [item.name for item in describe_clusters(store).drafts] == ["corpus"]


def test_a_dry_run_from_python_saves_nothing(store):
    answer = cluster_chunks(store, groups=3, dry_run=True)
    assert answer.saved is False
    assert answer.replaced is None
    assert len(answer.groups) == 3
    assert describe_clusters(store).drafts == []


def test_deleting_from_python_takes_a_name(store):
    cluster_chunks(store, groups=3)
    with pytest.raises(CatalogError, match="give the name of the draft to delete"):
        cluster_chunks(store, delete=True)
    kept = cluster_chunks(store, name="corpus", delete=True, dry_run=True)
    assert (kept.name, kept.deleted) == ("corpus", False)
    assert len(describe_clusters(store).drafts) == 1
    assert cluster_chunks(store, name="corpus", delete=True).deleted is True
    assert describe_clusters(store).drafts == []
    for dry_run in (False, True):
        with pytest.raises(CatalogError, match="no draft yet"):
            cluster_chunks(store, name="corpus", delete=True, dry_run=dry_run)


OLD_TABLES = """
    CREATE TABLE cluster_drafts (
        name VARCHAR PRIMARY KEY, kind VARCHAR NOT NULL, created_at TIMESTAMP NOT NULL,
        request JSON NOT NULL, fingerprint VARCHAR NOT NULL, evidence JSON NOT NULL);
    CREATE TABLE cluster_members (
        draft VARCHAR NOT NULL, number INTEGER NOT NULL, locator VARCHAR NOT NULL,
        section VARCHAR, rank INTEGER NOT NULL);
    INSERT INTO cluster_drafts VALUES
        ('categories', 'categories', now()::TIMESTAMP, '{}', '', '[]');
    INSERT INTO cluster_members VALUES ('categories', 1, 'file://wing-1.md', NULL, 1);
"""


@pytest.mark.requirement("189-explore-corpus", "FR-011")
def test_the_drafts_of_an_earlier_release_are_ignored_then_deleted(store):
    store._con.execute(OLD_TABLES)
    assert describe_clusters(store).drafts == []
    assert catalog.overview(store._con)["cluster_drafts"] == []
    with pytest.raises(FilterError, match="there is no group yet"):
        documents(store, "categories/1")
    assert cluster_chunks(store, groups=3, dry_run=True).saved is False
    assert store._con.execute("SELECT count(*) FROM cluster_drafts").fetchone() == (1,)
    assert cluster_chunks(store, groups=3).replaced is False
    assert [item.name for item in describe_clusters(store).drafts] == ["corpus"]


@pytest.mark.requirement("189-explore-corpus", "FR-005")
def test_a_draft_writes_in_its_two_tables_only(store):
    def content():
        names = store._con.execute(
            "SELECT table_name FROM duckdb_tables() WHERE NOT internal"
        ).fetchall()
        return {
            name: store._con.execute(f'SELECT * FROM "{name}" ORDER BY ALL').fetchall()
            for (name,) in names
        }

    before = content()
    cluster_chunks(store, groups=3, dry_run=True)
    assert content() == before
    cluster_chunks(store, groups=3)
    after = content()
    assert set(after) - set(before) == {"cluster_drafts", "cluster_members"}
    assert {name: after[name] for name in before} == before


def test_an_empty_database_says_that_nothing_was_indexed(tmp_path):
    with VectorStore(db_path=str(tmp_path / "empty.duckdb"), backend="hashing") as held:
        for ask in (cluster_chunks, describe_clusters):
            with pytest.raises(CatalogError, match="no document was indexed"):
                ask(held)


def test_a_read_only_database_can_be_grouped_but_not_changed(
    store, tmp_path, monkeypatch
):
    cluster_chunks(store, groups=3)
    store.close()
    path = tmp_path / "kb.duckdb"
    path.chmod(0o444)
    with VectorStore(db_path=str(path), backend="hashing") as held:
        assert len(cluster_chunks(held, groups=2, dry_run=True).groups) == 2
        assert describe_clusters(held, "corpus").state == "current"
        with pytest.raises(ReadOnlyDatabaseError):
            cluster_chunks(held, name="corpus", delete=True)
        # The refusal comes before the work.
        monkeypatch.setattr(drafts, "make", None)
        with pytest.raises(ReadOnlyDatabaseError):
            cluster_chunks(held)
    path.chmod(0o644)


def test_the_errors_are_public():
    assert PublicCatalogError is CatalogError


@pytest.fixture
def server(store, tmp_path):
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    return build_server(settings)


@pytest.mark.parametrize("function", [cluster_chunks, describe_clusters])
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


@pytest.mark.requirement("189-explore-corpus", "FR-004", "FR-006")
def test_python_and_mcp_give_the_same_answers(store, server):
    """The same calls, in the same order, on a base left as it was."""
    wings = {"topics": {"eq": "Wing"}}
    calls = [
        (cluster_chunks, {"groups": 3, "dry_run": True}),
        (cluster_chunks, {"groups": 3}),
        (cluster_chunks, {"groups": 3}),
        (cluster_chunks, {"groups": 2, "name": "parts"}),
        (cluster_chunks, {"filters": wings, "name": "wings"}),
        (describe_clusters, {}),
        (describe_clusters, {"name": "corpus"}),
        (describe_clusters, {"name": "corpus", "groups": ["corpus/2", 3]}),
        (describe_clusters, {"name": "parts"}),
        (describe_clusters, {"name": "none"}),
        (describe_clusters, {"name": "parts", "groups": [9]}),
        (cluster_chunks, {"name": "Bad"}),
        (cluster_chunks, {"filters": {"topik": {"eq": "x"}}}),
        (cluster_chunks, {"delete": True}),
        (cluster_chunks, {"delete": True, "name": "none"}),
        (cluster_chunks, {"delete": True, "name": "parts", "dry_run": True}),
        (cluster_chunks, {"delete": True, "name": "parts"}),
        (cluster_chunks, {"delete": True, "name": "wings"}),
        (cluster_chunks, {"delete": True, "name": "corpus"}),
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
        for item in get_overloads(cluster_chunks)
    }
    assert accepted == {
        Literal[False]: ClusterDraft,
        Literal[True]: ClusterDeletion,
        bool: ClusterDraft | ClusterDeletion,
    }
