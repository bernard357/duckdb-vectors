"""Steps of the knowledge loop scenarios in ``features/`` (issue #170).

The server is built in-process over a folder indexed with the ``hashing``
embedder, and tools are called through its own ``call_tool`` API.
"""

import asyncio
import json
from pathlib import Path

import pytest
import yaml
from mcp.server.mcpserver.exceptions import ToolError
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors import drafts
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
FAMILIES = {
    "engine": "turbine thrust compressor nozzle blade rotor shaft",
    "wing": "airfoil lift flap spar slat aileron rib",
    "cabin": "seat galley window aisle luggage carpet curtain",
}
SIZES = {"engine": 6, "wing": 5, "cabin": 4}

scenarios(
    str(FEATURES / "the-agent-groups-the-knowledge-base.feature"),
    str(FEATURES / "the-agent-describes-the-groups.feature"),
)


@pytest.fixture
def context(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    return {"pages": pages, "manifest": {}}


def write_families(context) -> None:
    for family, size in SIZES.items():
        for number in range(size):
            (context["pages"] / f"{family}-{number}.md").write_text(
                f"---\ntopics: [{family.title()}]\n---\n# {family.title()} parts\n\n"
                f"{FAMILIES[family]} item{number}.\n"
            )


def refresh(context) -> None:
    """Index the pages, as the tool ``index`` does in the background."""
    with VectorStore(settings=context["settings"]) as store:
        index_folder(store, str(context["pages"]))


def serve(context) -> None:
    path = context["pages"] / ".duckdb-vectors.yaml"
    path.write_text(yaml.safe_dump({"embeddings": "hashing", **context["manifest"]}))
    context["settings"] = Settings(manifest=path)
    refresh(context)
    context["server"] = build_server(context["settings"], pages=str(context["pages"]))


def call(context, tool: str, **arguments) -> dict:
    """Call ``tool``; keep its answer, or its error, in the context."""
    context.pop("error", None)
    context["answer"] = {}
    try:
        result = asyncio.run(context["server"].call_tool(tool, arguments))
    except ToolError as error:
        context["error"] = str(error)
    else:
        context["answer"] = result.structured_content
    return context["answer"]


def ask(context, tool: str, **arguments) -> dict:
    """Call ``tool``, which must answer."""
    answer = call(context, tool, **arguments)
    assert "error" not in context, context["error"]
    return answer


def members(context, group: str) -> list[str]:
    """The names of the documents of ``group``, without their folder."""
    answer = ask(
        context, "list_documents", filters={"cluster_group": {"eq": group}}, limit=200
    )
    return [item["locator"].removeprefix("file://") for item in answer["documents"]]


def families(context, group: str) -> set[str]:
    return {name.split("-")[0] for name in members(context, group)}


# Story 1: the agent groups the knowledge base.


@given("documents of several known families")
def known_families(context):
    write_families(context)
    serve(context)


@given("a subject treated in one section of many documents")
def recurring_subject(context):
    for number in range(12):
        own = "\n\n".join(
            f"## Part {part}\n\n"
            + " ".join(f"own{number}x{part}x{n}" for n in range(8))
            for part in range(3)
        )
        (context["pages"] / f"project-{number}.md").write_text(
            f"# Project {number}\n\n{own}\n\n"
            "## Budget\n\ncost invoice price currency supplier payment.\n"
        )
    serve(context)


@given("several versions of the same document")
def several_versions(context):
    write_families(context)
    text = " ".join(f"clause{n}" for n in range(60))
    for version in ("a", "b", "c"):
        page = context["pages"] / f"contract-{version}.md"
        page.write_text(f"# Contract\n\n{text} version{version}.\n")
    serve(context)


@given("a draft saved under another name")
def another_draft(context):
    ask(context, "cluster_documents", groups=3, name="kept")
    context["kept"] = ask(context, "describe_clusters", name="kept")


@given("a limit below their number")
def low_limit(monkeypatch):
    monkeypatch.setattr(drafts, "MAX_CHUNKS", 10)


@when(parsers.parse('the agent groups by "{kind}"'))
def groups_by(context, kind):
    context["grouped"] = call(context, "cluster_documents", kind=kind)


@when("the agent groups with a filter")
def groups_with_filter(context):
    context["grouped"] = ask(
        context, "cluster_documents", filters={"topics": {"in": ["Engine", "Wing"]}}
    )


@when("the agent asks for 2 groups")
def two_groups(context):
    context["grouped"] = ask(context, "cluster_documents", groups=2)


@when("the agent previews a grouping")
def previews(context):
    context["preview"] = ask(context, "cluster_documents", groups=3, dry_run=True)


@when("the agent groups twice with the same request")
def groups_twice(context):
    for key in ("first", "second"):
        ask(context, "cluster_documents", groups=3)
        context[key] = ask(context, "describe_clusters", name="categories")


@when("the agent groups twice under one name")
def one_name_twice(context):
    ask(context, "cluster_documents", name="parts", groups=2)
    context["grouped"] = ask(context, "cluster_documents", name="parts", groups=3)


@when("the agent deletes this draft")
def deletes(context):
    ask(context, "cluster_documents", name="kept", delete=True)


@then("each document is in one group at most")
def one_group_at_most(context):
    names = [
        name for g in context["grouped"]["groups"] for name in members(context, g["id"])
    ]
    assert len(names) == len(set(names))


@then("the families are in distinct groups")
def distinct_groups(context):
    found = [families(context, group["id"]) for group in context["grouped"]["groups"]]
    assert all(len(names) == 1 for names in found), found
    assert set().union(*found) == set(FAMILIES)


@then("a group gathers these sections across the documents")
def sections_across(context):
    group = next(g for g in context["grouped"]["groups"] if "invoice" in g["terms"])
    assert group["documents"] == 12
    chunks = ask(
        context, "list_chunks", filters={"cluster_group": {"eq": group["id"]}}
    )["chunks"]
    assert {chunk["title"] for chunk in chunks} == {"Budget"}


@then("the versions are in one group")
def versions_together(context):
    context["versions"] = context["grouped"]["groups"][0]["id"]
    assert {"contract-a.md", "contract-b.md"} <= set(
        members(context, context["versions"])
    )


@then("documents that only share a theme are not in it")
def themes_apart(context):
    assert families(context, context["versions"]) == {"contract"}


@then("only the matching documents are grouped")
def matching_only(context):
    assert context["grouped"]["members"] == SIZES["engine"] + SIZES["wing"]


@then("the other draft is unchanged")
def other_draft_unchanged(context):
    assert ask(context, "describe_clusters", name="kept") == context["kept"]


@then("it gets at most 2 groups")
def at_most_two(context):
    assert 1 <= len(context["grouped"]["groups"]) <= 2


@then("the answer says how many members are in no group")
def says_ungrouped(context):
    grouped = context["grouped"]
    held = sum(group["documents"] for group in grouped["groups"])
    assert held + grouped["ungrouped"] == grouped["members"] == sum(SIZES.values())


@then("no draft is saved")
def no_draft(context):
    assert ask(context, "describe_clusters")["drafts"] == []


@then("it gets the groups of the same request")
def same_as_saved(context):
    assert context["preview"]["groups"]
    assert context["preview"]["saved"] is False
    assert ask(context, "describe_clusters")["drafts"] == []


@then("the groups and their identifiers are the same")
def same_groups(context):
    assert context["first"]["groups"] == context["second"]["groups"]


@then("the error gives the limit and the size found")
def limit_and_size(context):
    assert f"{sum(SIZES.values())} chunks" in context["error"]
    assert "limit of 10" in context["error"]


@then("one draft has this name")
def one_draft(context):
    drafts_ = ask(context, "describe_clusters")["drafts"]
    assert [draft["name"] for draft in drafts_] == ["parts"]


@then("the answer says that it replaced the previous one")
def says_replaced(context):
    assert context["grouped"]["replaced"] is True


@then("no draft has this name")
def name_is_free(context):
    assert ask(context, "describe_clusters")["drafts"] == []


# Story 2: the agent understands a group well enough to name it.


@given("a saved draft of known families")
def saved_draft(context):
    if "server" not in context:
        write_families(context)
        serve(context)
    context["grouped"] = ask(context, "cluster_documents", groups=3)


@given("a draft with more groups than a description holds")
def many_groups(context, monkeypatch):
    monkeypatch.setattr(drafts, "DEFAULT_SHOWN", 2)


@given("a second draft of another kind")
def second_draft(context):
    ask(context, "cluster_documents", kind="revisions")


@when("the agent describes the draft")
def describes(context):
    context["described"] = ask(context, "describe_clusters", name="categories")


@when(parsers.parse('the agent selects a group with "{tool}"'))
def selects(context, tool):
    context["tool"] = tool
    extra = {"query": "turbine", "top_k": 50} if tool == "search" else {}
    ask(context, tool, filters={"cluster_group": {"eq": "categories/1"}}, **extra)


@when("a document changes and the index is refreshed")
def document_changes(context):
    page = context["pages"] / "engine-1.md"
    page.write_text(page.read_text() + "\nOne more sentence.\n")
    refresh(context)


@when("the agent asks which drafts exist")
def lists_drafts(context):
    ask(context, "describe_clusters")


@then("each group has its size, headings, central passages and distinctive terms")
def evidence(context):
    for group in context["described"]["groups"]:
        family = families(context, group["id"]).pop()
        assert group["documents"] == SIZES[family]
        assert set(group["terms"]) & set(FAMILIES[family].split())
        assert group["headings"] == [f"{family.title()} parts"]
        assert all(
            FAMILIES[family][:20] in passage["text"] for passage in group["passages"]
        )


@then("each group has the existing labels with their share of the members")
def existing_labels(context):
    for group in context["described"]["groups"]:
        family = families(context, group["id"]).pop()
        assert group["topics"] == {family.title(): 1.0}


@then("the answer says how many groups it leaves out")
def left_out(context):
    assert len(context["described"]["groups"]) == 2
    assert context["described"]["more"] == 1


@then("the agent can ask for the groups left out")
def ask_the_rest(context):
    answer = ask(context, "describe_clusters", name="categories", groups=[3])
    assert [group["id"] for group in answer["groups"]] == ["categories/3"]


@then("it gets exactly the members of the group")
def exact_members(context):
    answer = context["answer"]
    size = context["grouped"]["groups"][0]["documents"]
    if context["tool"] == "count_documents":
        assert answer["documents"] == size
        return
    found = answer["documents" if context["tool"] == "list_documents" else "result"]
    names = {item["locator"].removeprefix("file://") for item in found}
    assert len(names) == size
    assert {name.split("-")[0] for name in names} == {"engine"}


@then("the draft is marked as outdated")
def outdated(context):
    assert context["described"]["state"] == "outdated"


@then("its groups can still be read")
def still_read(context):
    assert len(context["described"]["groups"]) == 3
    assert members(context, "categories/1")


@then("it gets their names, kinds, dates and states")
def names_and_states(context):
    listed = context["answer"]["drafts"]
    assert {(item["name"], item["kind"]) for item in listed} == {
        ("categories", "categories"),
        ("revisions", "revisions"),
    }
    assert all(item["created_at"] and item["state"] == "current" for item in listed)
    assert json.dumps(listed)
