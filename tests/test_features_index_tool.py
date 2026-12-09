"""Steps of the ``index`` tool scenarios in ``features/`` (issue #113).

The server is built in-process with the ``hashing`` embedder, wrapped so that
indexing can wait after the first document. Tools are called through the
server's own ``call_tool`` / ``list_tools`` API, as in the unit tests.
"""

import asyncio
import json
import time
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.mcp_server import build_server
from tests.test_features_background_indexing import _HeldEmbedder

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "the-agent-refreshes-the-index.feature"))


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setattr("duckdb_vectors.indexer.BATCH_CHUNKS", 1)
    state: dict = {"tmp_path": tmp_path, "embedder": _HeldEmbedder("runs")}
    yield state
    state["embedder"].release.set()
    if "server" in state:
        # A job left running would print its report into the next test's output.
        _wait_for_end(state)


def _call(context, tool: str, arguments: dict | None = None):
    return asyncio.run(context["server"].call_tool(tool, arguments or {}))


def _report(context) -> dict:
    return json.loads(_call(context, "report").content[0].text)


def _wait_for_end(context) -> dict:
    deadline = time.monotonic() + 30
    while True:
        indexing = _report(context)["indexing"]
        if indexing["state"] != "running":
            return indexing
        assert time.monotonic() < deadline, indexing
        time.sleep(0.02)


def _tool_names(context) -> set[str]:
    return {tool.name for tool in asyncio.run(context["server"].list_tools())}


def _documents(context) -> None:
    docs = context["tmp_path"] / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
    context["docs"] = docs


def _settings(context) -> Settings:
    return Settings(db_path=str(context["tmp_path"] / "kb.duckdb"), backend="hashing")


@given("a folder of 2 documents")
def plain_folder(context):
    _documents(context)


@given("a folder of 2 documents whose indexing is held after the first")
def held_folder(context):
    _documents(context)
    context["embedder"] = _HeldEmbedder("is held")


@when("the server starts with --index")
def start_with_index(context):
    context["server"] = build_server(
        _settings(context),
        embedder=context["embedder"],
        index_folder=str(context["docs"]),
    )


@when("the server starts with no folder")
def start_without_folder(context):
    context["server"] = build_server(_settings(context), embedder=context["embedder"])


@when("the server starts with the folder as its pages")
def start_with_pages(context):
    context["server"] = build_server(
        _settings(context), embedder=context["embedder"], pages=str(context["docs"])
    )


@when("indexing has ended")
def indexing_ended(context):
    assert _wait_for_end(context)["state"] == "idle"


@when(parsers.parse('a document about "{topic}" is added to the folder as "{name}"'))
def document_added(context, topic, name):
    (context["docs"] / name).write_text(f"# {topic.title()}\n\nAll about {topic}.\n")


@when("the agent calls index")
def call_index(context):
    result = _call(context, "index")
    assert result.is_error is False
    context["index"] = json.loads(result.content[0].text)


@when("indexing is released")
def released(context):
    context["embedder"].release.set()


@then(parsers.parse('index returns the indexing job "{state}"'))
def index_returns(context, state):
    assert context["index"]["state"] == state
    assert context["index"]["folder"] == str(context["docs"])


@then("index returns the job that report shows")
def index_returns_running(context):
    indexing = _report(context)["indexing"]
    assert indexing["state"] == "running"
    assert context["index"]["state"] == "running"
    assert context["index"]["started_at"] == indexing["started_at"]


@then(parsers.parse('report shows the indexing job "{state}"'))
def job_state(context, state):
    assert _wait_for_end(context)["state"] == state


@then("report shows no indexing job")
def no_job(context):
    indexing = _report(context)["indexing"]
    assert (indexing["state"], indexing["folder"]) == ("idle", None)


@then(parsers.parse("report counts {done:d} files done out of {total:d}"))
def files_counted(context, done, total):
    indexing = _report(context)["indexing"]
    assert (indexing["files_done"], indexing["files_total"]) == (done, total)


@then(parsers.parse('a search for "{query}" finds "{source}"'))
def search_finds(context, query, source):
    result = _call(context, "search", {"query": query})
    assert result.is_error is False
    assert result.structured_content["result"][0]["source"] == source


@then("the folder was indexed once")
def indexed_once(context):
    assert context["embedder"].batches == 2


@then(parsers.parse('the client lists only the tools "{first}" and "{second}"'))
def lists_only(context, first, second):
    assert _tool_names(context) == {first, second}


@then(parsers.parse('the client lists the tools "{first}", "{second}" and "{third}"'))
def lists_three(context, first, second, third):
    assert _tool_names(context) == {first, second, third}


@then("the index tool accepts no argument")
def no_argument(context):
    tools = {tool.name: tool for tool in asyncio.run(context["server"].list_tools())}
    assert not tools["index"].input_schema.get("properties")
    result = _call(context, "index", {"folder": "/etc"})
    assert result.is_error is False
    assert json.loads(result.content[0].text)["folder"] == str(context["docs"])
