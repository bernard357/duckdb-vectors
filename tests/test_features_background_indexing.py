"""Steps of the background indexing scenarios in ``features/`` (issue #112).

The server is built in-process with the ``hashing`` embedder, wrapped so that
indexing waits, or fails, after the first document. Tools are called through
the server's own ``call_tool`` / ``list_tools`` API, as in the unit tests.
"""

import asyncio
import json
import threading
import time
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.hashing import HashingEmbedder
from duckdb_vectors.mcp_server import build_server

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "the-server-answers-while-it-indexes.feature"))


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
    state: dict = {"tmp_path": tmp_path}
    yield state
    embedder = state.get("embedder")
    if embedder is not None:
        embedder.release.set()


def _describe(context) -> dict:
    result = asyncio.run(context["server"].call_tool("describe_database", {}))
    return json.loads(result.content[0].text)


def _wait_for(context, condition) -> dict:
    deadline = time.monotonic() + 30
    while True:
        indexing = _describe(context)["indexing"]
        if condition(indexing):
            return indexing
        assert time.monotonic() < deadline, indexing
        time.sleep(0.02)


def _documents(context) -> None:
    docs = context["tmp_path"] / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
    (docs / "c.md").write_text("# Gamma\n\nA lazy dog sleeps all day.\n")
    context["docs"] = docs


@given("a folder of 3 documents")
def plain_folder(context):
    _documents(context)
    context["embedder"] = _HeldEmbedder("runs")


@given(
    parsers.re(
        r"a folder of 3 documents whose indexing (?P<mode>is held|fails) "
        r"after the first"
    )
)
def held_folder(context, mode):
    _documents(context)
    context["embedder"] = _HeldEmbedder(mode)


@when(parsers.re(r"the server starts with --index(?P<flag> --foreground)?"))
def start(context, flag):
    settings = Settings(
        db_path=str(context["tmp_path"] / "kb.duckdb"), backend="hashing"
    )
    context["server"] = build_server(
        settings,
        embedder=context["embedder"],
        index_folder=str(context["docs"]),
        foreground=bool(flag),
    )


@when("the first document is indexed")
def first_document(context):
    _wait_for(context, lambda indexing: indexing["files_done"] >= 1)


@when("indexing is released")
def released(context):
    context["embedder"].release.set()


@then(parsers.parse('the client lists the tools "{first}" and "{second}"'))
def lists_tools(context, first, second):
    names = {tool.name for tool in asyncio.run(context["server"].list_tools())}
    assert {first, second} <= names


@then(
    parsers.parse('describe_database shows the indexing job "{state}" with "{error}"')
)
def job_failed(context, state, error):
    indexing = _wait_for(context, lambda item: item["state"] != "running")
    assert indexing["state"] == state
    assert error in indexing["error"]


@then(parsers.re(r'describe_database shows the indexing job "(?P<state>[a-z]+)"$'))
def job_state(context, state):
    if state == "running":
        assert _describe(context)["indexing"]["state"] == state
    else:
        indexing = _wait_for(context, lambda item: item["state"] != "running")
        assert indexing["state"] == state


@then(parsers.parse("describe_database counts {done:d} files done out of {total:d}"))
def files_counted(context, done, total):
    indexing = _describe(context)["indexing"]
    assert (indexing["files_done"], indexing["files_total"]) == (done, total)


@then(parsers.parse('a search for "{query}" finds "{source}"'))
def search_finds(context, query, source):
    result = asyncio.run(context["server"].call_tool("search", {"query": query}))
    assert result.is_error is False
    assert result.structured_content["result"][0]["locator"] == f"file://{source}"
    context["search"] = result


@then("the search says the index is being built")
def search_flagged(context):
    result = context["search"]
    assert result.meta == {"indexing": "running"}
    assert "being built" in result.content[-1].text
