"""Steps of the knowledge loop scenarios in ``features/`` (issue #170).

The server is built in-process over a folder indexed with the ``hashing``
embedder, and tools are called through its own ``call_tool`` API.
"""

import asyncio
import json
import shutil
from pathlib import Path

import pytest
import yaml
from mcp.server.mcpserver.exceptions import ToolError
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors import drafts
from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
FIXTURES = FEATURES.parent / "fixtures"
FAMILIES = {
    "engine": "turbine thrust compressor nozzle blade rotor shaft",
    "wing": "airfoil lift flap spar slat aileron rib",
    "cabin": "seat galley window aisle luggage carpet curtain",
}
SIZES = {"engine": 6, "wing": 5, "cabin": 4}

scenarios(
    str(FEATURES / "the-agent-groups-the-knowledge-base.feature"),
    str(FEATURES / "the-agent-describes-the-groups.feature"),
    str(FEATURES / "the-agent-assigns-approved-labels.feature"),
    str(FEATURES / "the-owner-controls-what-agents-write.feature"),
    str(FEATURES / "the-agent-extends-the-vocabulary.feature"),
    str(FEATURES / "the-agent-follows-the-recipe.feature"),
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


def snapshot(context) -> dict[str, bytes]:
    """The files of the owner: everything but the database."""
    return {
        str(path.relative_to(context["pages"])): path.read_bytes()
        for path in sorted(context["pages"].rglob("*"))
        if path.is_file() and "vectors.duckdb" not in path.name
    }


def refresh(context) -> None:
    """Index the pages, as the tool ``index`` does in the background."""
    settings = context["settings"].with_vocabulary()
    with VectorStore(settings=settings) as store:
        index_folder(store, str(context["pages"]))


def serve(context) -> None:
    path = context["pages"] / ".duckdb-vectors.yaml"
    path.write_text(yaml.safe_dump({"embeddings": "hashing", **context["manifest"]}))
    context["settings"] = Settings(manifest=path)
    refresh(context)
    context["files"] = snapshot(context)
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


# Stories 3 and 5: approved labels, with the permission of the owner.

WRITERS = {"assign_labels", "update_vocabulary"}
TOPICS = """\
# Agreed in March.
version: 1
topics:
  - id: wing
    label: Wing
  - id: flight      # what flies
    label: Flight
    aliases: [flying]
"""


def write_vocabulary(context) -> None:
    pytest.importorskip("rdflib")
    (context["pages"] / ".topics.yaml").write_bytes(TOPICS.encode())
    for name in (".skos.ttl", ".skos.yaml"):
        shutil.copyfile(FIXTURES / "skos" / name, context["pages"] / name)


def topics_of(context, name: str) -> list[str]:
    answer = ask(
        context,
        "list_documents",
        filters={"locator": {"eq": f"file://{name}"}},
        attributes=["topics"],
    )
    return answer["documents"][0]["attributes"].get("topics", [])


def sections_about(context, concept: str) -> set[tuple[str, str]]:
    answer = ask(
        context, "list_chunks", filters={"skos.subject": {"contains": concept}}
    )
    return {
        (chunk["locator"].removeprefix("file://"), chunk["title"])
        for chunk in answer["chunks"]
    }


@given("a writable knowledge base with a vocabulary")
def writable(context):
    write_families(context)
    (context["pages"] / "two.md").write_text(
        "---\ntopics: [Engine]\n---\n# Two\n\nturbine thrust compressor.\n\n"
        "## Fuel\n\nnozzle blade rotor.\n"
    )
    write_vocabulary(context)
    context["manifest"] = {"mcp": {"write": True}}
    serve(context)


@given("a topic assigned to a group")
def topic_assigned(context):
    ask(context, "assign_labels", label="flight", group="categories/1")
    refresh(context)
    context["files"] = snapshot(context)
    assert "Flight" in topics_of(context, "engine-0.md")


@given("a manifest that does not mention the permission")
def no_permission(context):
    write_families(context)
    write_vocabulary(context)
    serve(context)


@given("a manifest with the permission")
def permission(context):
    context["manifest"] = {"mcp": {"write": True}}
    no_permission(context)


@given("a document whose sidematter cannot be read")
def unreadable(context):
    (context["pages"] / "wing-0.md.sidematter.yaml").write_text("topics: [\n")


@given("a preview of an assignment")
def assignment_preview(context):
    ask(context, "assign_labels", label="Flight", targets=["wing-0.md"], dry_run=True)


@when("the agent assigns an approved topic to a group")
@when("the agent assigns the same topic again")
def assigns_topic(context):
    ask(context, "assign_labels", label="Flight", group="categories/1")


@when("the agent assigns an approved concept to one section")
def assigns_concept(context):
    ask(context, "assign_labels", label="kb:parquet", targets=["two.md#two/fuel"])


@when("the agent assigns an approved topic to a group without one member")
def assigns_without_one(context):
    ask(
        context,
        "assign_labels",
        label="Flight",
        group="categories/1",
        exclude=["engine-0.md"],
    )


@when("the index is refreshed")
def index_refreshed(context):
    refresh(context)


@when("the automatic annotation runs")
def annotates(context, monkeypatch):
    monkeypatch.chdir(context["pages"])
    base = ["annotate", "--no-context"]
    for _ in range(3):
        context["annotated"] = CliRunner().invoke(app, base)
    context["checked"] = CliRunner().invoke(app, [*base, "--check"])


@when("the agent previews the assignment of a topic")
def previews_assignment(context):
    ask(context, "assign_labels", label="Flight", group="categories/1", dry_run=True)


@when("the agent assigns a label that is not in the vocabulary")
def assigns_unknown(context):
    call(context, "assign_labels", label="Fligth", group="categories/1")


@when("the agent removes the topic from the same group")
def removes_topic(context):
    ask(context, "assign_labels", label="Flight", group="categories/1", remove=True)


@when("an agent connects")
def connects(context):
    tools = asyncio.run(context["server"].list_tools())
    context["tools"] = {tool.name: tool.annotations for tool in tools}


@when(parsers.parse("the agent assigns a label to {target}"))
def assigns_out_of_reach(context, target):
    if target.startswith("this document"):
        targets = ["wing-0.md", "wing-1.md"]
    elif target == "a path outside the folder":
        targets = ["../outside.md", "/etc/hosts"]
    else:
        with VectorStore(settings=context["settings"]) as store:
            store.add_texts(["note#1"], ["A note."], locator="memory://note")
        targets = ["memory://note"]
    context["targets"] = targets
    ask(context, "assign_labels", label="Flight", targets=targets)


@when("a person edits a sidematter file")
def person_edits(context):
    side = context["pages"] / "wing-0.md.sidematter.yaml"
    side.write_text("# Checked by Ada.\nowner: Ada\n")


@when("the agent assigns the label")
def assigns_the_label(context):
    ask(context, "assign_labels", label="Flight", targets=["wing-0.md"])


@then("a filter on this topic returns the members")
def topic_filter(context):
    answer = ask(
        context, "list_documents", filters={"topics": {"in": ["Flight"]}}, limit=200
    )
    found = {item["locator"].removeprefix("file://") for item in answer["documents"]}
    assert found == set(members(context, "categories/1"))


@then("only this section carries the concept")
def only_this_section(context):
    assert sections_about(context, "kb:parquet") == {("two.md", "Fuel")}


@then("it keeps the labels that it had")
def section_keeps_labels(context):
    assert topics_of(context, "two.md") == ["Engine"]


@then("the excluded member does not have the topic")
def excluded_member(context):
    assert topics_of(context, "engine-0.md") == ["Engine"]
    assert topics_of(context, "engine-1.md") == ["Engine", "Flight"]


@then("the assigned labels are unchanged")
def assigned_unchanged(context):
    assert context["annotated"].exit_code == 0, context["annotated"].output
    for name in members(context, "categories/1"):
        side = context["pages"] / f"{name}.sidematter.yaml"
        held = yaml.safe_load(side.read_text())
        assert held["assigned"] == {"topics": ["Flight"]}


@then("the check of the annotation reports nothing")
def check_is_clean(context):
    assert context["checked"].exit_code == 0, context["checked"].output


@then("it gets the documents that would change")
def would_change(context):
    answer = context["answer"]
    assert answer["written"] is False
    assert answer["changed"] == len(answer["documents"]) > 1


@then("no file changes")
def nothing_changes(context):
    assert snapshot(context) == context["files"]


@then("the request is refused with the closest labels")
def refused_with_closest(context):
    assert "unknown label 'Fligth'" in context["error"]
    assert "Flight" in context["error"]


@then("the members lose the topic")
def members_lose_topic(context):
    for name in members(context, "categories/1"):
        assert "Flight" not in topics_of(context, name)


@then("they keep the labels written by people")
def written_labels_kept(context):
    for name in members(context, "categories/1"):
        assert topics_of(context, name) == ["Engine"]


@then("the tools that write files are absent")
def writers_absent(context):
    assert not WRITERS & set(context["tools"])


@then("grouping still works")
def grouping_works(context):
    assert ask(context, "cluster_documents", groups=3)["saved"] is True


@then("the tools that write files are present")
def writers_present(context):
    assert set(context["tools"]) >= WRITERS


@then("they declare that they write")
def writers_declare(context):
    for name in WRITERS:
        assert context["tools"][name].read_only_hint is False
    assert context["tools"]["assign_labels"].destructive_hint is True


@then("the target is refused")
def target_refused(context):
    skipped = context["answer"]["skipped"]
    assert len(skipped) == len(context["targets"])
    assert all(item["reason"] for item in skipped)


@then("the answer says which one changed and which one did not")
def says_which(context):
    assert context["answer"]["documents"] == ["file://wing-1.md"]
    assert [item["target"] for item in context["answer"]["skipped"]] == [
        "file://wing-0.md"
    ]


@then("the file that cannot be read is unchanged")
def unreadable_unchanged(context):
    side = context["pages"] / "wing-0.md.sidematter.yaml"
    assert side.read_text() == "topics: [\n"


@then("the edit is kept")
def edit_is_kept(context):
    text = (context["pages"] / "wing-0.md.sidematter.yaml").read_text()
    assert text.startswith("# Checked by Ada.\nowner: Ada\n")
    assert yaml.safe_load(text)["assigned"] == {"topics": ["Flight"]}


# Story 4: the agent extends the vocabulary.

NEW_TOPIC = {"add": "topic", "label": "Landing gear"}
NEW_CONCEPT = {"add": "concept", "label": "Vector store", "broader": "kb:database"}


@given("a vocabulary with comments and an order of its own")
def commented(context):
    assert context["files"][".topics.yaml"].decode() == TOPICS


@given("a writable knowledge base without a vocabulary")
def without_vocabulary(context):
    for name in (".topics.yaml", ".skos.ttl", ".skos.yaml"):
        (context["pages"] / name).unlink(missing_ok=True)
    serve(context)


@when("the agent adds a concept with a parent")
def adds_concept(context):
    ask(context, "update_vocabulary", changes=[NEW_CONCEPT])


@when("the agent adds a topic and a concept")
def adds_both(context):
    ask(context, "update_vocabulary", changes=[NEW_TOPIC, NEW_CONCEPT])


@when(parsers.parse("the agent submits {change} with a valid one"))
def submits_wrong(context, change):
    wrong, context["reason"] = {
        "a name already used": ([{"add": "topic", "label": "Wing"}], "duplicate"),
        "an unknown parent": (
            [{"add": "concept", "label": "New", "broader": "kb:none"}],
            "unknown parent",
        ),
        "too many topics": (
            [{"add": "topic", "label": f"Subject {n}"} for n in range(49)],
            "between 1 and 50",
        ),
    }[change]
    call(context, "update_vocabulary", changes=[NEW_TOPIC, *wrong])


@when(parsers.parse("the agent adds a first {entry}"))
def adds_first(context, entry):
    ask(context, "update_vocabulary", changes=[{"add": entry, "label": "Wing"}])
    context["label"] = {"topic": "Wing", "concept": "kb:wing"}[entry]


@when("the agent previews the addition of a topic")
def previews_topic(context):
    ask(context, "update_vocabulary", changes=[NEW_TOPIC], dry_run=True)


@then("list_concepts shows it under its parent")
def under_its_parent(context):
    ask(context, "assign_labels", label="kb:vector-store", targets=["wing-0.md"])
    refresh(context)
    answer = ask(context, "list_concepts", root="kb:database")
    assert "kb:vector-store" in json.dumps(answer)


@then("every line that existed is unchanged")
def lines_unchanged(context):
    for name in (".topics.yaml", ".skos.ttl"):
        lines = iter((context["pages"] / name).read_text().splitlines())
        before = context["files"][name].decode().splitlines()
        assert all(line in lines for line in before), name
        assert next(lines, None) is not None


@then("the whole request is refused with the reason")
def refused_with_reason(context):
    assert context["reason"] in context["error"]


@then("the vocabulary exists with this entry")
def vocabulary_exists(context):
    answer = ask(
        context, "assign_labels", label=context["label"], targets=["wing-0.md"]
    )
    assert answer["changed"] == 1
    refresh(context)
    if answer["kind"] == "concept":
        assert context["label"] in json.dumps(ask(context, "list_concepts"))


@then("it gets the text to be added")
def text_to_add(context):
    assert context["answer"]["written"] is False
    assert "label: Landing gear" in context["answer"]["text"][".topics.yaml"]


# Story 6: the agent follows a guided recipe.


@when("the client lists the prompts")
def lists_prompts(context):
    context["prompts"] = asyncio.run(context["server"].list_prompts())


@when("the client gets the recipe")
def gets_recipe(context):
    result = asyncio.run(
        context["server"].get_prompt("organise_knowledge_base", {"subject": "wings"})
    )
    context["recipe"] = result.messages[0].content.text


@then("the recipe is there with an optional subject")
def recipe_listed(context):
    [prompt] = context["prompts"]
    assert prompt.name == "organise_knowledge_base"
    assert [(item.name, item.required) for item in prompt.arguments] == [
        ("subject", False)
    ]


@then("the approval of the person comes before the tools that write files")
def approval_first(context):
    recipe = context["recipe"]
    assert "'wings'" in recipe
    approval = recipe.index("Ask the person to approve")
    assert all(recipe.index(name) > approval for name in WRITERS)


@then("it ends with the proposals")
def ends_with_proposals(context):
    assert "Stop at these proposals" in context["recipe"]
    assert not any(name in context["recipe"] for name in WRITERS)


@then("it says how the owner can allow the next steps")
def says_how(context):
    assert "write: true" in context["recipe"]
