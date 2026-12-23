"""Steps of the ``index`` tool scenarios in ``features/`` (issues #113, #170).

The server is built in-process with the ``hashing`` embedder, wrapped so that
indexing can wait after the first document. Tools are called through the
server's own ``call_tool`` / ``list_tools`` API, as in the unit tests.
"""

import asyncio
import json
import re
import threading
import time
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.hashing import HashingEmbedder
from duckdb_vectors.locator import local_path
from duckdb_vectors.mcp_server import build_server

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "the-agent-refreshes-the-index.feature"))
scenarios(str(FEATURES / "the-agent-refreshes-and-sees-what-changed.feature"))


class _HeldEmbedder:
    """Hashing embedder whose passages wait, or fail, after the first batch."""

    def __init__(self, mode: str) -> None:
        self._inner = HashingEmbedder()
        self.mode = mode
        self.batches = 0
        self.release = threading.Event()

    @property
    def model_identifier(self) -> str:
        return self._inner.model_identifier

    @property
    def dimensions(self) -> int:
        return self._inner.dimensions

    def embed(self, texts):
        if texts != ["warm-up"]:
            self.batches += 1
            if self.batches > 1 and self.mode == "fails":
                raise RuntimeError("the model went away")
            if self.batches > 1 and self.mode == "is held":
                assert self.release.wait(30), "the scenario never released indexing"
        return self._inner.embed(texts)

    def embed_query(self, texts):
        return self._inner.embed(texts)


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


def _describe(context) -> dict:
    return json.loads(_call(context, "describe_database").content[0].text)


def _wait_for_end(context) -> dict:
    deadline = time.monotonic() + 30
    while True:
        indexing = _describe(context)["indexing"]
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


@then("index returns the job that describe_database shows")
def index_returns_running(context):
    indexing = _describe(context)["indexing"]
    assert indexing["state"] == "running"
    assert context["index"]["state"] == "running"
    assert context["index"]["started_at"] == indexing["started_at"]


@then(parsers.parse('describe_database shows the indexing job "{state}"'))
def job_state(context, state):
    assert _wait_for_end(context)["state"] == state


@then("describe_database shows no indexing job")
def no_job(context):
    indexing = _describe(context)["indexing"]
    assert (indexing["state"], indexing["folder"]) == ("idle", None)


@then(parsers.parse("describe_database counts {done:d} files done out of {total:d}"))
def files_counted(context, done, total):
    indexing = _describe(context)["indexing"]
    assert (indexing["files_done"], indexing["files_total"]) == (done, total)


@then(parsers.parse('a search for "{query}" finds "{source}"'))
def search_finds(context, query, source):
    result = _call(context, "search", {"query": query})
    assert result.is_error is False
    assert local_path(result.structured_content["result"][0]["locator"]) == source


@then("the folder was indexed once")
def indexed_once(context):
    assert context["embedder"].batches == 2


@then(parsers.re(r"the client lists only the tools (?P<names>.+)"))
def lists_only(context, names):
    assert _tool_names(context) == set(re.findall(r'"([^"]+)"', names))


@then("the index tool accepts no path argument")
def no_path_argument(context):
    tools = {tool.name: tool for tool in asyncio.run(context["server"].list_tools())}
    properties = tools["index"].input_schema.get("properties", {})
    assert "path" not in properties and "folder" not in properties
    result = _call(context, "index", {"folder": "/etc"})
    assert result.is_error is False
    assert json.loads(result.content[0].text)["folder"] == str(context["docs"])


def _answer(context, tool: str, **arguments) -> dict:
    result = _call(context, tool, arguments)
    assert result.is_error is False
    return result.structured_content


@then("describe_database shows the progress of the job")
def progress_described(context):
    indexing = _answer(context, "describe_database")["indexing"]
    assert indexing["folder"] == str(context["docs"])
    assert indexing["started_at"] == context["index"]["started_at"]
    assert {"files_done", "files_total"} <= set(indexing)


@then("describe_database shows the result of the job")
def result_described(context):
    answer = _answer(context, "describe_database")
    assert answer["documents"] == 2
    indexing = answer["indexing"]
    assert (indexing["state"], indexing["files_done"]) == ("idle", 2)
    assert indexing["last_job"]["status"] == "succeeded"


@given("a folder of 2 documents that is indexed")
def indexed_folder(context):
    _documents(context)
    start_with_pages(context)
    call_index(context)
    indexing_ended(context)


@when("one document is changed")
def one_changed(context):
    (context["docs"] / "b.md").write_text("# Beta\n\nParquet is a file format.\n")


@when("the agent lists the documents indexed since the start of the job")
def list_since(context):
    # The two times that an agent can read: from the job, and from its record.
    record = _answer(context, "describe_database")["indexing"]["last_job"]
    context["since"] = [
        _answer(context, "list_documents", filters={"indexed_at": {"gte": started_at}})[
            "documents"
        ]
        for started_at in (context["index"]["started_at"], record["started_at"])
    ]


@then("only the changed document is listed")
def only_changed(context):
    for documents in context["since"]:
        assert [local_path(item["locator"]) for item in documents] == ["b.md"]


@when("the first document is indexed")
def first_document(context):
    deadline = time.monotonic() + 30
    while _answer(context, "describe_database")["documents"] < 1:
        assert time.monotonic() < deadline
        time.sleep(0.02)


@when(parsers.re(r"the agent calls (?P<tool>(?!index$)\w+)"))
def call_during_the_job(context, tool):
    arguments = {
        "describe_documents": {"locators": ["file://a.md"]},
        "list_values": {"attribute": "document.path"},
        "search": {"query": "fox"},
        "read_document": {"reference": "a.md"},
    }
    context["answer"] = _answer(context, tool, **arguments.get(tool, {}))


@then("the answer says that it may be incomplete")
def may_be_incomplete(context):
    indexing = context["answer"]["indexing"]
    state = indexing["state"] if isinstance(indexing, dict) else indexing
    assert state == "running"
