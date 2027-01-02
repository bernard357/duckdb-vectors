"""Labelling from Python (issue #182): the MCP tools, on a store."""

import asyncio
import inspect
import json
import shutil
import threading
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

import duckdb_vectors
from duckdb_vectors import (
    CatalogError,
    LabelError,
    Settings,
    VectorStore,
    assign_labels,
    build_server,
    cluster_chunks,
    index_folder,
    labelling,
    update_vocabulary,
)
from duckdb_vectors.locks import file_lock
from duckdb_vectors.vocabulary import Change

SAFETY = {"add": "topic", "label": "Safety", "description": "seat belts and exits"}


def make_base(folder: Path, manifest: str = "") -> Path:
    """An indexed folder of six documents with two subjects each."""
    folder.mkdir(exist_ok=True)
    for number in range(6):
        (folder / f"p{number}.md").write_text(
            f"# P{number}\n\n## Fuel\n\nfuel tank pump kerosene {number}\n\n"
            f"## Seats\n\nseat row cabin aisle {number}\n"
        )
    path = folder / ".duckdb-vectors.yaml"
    path.write_text(
        "embeddings: hashing\ntitle: Plane\ndatabase: kb.duckdb\n" + manifest
    )
    with VectorStore(manifest=path) as held:
        index_folder(held, folder)
    return path


@pytest.fixture
def manifest(tmp_path):
    return make_base(tmp_path / "pages")


@pytest.fixture
def folder(manifest):
    return manifest.parent


@pytest.fixture
def store(manifest):
    with VectorStore(manifest=manifest) as held:
        yield held


@pytest.fixture
def labelled(store):
    """The store, whose vocabulary has the topic Safety."""
    update_vocabulary(store, [SAFETY])
    return store


def files(folder: Path) -> dict[str, bytes]:
    """Every file, except the databases: DuckDB gives each one its own header."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and ".duckdb" not in path.suffixes
    }


def marks(folder: Path, label: str = "Safety") -> int:
    return sum(
        side.read_text().count(label) for side in folder.glob("*.sidematter.yaml")
    )


def test_a_topic_is_added_without_the_permission_of_agents(store, folder):
    answer = update_vocabulary(store, [Change(**SAFETY)])
    assert (answer.written, answer.files) == (True, [".topics.yaml"])
    assert answer.entries == ["safety"]
    assert answer.text is None
    assert "label: Safety" in (folder / ".topics.yaml").read_text()


def test_a_preview_or_a_refusal_writes_no_file(labelled, folder):
    before = files(folder)
    answer = update_vocabulary(labelled, [{"add": "topic", "label": "Fuel"}], True)
    assert answer.written is False
    assert "label: Fuel" in answer.text[".topics.yaml"]
    dry = assign_labels(labelled, "Safety", targets=["p0.md"], dry_run=True)
    assert (dry.changed, dry.written, dry.next) == (1, False, None)
    with pytest.raises(LabelError, match="unknown label 'Safty'.*Safety"):
        assign_labels(labelled, "Safty", targets=["p0.md"])
    with pytest.raises(LabelError, match="needs a label"):
        update_vocabulary(labelled, [{"add": "topic"}])
    with pytest.raises(LabelError, match="colour"):
        update_vocabulary(labelled, [{**SAFETY, "colour": "red"}])
    assert files(folder) == before


def test_documents_and_sections_are_labelled_then_found(labelled, folder):
    documents = {
        name: text for name, text in files(folder).items() if "yaml" not in name
    }
    answer = assign_labels(labelled, "Safety", targets=["p0.md", "p1.md#p1/seats"])
    assert (answer.label, answer.kind, answer.written) == ("Safety", "topic", True)
    assert answer.documents == ["file://p0.md", "file://p1.md"]
    assert "call index" in answer.next
    assert {name: files(folder)[name] for name in documents} == documents
    index_folder(labelled, folder)
    hits = labelled.query("cabin", top_k=20, filter={"topics": {"eq": "Safety"}})
    assert {hit.chunk.locator for hit in hits} == {"file://p0.md", "file://p1.md"}
    assert {hit.chunk.title for hit in hits if hit.chunk.locator == "file://p1.md"} == {
        "Seats"
    }


def test_a_group_is_labelled_without_the_excluded_then_cleared(labelled, folder):
    cluster_chunks(labelled, groups=2, name="pages")
    with pytest.raises(CatalogError):
        cluster_chunks(labelled, name="none", delete=True)
    group = {"cluster_group": {"eq": "pages/1"}}
    members = {
        hit.chunk.locator for hit in labelled.query("fuel", top_k=50, filter=group)
    }
    out = min(members)
    answer = assign_labels(labelled, "Safety", group="pages/1", exclude=[out], share=1)
    assert set(answer.documents) == members - {out}
    assert answer.left_out == 0
    answer = assign_labels(labelled, "Safety", group="pages/1", remove=True)
    assert answer.changed == len(members) - 1
    assert marks(folder) == 0


def test_a_group_of_sections_is_labelled_in_part(labelled, folder):
    draft = cluster_chunks(labelled, groups=2, name="parts")
    size = draft.groups[0].chunks
    dry = assign_labels(labelled, "Safety", group="parts/1", dry_run=True)
    assert dry.examples[0].target.startswith("file://p")
    answer = assign_labels(labelled, "Safety", group="parts/1")
    assert answer.left_out == size + size // -4
    assert marks(folder) == size - answer.left_out
    assert answer.examples is None
    whole = assign_labels(labelled, "Safety", group="parts/1", share=1)
    assert whole.left_out == 0
    assert marks(folder) == size


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        ({}, "either `group` or `targets`"),
        ({"group": "a/1", "targets": ["p0.md"]}, "either `group` or `targets`"),
        ({"targets": []}, "from 1 to 200 `targets`"),
        ({"targets": ["p0.md"] * 201}, "from 1 to 200 `targets`"),
        ({"targets": "p0.md"}, "`targets` is a list"),
        ({"targets": ["p0.md"], "exclude": "p0.md"}, "`exclude` is a list"),
        ({"targets": ["p0.md"], "exclude": ["p0.md"] * 201}, "at most 200 `exclude`"),
        ({"group": "a/1"}, "no draft yet"),
        ({"targets": ["p0.md"], "share": 0.5}, "`share` is for giving a label"),
        ({"group": "a/1", "share": 0}, "above 0"),
    ],
)
def test_a_wrong_request_is_refused(labelled, arguments, reason):
    with pytest.raises(LabelError, match=reason):
        assign_labels(labelled, "Safety", **arguments)


@pytest.mark.parametrize("changes", [[], [SAFETY] * 51])
def test_the_number_of_changes_is_limited(store, changes):
    with pytest.raises(LabelError, match="from 1 to 50 `changes`"):
        update_vocabulary(store, changes)


def test_a_store_without_a_manifest_does_not_know_its_folder(tmp_path):
    with VectorStore(db_path=str(tmp_path / "kb.duckdb"), backend="hashing") as held:
        with pytest.raises(LabelError, match="no manifest"):
            update_vocabulary(held, [SAFETY])
        with pytest.raises(LabelError, match="no manifest"):
            assign_labels(held, "Safety", targets=["a.md"])


def test_an_empty_database_says_that_nothing_was_indexed(tmp_path):
    path = tmp_path / ".duckdb-vectors.yaml"
    path.write_text("embeddings: hashing\n")
    with VectorStore(manifest=path) as held:
        update_vocabulary(held, [SAFETY])
        with pytest.raises(CatalogError, match="no document was indexed"):
            assign_labels(held, "Safety", targets=["a.md"])


def test_a_folder_that_cannot_be_written(labelled, folder, monkeypatch):
    def refuse(path, text):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("duckdb_vectors.labels.replace_file", refuse)
    monkeypatch.setattr("duckdb_vectors.vocabulary.replace_file", refuse)
    answer = assign_labels(labelled, "Safety", targets=["p0.md"])
    assert (answer.changed, answer.written, answer.skipped_total) == (0, False, 1)
    assert "Permission denied" in answer.skipped[0].reason
    with pytest.raises(LabelError, match="cannot write the vocabulary"):
        update_vocabulary(labelled, [{"add": "topic", "label": "Fuel"}])


def test_a_work_folder_that_cannot_be_written(store, monkeypatch):
    def refuse(path, timeout):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(labelling, "file_lock", refuse)
    with pytest.raises(LabelError, match="nothing is written: .*Permission denied"):
        update_vocabulary(store, [SAFETY])


# Two writers


def test_a_busy_lock_refuses_and_writes_nothing(labelled, folder):
    labelled.settings.lock_timeout = 0.05
    before = files(folder)
    with file_lock(labelled.settings.work / "memory.lock", 1):
        with pytest.raises(LabelError, match="another writer is at work"):
            assign_labels(labelled, "Safety", targets=["p0.md"])
        with pytest.raises(LabelError, match="another writer is at work"):
            update_vocabulary(labelled, [{"add": "topic", "label": "Fuel"}])
        # A preview writes nothing, so it does not wait.
        assert assign_labels(labelled, "Safety", targets=["p0.md"], dry_run=True)
    assert files(folder) == before


def test_two_writers_lose_no_label(manifest, folder, monkeypatch):
    """The MCP server labels a document while Python is changing its labels."""
    manifest.write_text(manifest.read_text() + "mcp:\n  write: true\n")
    server = build_server(Settings(manifest=manifest), pages=str(folder))
    with VectorStore(manifest=manifest) as held:
        update_vocabulary(held, [SAFETY, {"add": "topic", "label": "Fuel"}])

        replace = duckdb_vectors.labels.replace_file
        others = []

        def agent():
            request = {"label": "Fuel", "targets": ["p0.md"]}
            asyncio.run(server.call_tool("assign_labels", request))

        def interrupted(path, content):
            # Python has read the file, and has not written it yet.
            if not others:
                # Or the agent waits for the database, whatever the lock.
                held.release()
                others.append(threading.Thread(target=agent))
                others[0].start()
                # Without a lock, the agent has time to end.
                others[0].join(0.5)
            replace(path, content)

        monkeypatch.setattr("duckdb_vectors.labels.replace_file", interrupted)
        assign_labels(held, "Safety", targets=["p0.md"])
    others[0].join()
    assert marks(folder, "Safety") == marks(folder, "Fuel") == 1


# The same as MCP


@pytest.mark.parametrize("function", [update_vocabulary, assign_labels])
def test_python_takes_the_arguments_of_the_mcp_tool(tmp_path, function):
    path = make_base(tmp_path / "pages", "mcp:\n  write: true\n")
    server = build_server(Settings(manifest=path), pages=str(path.parent))
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    schema = tools[function.__name__].input_schema
    expected = {
        # The schema does not say that an optional argument is ``None`` by default.
        name: item.get("default")
        if name not in schema["required"]
        else inspect.Parameter.empty
        for name, item in schema["properties"].items()
    }
    parameters = dict(inspect.signature(function).parameters)
    assert next(iter(parameters)) == "store"
    del parameters["store"]
    assert {name: item.default for name, item in parameters.items()} == expected


def test_python_and_mcp_give_the_same_answers_and_files(tmp_path):
    """The same calls, in the same order, on two copies of a knowledge base."""
    path = make_base(tmp_path / "pages", "mcp:\n  write: true\n")
    with VectorStore(manifest=path) as held:
        cluster_chunks(held, groups=2, name="parts")
        cluster_chunks(held, groups=2, name="pages")
    other = tmp_path / "copy"
    shutil.copytree(path.parent, other)
    fuel = {"add": "concept", "label": "Fuel", "description": "tank and pump"}
    calls = [
        (update_vocabulary, {"changes": [SAFETY, fuel], "dry_run": True}),
        (update_vocabulary, {"changes": [SAFETY, fuel]}),
        (update_vocabulary, {"changes": [SAFETY]}),
        (update_vocabulary, {"changes": [{"add": "aliases", "aliases": ["x"]}]}),
        (assign_labels, {"label": "Safety", "targets": ["p0.md", "p1.md#p1/seats"]}),
        (assign_labels, {"label": "Safety", "targets": ["p0.md", "no.md", "p1.md#x"]}),
        (assign_labels, {"label": "kb:none", "targets": ["p0.md"]}),
        (assign_labels, {"label": "Safety", "group": "pages/1"}),
        (assign_labels, {"label": "Safety", "group": "pages/9"}),
        (assign_labels, {"label": "Safety", "group": "parts/1", "dry_run": True}),
        (assign_labels, {"label": "Safety", "group": "parts/1", "share": 0.5}),
        (assign_labels, {"label": "Safety", "group": "pages/1", "share": 0.5}),
        (assign_labels, {"label": "Safety"}),
        (assign_labels, {"label": "Safety", "targets": ["p0.md"], "exclude": ["z.md"]}),
        (assign_labels, {"label": "Safety", "group": "parts/1", "remove": True}),
    ]
    concept = {"label": "plane:fuel", "targets": ["p2.md"]}
    calls.append((assign_labels, concept))

    def from_python(function, arguments):
        with VectorStore(manifest=path) as held:
            try:
                return function(held, **arguments).model_dump()
            except ValueError as error:
                return str(error)

    settings = Settings(manifest=other / path.name)
    # The title of the manifest names the first scheme on both sides.
    server = build_server(settings, pages=str(other))

    def from_mcp(function, arguments):
        try:
            result = asyncio.run(server.call_tool(function.__name__, arguments))
            return json.loads(result.content[0].text)
        except ToolError as error:
            return str(error).removeprefix(
                f"Error executing tool {function.__name__}: "
            )

    for call in calls:
        assert from_python(*call) == from_mcp(*call), call
        assert files(path.parent) == files(other), call
