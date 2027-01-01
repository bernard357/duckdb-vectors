"""In-process tests for the MCP stdio server and its tools.

Offline and deterministic: the ``hashing`` backend needs no model download and
no network. Tools are exercised through the server's own ``call_tool`` /
``list_tools`` API (no real subprocess, no stdio pipe).
"""

import asyncio
import json
import re
import shutil
import threading
import time
from pathlib import Path

import duckdb
import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from development.memory_testing import memory_base, new_note
from duckdb_vectors.attribute_stats import rebuild
from duckdb_vectors.catalog import CatalogError
from duckdb_vectors.config import Settings
from duckdb_vectors.filters import FilterError
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.mcp_server import (
    _BUILDING_NOTICE,
    READ_ONLY,
    _IndexingJob,
    build_server,
    flagged,
    open_catalog,
)
from duckdb_vectors.memory import Memory
from duckdb_vectors.models import Chunk
from duckdb_vectors.notes import NoteLinks, format_time
from duckdb_vectors.store import VectorStore


@pytest.fixture
def indexed_db(tmp_path):
    db = str(tmp_path / "mcp.duckdb")
    writer = VectorStore(db_path=db, backend="hashing")
    writer.add_texts(
        ids=["fox", "dog", "db"],
        texts=[
            "the quick brown fox jumps",
            "a lazy dog sleeps all day",
            "duckdb analytical database engine",
        ],
        metadatas=[{}, {}, {"kind": "reference", "topic": "database"}],
        titles=["Fox", "Dog", "DuckDB"],
        source="notes.md",
    )
    writer.close()
    return db


def _server(db):
    return build_server(Settings(db_path=db, backend="hashing"))


def test_tool_descriptions_are_non_trivial(indexed_db):
    server = _server(indexed_db)
    tools = {
        tool.name: tool.description or "" for tool in asyncio.run(server.list_tools())
    }
    assert "passages" in tools["search"].lower()
    assert "keyword" in tools["search"].lower()
    assert "knowledge base" in tools["describe_database"].lower()


def test_server_carries_description_and_instructions(indexed_db):
    """The server is self-describing at the MCP `initialize` handshake.

    Beyond the descriptions of the tools, the client sees what the server is and
    which tool answers which question, stated honestly: the documents never
    change, and the query goes to the configured model.
    """
    server = _server(indexed_db)
    assert "knowledge base" in (server.description or "").lower()
    instructions = server.instructions or ""
    assert "`describe_database` first" in instructions
    assert "never change your documents" in instructions
    assert "configured model" in instructions
    assert "sql" not in instructions.lower()
    assert "read-only" not in instructions


def test_server_version_resolution_is_graceful(monkeypatch):
    """`build_server` never raises when distribution metadata is absent."""
    from importlib.metadata import PackageNotFoundError

    import duckdb_vectors.mcp_server as mcp_server

    def _missing(_name):
        raise PackageNotFoundError

    monkeypatch.setattr(mcp_server, "_dist_version", _missing)
    assert mcp_server._resolve_version() == ""
    server = mcp_server.build_server(Settings(backend="hashing"))
    assert server.version == ""


@pytest.mark.requirement("170-mcp-data-surface", "FR-022")
def test_search_tool_returns_ranked_hits(indexed_db):
    server = _server(indexed_db)
    result = asyncio.run(
        server.call_tool("search", {"query": "analytical database", "top_k": 3})
    )
    assert result.is_error is False
    hits = result.structured_content["result"]
    assert hits[0]["chunk_id"] == "db"
    assert {
        "chunk_id",
        "fragment",
        "text",
        "locator",
        "title",
        "score",
    } == set(hits[0])
    assert hits[0]["fragment"] == "notes#1"
    # Internal scoring is not exposed.
    assert not {"vector_rank", "text_rank"} & set(hits[0])


@pytest.mark.requirement("170-mcp-data-surface", "FR-022")
def test_search_returns_the_attributes_that_are_asked(indexed_db):
    arguments = {"query": "analytical database", "attributes": ["topic", "kind"]}
    result = asyncio.run(_server(indexed_db).call_tool("search", arguments))
    first = result.structured_content["result"][0]
    assert first["attributes"] == {"topic": "database", "kind": "reference"}
    assert json.loads(result.content[0].text) == first
    with pytest.raises(ToolError, match="unknown attribute 'topik'.*topic"):
        asyncio.run(
            _server(indexed_db).call_tool(
                "search", {"query": "database", "attributes": ["topik"]}
            )
        )


def test_search_tool_respects_top_k(indexed_db):
    server = _server(indexed_db)
    result = asyncio.run(server.call_tool("search", {"query": "database", "top_k": 1}))
    assert len(result.structured_content["result"]) == 1


@pytest.mark.requirement("170-mcp-data-surface", "FR-022")
def test_search_tool_can_return_a_context_block(indexed_db):
    server = _server(indexed_db)
    result = asyncio.run(
        server.call_tool(
            "search",
            {"query": "analytical database", "top_k": 2, "format": "context"},
        )
    )
    assert result.is_error is False
    block = result.content[0].text
    assert block.startswith("# Context")
    assert "1. id: db" in block
    assert "title: DuckDB" in block
    assert "# Objective" in block
    assert result.structured_content == {"result": block}


def test_foreground_indexing_builds_the_database_before_serving(tmp_path, capsys):
    """`mcp --index <folder> --foreground` indexes the folder before serving.

    A fresh DB is built from a markdown folder before `build_server` returns,
    a reopened store sees the chunks, and the index report is written to
    stderr (stdout stays clean for MCP).
    """
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
    db = str(tmp_path / "served.duckdb")

    settings = Settings(db_path=db, backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)

    reopened = VectorStore(settings=Settings(db_path=db, backend="hashing"))
    try:
        assert reopened.count() >= 2
    finally:
        reopened.close()
    indexing = _describe(server)["indexing"]
    assert indexing["state"] == "idle"
    assert indexing["files_done"] == indexing["files_total"] == 2

    err = capsys.readouterr().err
    assert "Indexed" in err  # report went to stderr, not stdout
    assert capsys.readouterr().out == ""


def test_index_before_serving_is_incremental(tmp_path):
    """A second index of an unchanged folder re-embeds nothing (etag reuse)."""
    from duckdb_vectors.indexer import index_folder as run_index

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    db = str(tmp_path / "served.duckdb")

    store = VectorStore(db_path=db, backend="hashing")
    try:
        first = run_index(store, str(docs))
        second = run_index(store, str(docs))
    finally:
        store.close()
    assert first.embedded > 0
    assert second.embedded == 0
    assert second.reused >= first.chunks


class _CountingEmbedder:
    """Hashing embedder that counts constructions and slow first loads."""

    constructed = 0

    def __init__(self, load_seconds: float = 0.0) -> None:

        from duckdb_vectors.embedders.hashing import HashingEmbedder

        type(self).constructed += 1
        self._inner = HashingEmbedder()
        self._load_seconds = load_seconds
        self._loaded = False
        self._load_lock = threading.Lock()
        self.loads = 0

    @property
    def model_identifier(self) -> str:
        return self._inner.model_identifier

    @property
    def dimensions(self) -> int:
        return self._inner.dimensions

    def embed(self, texts):
        if not self._loaded:
            # Simulate a model load slow enough for concurrent calls to overlap.
            import time as _time

            with self._load_lock:
                self.loads += 1
            _time.sleep(self._load_seconds)
            self._loaded = True
        return self._inner.embed(texts)


def test_repeated_searches_reuse_one_embedder(indexed_db, monkeypatch):
    import duckdb_vectors.mcp_server as mcp_server

    _CountingEmbedder.constructed = 0
    monkeypatch.setattr(
        mcp_server, "resolve_embedder", lambda spec: _CountingEmbedder()
    )
    server = _server(indexed_db)
    for _ in range(3):
        asyncio.run(server.call_tool("search", {"query": "database", "top_k": 1}))
    asyncio.run(server.call_tool("describe_database", {}))
    assert _CountingEmbedder.constructed == 1


def test_concurrent_first_searches_load_the_model_once(indexed_db):
    embedder = _CountingEmbedder(load_seconds=0.3)
    server = build_server(
        Settings(db_path=indexed_db, backend="hashing"), embedder=embedder
    )

    async def two_searches():
        return await asyncio.gather(
            server.call_tool("search", {"query": "database", "top_k": 1}),
            server.call_tool("search", {"query": "lazy dog", "top_k": 1}),
        )

    results = asyncio.run(two_searches())
    assert all(result.is_error is False for result in results)
    assert embedder.loads == 1


def test_store_is_released_between_calls(indexed_db):
    import subprocess
    import sys

    server = _server(indexed_db)
    asyncio.run(server.call_tool("search", {"query": "database", "top_k": 1}))
    # Another process can open the file between calls: the server holds no lock.
    opened = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, duckdb; duckdb.connect(sys.argv[1]).close()",
            indexed_db,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert opened.returncode == 0, opened.stderr


def test_search_schema_advertises_the_top_k_default_of_20(indexed_db):
    server = _server(indexed_db)
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    schema = tools["search"].input_schema
    assert schema["properties"]["top_k"]["default"] == 20


def _describe(server) -> dict:
    return asyncio.run(server.call_tool("describe_database", {})).structured_content


def _paths(server) -> list[str]:
    result = asyncio.run(server.call_tool("list_documents", {}))
    documents = result.structured_content["documents"]
    return [local_path(item["locator"]) for item in documents]


def _three_docs(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
    (docs / "c.md").write_text("# Gamma\n\nA lazy dog sleeps all day.\n")
    return docs


class _GatedEmbedder:
    """Hashing embedder whose passage batches wait for ``release`` after ``free``.

    Queries go through ``embed_query`` and never wait, so a test searches while
    indexing is held. With ``fail``, the first held batch raises instead.
    """

    def __init__(self, free: int = 1, fail: bool = False) -> None:

        from duckdb_vectors.embedders.hashing import HashingEmbedder

        self._inner = HashingEmbedder()
        self.free = free
        self.fail = fail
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
            if self.batches > self.free:
                if self.fail:
                    raise RuntimeError("the model went away")
                assert self.release.wait(30), "the test never released indexing"
        return self._inner.embed(texts)

    def embed_query(self, texts):
        return self._inner.embed(texts)


def _background_server(tmp_path, monkeypatch, embedder):
    monkeypatch.setattr("duckdb_vectors.indexer.BATCH_CHUNKS", 1)
    settings = Settings(db_path=str(tmp_path / "bg.duckdb"), backend="hashing")
    return build_server(
        settings, embedder=embedder, index_folder=str(_three_docs(tmp_path))
    )


def _wait_for(server, condition, timeout: float = 30.0) -> dict:
    import time

    deadline = time.monotonic() + timeout
    while True:
        indexing = _describe(server)["indexing"]
        if condition(indexing):
            return indexing
        assert time.monotonic() < deadline, indexing
        time.sleep(0.02)


def test_the_server_answers_before_background_indexing_ends(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        names = {tool.name for tool in asyncio.run(server.list_tools())}
        assert {"search", "describe_database"} <= names
        indexing = _describe(server)["indexing"]
        assert indexing["state"] == "running"
        assert indexing["folder"].endswith("docs")
        assert indexing["ended_at"] is None
        running = _wait_for(server, lambda item: item["files_total"] == 3)
        assert running["state"] == "running"
    finally:
        embedder.release.set()
    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "idle"
    assert indexing["files_done"] == indexing["files_total"] == 3
    assert indexing["started_at"] <= indexing["ended_at"]
    assert indexing["error"] is None
    assert _describe(server)["chunks"] == indexing["chunks"] > 0


def test_a_search_during_indexing_says_the_index_is_being_built(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        _wait_for(server, lambda item: item["files_done"] >= 1)
        result = asyncio.run(server.call_tool("search", {"query": "quick brown fox"}))
        assert result.is_error is False
        hits = result.structured_content["result"]
        assert hits and hits[0]["locator"] == "file://a.md"
        assert result.meta == {"indexing": "running"}
        assert "being built" in result.content[-1].text
    finally:
        embedder.release.set()
    _wait_for(server, lambda item: item["state"] != "running")
    result = asyncio.run(server.call_tool("search", {"query": "quick brown fox"}))
    assert not result.meta
    assert all("being built" not in block.text for block in result.content)


def test_a_failed_indexing_job_is_reported_and_searches_go_on(tmp_path, monkeypatch):
    embedder = _GatedEmbedder(fail=True)
    server = _background_server(tmp_path, monkeypatch, embedder)
    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "failed"
    assert "the model went away" in indexing["error"]
    assert indexing["ended_at"] is not None
    result = asyncio.run(server.call_tool("search", {"query": "quick brown fox"}))
    assert result.is_error is False
    assert result.structured_content["result"][0]["locator"] == "file://a.md"
    assert not result.meta


def test_the_index_tool_keeps_the_index_when_the_folder_is_away(tmp_path):
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)
    before = _describe(server)["chunks"]
    docs.rename(tmp_path / "away")

    asyncio.run(server.call_tool("index", {}))

    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "failed"
    assert "does not exist" in indexing["error"]
    assert _describe(server)["chunks"] == before > 0


def test_the_index_tool_keeps_the_index_when_the_folder_is_empty(tmp_path):
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)
    before = _describe(server)["chunks"]
    for path in docs.iterdir():
        path.unlink()

    asyncio.run(server.call_tool("index", {}))

    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "failed"
    assert "holds 3 documents;" in indexing["error"]
    assert _describe(server)["chunks"] == before > 0


def test_a_server_without_index_reports_an_idle_job(indexed_db):
    indexing = _describe(_server(indexed_db))["indexing"]
    assert indexing["state"] == "idle"
    assert indexing["folder"] is None
    assert indexing["started_at"] is None


class _SpyChunker:
    """A chunker that records the folders it walks, and delegates the rest."""

    def __init__(self) -> None:
        from duckdb_vectors.chunkers.registry import resolve_chunker
        from duckdb_vectors.manifest import ChunkingConfig

        self._inner = resolve_chunker(ChunkingConfig().spec())
        self.walked: list[tuple[str, bool]] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def chunk_folder(self, folder, recursive=True):
        self.walked.append((str(folder), recursive))
        return self._inner.chunk_folder(folder, recursive=recursive)


def test_the_job_indexes_with_the_given_chunker_and_exclusions(tmp_path):
    docs = _three_docs(tmp_path)
    (docs / "work").mkdir()
    (docs / "work" / "questions.md").write_text("# Questions\n\nWhat is a fox?\n")
    chunker = _SpyChunker()
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(
        settings,
        index_folder=str(docs),
        recursive=True,
        foreground=True,
        chunker=chunker,
        exclude=[docs / "work"],
    )
    assert chunker.walked == [(str(docs), True)]
    assert _paths(server) == ["a.md", "b.md", "c.md"]
    (docs / "d.md").write_text("# Delta\n\nZebra crossing.\n")
    started = json.loads(asyncio.run(server.call_tool("index", {})).content[0].text)
    assert started["state"] == "running"
    _wait_for(server, lambda item: item["state"] != "running")
    assert chunker.walked[-1] == (str(docs), True)
    assert _paths(server) == ["a.md", "b.md", "c.md", "d.md"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-023")
def test_concurrent_index_calls_start_one_job(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr("duckdb_vectors.indexer.BATCH_CHUNKS", 1)
    embedder = _GatedEmbedder()
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, embedder=embedder, pages=str(_three_docs(tmp_path)))

    def call(_):
        result = asyncio.run(server.call_tool("index", {}))
        return json.loads(result.content[0].text)["started_at"]

    try:
        with ThreadPoolExecutor(8) as pool:
            started = set(pool.map(call, range(8)))
        assert len(started) == 1
    finally:
        embedder.release.set()
    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "idle"
    assert embedder.batches == 3


@pytest.mark.parametrize(
    ("key", "prefix"),
    [("document.path", "alpha"), ("document.locator", "file://alpha")],
)
def test_search_filters_on_document_path(tmp_path, key, prefix):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "alpha.md").write_text(
        "# Alpha\n\nThe quick brown fox.\n", encoding="utf-8"
    )
    (docs / "beta.md").write_text("# Beta\n\nThe quick brown fox.\n", encoding="utf-8")
    settings = Settings(db_path=str(tmp_path / "paths.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)
    result = asyncio.run(
        server.call_tool(
            "search",
            {
                "query": "quick brown fox",
                "filters": {key: {"prefix": prefix}},
            },
        )
    )
    hits = result.structured_content["result"]
    assert hits
    assert {hit["locator"] for hit in hits} == {"file://alpha.md"}


def test_the_index_tool_honors_the_manifest_recursive_default(tmp_path):
    from duckdb_vectors.manifest import Manifest

    docs = _three_docs(tmp_path)
    chunker = _SpyChunker()
    settings = Settings(
        db_path=str(tmp_path / "manifest.duckdb"),
        backend="hashing",
        manifest=Manifest(recursive=True),
    )
    server = build_server(settings, pages=str(docs), chunker=chunker)
    asyncio.run(server.call_tool("index", {}))
    _wait_for(server, lambda item: item["state"] != "running")
    assert chunker.walked[-1] == (str(docs), True)


def test_the_description_shows_the_persisted_job_after_a_restart(tmp_path):
    docs = _three_docs(tmp_path)
    db = str(tmp_path / "persisted.duckdb")
    first = build_server(
        Settings(db_path=db, backend="hashing"),
        index_folder=str(docs),
        foreground=True,
    )
    assert _describe(first)["indexing"]["last_job"]["status"] == "succeeded"

    second = build_server(Settings(db_path=db, backend="hashing"))
    indexing = _describe(second)["indexing"]
    assert indexing["state"] == "idle"
    assert indexing["last_job"]["status"] == "succeeded"
    assert indexing["last_job"]["files_done"] == 3


def test_the_description_settles_a_stale_running_job(tmp_path):
    from duckdb_vectors.indexer import IndexJob, write_index_job

    db = str(tmp_path / "stale.duckdb")
    store = VectorStore(db_path=db, backend="hashing")
    try:
        write_index_job(
            store,
            IndexJob(run_id="gone", folder="old", started_at="x", updated_at="x"),
        )
    finally:
        store.close()

    indexing = _describe(_server(db))["indexing"]
    assert indexing["last_job"]["status"] == "interrupted"
    assert "gone" in indexing["last_job"]["error"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-023")
def test_index_can_cancel_a_background_job(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        _wait_for(server, lambda item: item["files_done"] >= 1)
        result = asyncio.run(server.call_tool("index", {"cancel": True}))
        assert json.loads(result.content[0].text)["state"] == "running"
    finally:
        embedder.release.set()

    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "idle"
    assert indexing["last_job"]["status"] == "cancelled"


def test_the_description_during_a_run_keeps_the_job_running(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        _wait_for(server, lambda item: item["files_done"] >= 1)
        assert _describe(server)["indexing"]["last_job"]["status"] == "running"
    finally:
        embedder.release.set()

    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["last_job"]["status"] == "succeeded"


# The typed retrieval surface (issue #129), over fixtures/typed-metadata.

TYPED_PAGES = Path(__file__).parent.parent / "fixtures" / "typed-metadata" / "pages"
PAGED_PAGES = Path(__file__).parent.parent / "fixtures" / "paged-groups" / "pages"
CLUSTER_PAGES = Path(__file__).parent.parent / "fixtures" / "clusters" / "pages"


def _json(server, tool: str, arguments: dict | None = None):
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False
    return json.loads(result.content[0].text)


def _structured(server, tool: str, arguments: dict | None = None) -> dict:
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False
    return result.structured_content


@pytest.fixture
def typed_server(tmp_path):
    settings = Settings(db_path=str(tmp_path / "typed.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    try:
        index_folder(store, TYPED_PAGES)
    finally:
        store.close()
    return build_server(settings)


@pytest.fixture
def paged_server(tmp_path):
    settings = Settings(db_path=str(tmp_path / "paged.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    try:
        index_folder(store, PAGED_PAGES)
    finally:
        store.close()
    return build_server(settings)


@pytest.mark.requirement("170-mcp-data-surface", "FR-005")
def test_search_filters_by_attribute(typed_server):
    result = asyncio.run(
        typed_server.call_tool(
            "search",
            {
                "query": "install the package",
                "filters": {"audience": {"eq": "public"}},
                "attributes": ["audience"],
            },
        )
    )
    assert result.is_error is False
    answer = result.structured_content
    hits = answer["result"]
    assert hits
    assert all(hit["attributes"] == {"audience": "public"} for hit in hits)
    assert answer["returned"] == len(hits)


@pytest.mark.parametrize("path", ["topics", "topics[*]"])
def test_search_and_list_chunks_match_the_same_list_attribute(typed_server, path):
    filters = {path: {"in": ["sql"]}}
    result = asyncio.run(
        typed_server.call_tool("search", {"query": "incident", "filters": filters})
    )
    found = _json(typed_server, "list_chunks", {"filters": filters, "limit": 100})
    searched = {hit["chunk_id"] for hit in result.structured_content["result"]}
    assert searched
    assert searched == {chunk["chunk_id"] for chunk in found["chunks"]}


@pytest.mark.parametrize("tool", ["search", "list_chunks"])
def test_an_unknown_attribute_names_the_valid_ones(typed_server, tool):
    arguments: dict = {"filters": {"audiance": {"eq": "staff"}}}
    if tool == "search":
        arguments["query"] = "incident"
    with pytest.raises(ToolError, match="unknown attribute 'audiance'.*audience"):
        asyncio.run(typed_server.call_tool(tool, arguments))


def test_search_filters_an_index_without_statistics(indexed_db):
    arguments = {"query": "database", "filters": {"topic": {"eq": "database"}}}
    result = asyncio.run(_server(indexed_db).call_tool("search", arguments))
    hits = result.structured_content["result"]
    assert [hit["chunk_id"] for hit in hits] == ["db"]


@pytest.mark.parametrize("filters", [None, {"topic": {"eq": "database"}}])
def test_a_search_without_an_index_says_so(tmp_path, filters):
    path = tmp_path / "empty.duckdb"
    arguments = {"query": "database", **({"filters": filters} if filters else {})}
    with pytest.raises(ToolError, match="no index yet"):
        asyncio.run(_server(str(path)).call_tool("search", arguments))
    assert not path.exists(), "a search must not create the database"
    VectorStore(db_path=str(path), backend="hashing").close()
    with pytest.raises(ToolError, match="no index yet"):
        asyncio.run(_server(str(path)).call_tool("search", arguments))


@pytest.mark.requirement("170-mcp-data-surface", "FR-002")
def test_search_filters_on_the_built_in_fields(indexed_db):
    def search(filters):
        arguments = {"query": "database", "filters": filters}
        result = asyncio.run(_server(indexed_db).call_tool("search", arguments))
        return result.structured_content["result"]

    everything = asyncio.run(
        _server(indexed_db).call_tool("search", {"query": "database"})
    ).structured_content["result"]
    first = everything[0]
    found = search({"locator": {"eq": first["locator"]}})
    assert found and {hit["locator"] for hit in found} == {first["locator"]}
    assert search({"indexed_at": {"lt": "2020-01-01"}}) == []
    assert len(search({"indexed_at": {"gte": "2020-01-01"}})) == len(everything)


@pytest.mark.requirement("170-mcp-data-surface", "FR-006")
def test_search_filters_under_a_concept(tmp_path):
    pages = Path(__file__).resolve().parent.parent / "fixtures" / "skos"
    settings = Settings(
        manifest=pages / "skos-hierarchy.yaml",
        db_path=str(tmp_path / "skos.duckdb"),
        backend="hashing",
    )
    with VectorStore(settings=settings) as store:
        index_folder(store, str(pages))
    server = build_server(settings)
    arguments = {
        "query": "database",
        "filters": {"skos.subject": {"under": "kb:database"}},
        "attributes": ["skos.subject"],
    }
    hits = asyncio.run(server.call_tool("search", arguments)).structured_content[
        "result"
    ]
    filters = {"filters": arguments["filters"]}
    counted = asyncio.run(server.call_tool("list_chunks", filters))
    listed = counted.structured_content["chunks"]
    assert hits
    assert {hit["chunk_id"] for hit in hits} == {item["chunk_id"] for item in listed}


@pytest.mark.requirement("170-mcp-data-surface", "FR-005")
@pytest.mark.parametrize("order", ["reading", "indexed_at"])
def test_list_chunks_keeps_the_filter_on_every_page(tmp_path, order):
    # One stamp, one title and mixed kinds inside each document: the chunks
    # that tie with the last one of a page are the ones a filter must exclude.
    db = str(tmp_path / "ties.duckdb")
    settings = Settings(db_path=db, backend="hashing")
    with VectorStore(settings=settings) as store:
        store.put_vectors(
            [
                Chunk(
                    chunk_id=f"{name}:{position}",
                    text=f"passage {position} of {name}",
                    locator=f"file://{name}",
                    position=position,
                    title="Overview",
                    metadata={"kind": "keep" if position % 2 else "drop"},
                )
                for name in ("a.md", "b.md")
                for position in range(6)
            ]
        )
        rebuild(store)

    server = build_server(settings)
    arguments = {"filters": {"kind": {"eq": "keep"}}, "limit": 2, "order": order}
    chunks, cursor = [], None
    while not chunks or cursor:
        extra = {"cursor": cursor} if cursor else {}
        page = _json(server, "list_chunks", {**arguments, **extra})
        chunks.extend(page["chunks"])
        cursor = page["next_cursor"]

    expected = [f"{name}:{n}" for name in ("a.md", "b.md") for n in (1, 3, 5)]
    assert [chunk["chunk_id"] for chunk in chunks] == expected


@pytest.mark.requirement("170-knowledge-loop", "FR-011")
def test_the_cluster_tools_round_trip(tmp_path):
    settings = Settings(db_path=str(tmp_path / "clustered.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(CLUSTER_PAGES), foreground=True)
    saved = _json(server, "cluster_chunks", {"groups": 2})
    assert saved["saved"] is True
    assert saved["replaced"] is False
    group = saved["groups"][0]
    described = _json(server, "describe_clusters", {"name": "corpus"})
    assert described["state"] == "current"
    assert described["groups"][0]["terms"] == group["terms"]
    selected = {"cluster_group": {"eq": group["id"]}}
    counted = _json(server, "count_documents", {"filters": selected})
    assert counted["documents"] == group["documents"]


@pytest.mark.requirement("170-knowledge-loop", "FR-008")
def test_a_draft_is_deleted_only_by_name(tmp_path):
    settings = Settings(db_path=str(tmp_path / "deleted.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(CLUSTER_PAGES), foreground=True)
    with pytest.raises(ToolError, match="give the name"):
        _json(server, "cluster_chunks", {"delete": True})
    with pytest.raises(ToolError, match="no draft yet"):
        _json(server, "cluster_chunks", {"delete": True, "name": "corpus"})
    _json(server, "cluster_chunks")
    request = {"delete": True, "name": "corpus"}
    kept = _json(server, "cluster_chunks", {**request, "dry_run": True})
    assert kept == {"name": "corpus", "deleted": False}
    assert len(_json(server, "describe_clusters")["drafts"]) == 1
    assert _json(server, "cluster_chunks", request)["deleted"] is True
    assert _json(server, "describe_clusters")["drafts"] == []


@pytest.mark.requirement("170-mcp-data-surface", "FR-013")
@pytest.mark.parametrize("number", [0, 21])
def test_describe_documents_takes_1_to_20_documents(surface, number):
    locators = [f"file://{n}.md" for n in range(number)]
    with pytest.raises(ToolError, match="locators"):
        _structured(surface, "describe_documents", {"locators": locators})


@pytest.mark.requirement("170-mcp-data-surface", "FR-013")
def test_a_described_document_comes_without_its_text(surface):
    arguments = {"locators": ["file://storage.md"]}
    (item,) = _structured(surface, "describe_documents", arguments)["documents"]
    assert item["outline"] and item["attributes"] and item["characters"] > 0
    assert "text" not in item
    text = (SKOS_PAGES / "storage.md").read_text(encoding="utf-8")
    paragraph = max(text.split("\n\n"), key=len)
    assert paragraph not in json.dumps(item, ensure_ascii=False)


@pytest.mark.requirement("170-knowledge-loop", "FR-006")
def test_a_draft_survives_an_indexing(tmp_path):
    pages = tmp_path / "pages"
    shutil.copytree(CLUSTER_PAGES, pages)
    settings = Settings(db_path=str(tmp_path / "kept.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(pages), foreground=True)
    _json(server, "cluster_chunks", {"groups": 2})
    before = _json(server, "describe_clusters", {"name": "corpus"})

    def index():
        asyncio.run(server.call_tool("index", {}))
        assert _wait_for(server, lambda job: job["state"] != "running")
        return _json(server, "describe_clusters", {"name": "corpus"})

    assert index() == before
    assert before["state"] == "current"
    (pages / "orphan.md").unlink()
    after = index()
    assert after["state"] == "outdated"
    assert [g["id"] for g in after["groups"]] == [g["id"] for g in before["groups"]]


def test_no_grouping_while_the_index_is_built(tmp_path, monkeypatch):
    settings = Settings(db_path=str(tmp_path / "busy.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(CLUSTER_PAGES), foreground=True)
    monkeypatch.setattr(_IndexingJob, "running", True)
    with pytest.raises(ToolError, match="an index job is running"):
        _json(server, "cluster_chunks")


# The HTTP transport (issue #140): the same tools over Streamable HTTP.


def test_health_answers_over_http(indexed_db):
    from starlette.testclient import TestClient

    server = _server(indexed_db)
    with TestClient(
        server.streamable_http_app(), base_url="http://127.0.0.1:8000"
    ) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_http_rejects_a_foreign_origin_and_host(indexed_db):
    from starlette.testclient import TestClient

    server = _server(indexed_db)
    initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    with TestClient(
        server.streamable_http_app(), base_url="http://127.0.0.1:8000"
    ) as client:
        foreign_origin = client.post(
            "/mcp", headers={"Origin": "http://evil.example"}, json=initialize
        )
        foreign_host = client.post(
            "/mcp", headers={"Host": "evil.example"}, json=initialize
        )
    assert foreign_origin.status_code == 403
    assert foreign_host.status_code == 421


def test_http_allowlists_come_from_the_environment(monkeypatch):
    import duckdb_vectors.mcp_server as mcp_server

    monkeypatch.delenv("DUCKDB_VECTORS_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("DUCKDB_VECTORS_ALLOWED_ORIGINS", raising=False)
    default = mcp_server.transport_security()
    assert default.enable_dns_rebinding_protection is True
    assert "127.0.0.1:*" in default.allowed_hosts
    assert "http://127.0.0.1:*" in default.allowed_origins

    monkeypatch.setenv("DUCKDB_VECTORS_ALLOWED_HOSTS", "kb.internal:9000, other:9001")
    monkeypatch.setenv("DUCKDB_VECTORS_ALLOWED_ORIGINS", "http://kb.internal:9000")
    tuned = mcp_server.transport_security()
    assert tuned.allowed_hosts == ["kb.internal:9000", "other:9001"]
    assert tuned.allowed_origins == ["http://kb.internal:9000"]


def test_http_serves_the_transport_and_stdio_stays_default(monkeypatch):
    import duckdb_vectors.mcp_server as mcp_server

    calls = []
    monkeypatch.setattr(
        mcp_server.MCPServer,
        "run",
        lambda self, transport="stdio", **kwargs: calls.append((transport, kwargs)),
    )
    settings = Settings(backend="hashing")
    mcp_server.run_stdio(settings)
    mcp_server.run_http(settings, host="127.0.0.1", port=8765)
    assert calls[0] == ("stdio", {})
    transport, kwargs = calls[1]
    assert transport == "streamable-http"
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 8765
    assert kwargs["transport_security"].allowed_hosts


def test_two_searches_run_while_the_index_writes(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        _wait_for(server, lambda item: item["files_done"] >= 1)

        def search(query):
            return asyncio.run(server.call_tool("search", {"query": query}))

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(search, ["quick brown fox", "lazy dog"]))
    finally:
        embedder.release.set()
    assert all(result.is_error is False for result in results)
    _wait_for(server, lambda item: item["state"] != "running")


def test_the_index_tool_advertises_and_accepts_workers(tmp_path):
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), recursive=True)
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    assert "workers" in tools["index"].input_schema["properties"]
    started = json.loads(
        asyncio.run(server.call_tool("index", {"workers": 2})).content[0].text
    )
    assert started["state"] == "running"
    _wait_for(server, lambda item: item["state"] != "running")


READING_CALLS = {
    "count_documents": {},
    "list_documents": {},
    "list_chunks": {},
    "list_values": {"attribute": "topics"},
    "list_concepts": {},
    "describe_attributes": {},
    "describe_documents": {"locators": ["file://a.md"]},
    "read_document": {"reference": "file://a.md"},
}


def test_a_first_indexing_is_not_mistaken_for_an_empty_base(tmp_path, monkeypatch):
    embedder = _GatedEmbedder(free=0)
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        _wait_for(server, lambda item: item["files_total"] == 3)
        for name, arguments in READING_CALLS.items():
            with pytest.raises(ToolError, match="no index yet.*being indexed"):
                asyncio.run(server.call_tool(name, arguments))
    finally:
        embedder.release.set()
    _wait_for(server, lambda item: item["state"] != "running")


@pytest.mark.requirement("170-mcp-data-surface", "FR-025")
def test_an_answer_read_before_the_job_ended_is_flagged(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)

    def read_then_wait(con, *_arguments):
        con.close()  # the job needs the file to end
        embedder.release.set()
        _wait_for(server, lambda item: item["state"] != "running")
        return {"documents": []}

    monkeypatch.setattr(
        "duckdb_vectors.mcp_server.catalog.list_documents", read_then_wait
    )
    try:
        _wait_for(server, lambda item: item["files_done"] >= 1)
        assert _structured(server, "list_documents")["indexing"] == "running"
    finally:
        embedder.release.set()


def test_a_catalog_call_turns_errors_into_tool_errors(indexed_db, tmp_path):
    missing = Settings(db_path=str(tmp_path / "missing.duckdb"), backend="hashing")
    with pytest.raises(ToolError, match="no index yet"):
        with open_catalog(missing):
            pass
    assert not (tmp_path / "missing.duckdb").exists()

    settings = Settings(db_path=indexed_db, backend="hashing")
    for error in (CatalogError("stale"), FilterError("stale")):
        with pytest.raises(ToolError, match="stale"):
            with open_catalog(settings):
                raise error
    with open_catalog(settings) as con:
        with pytest.raises(duckdb.Error):
            con.execute("DELETE FROM chunks")
    # The file is free again: a writer can open it.
    VectorStore(settings=settings).close()


def test_the_data_surface_only_reads():
    assert READ_ONLY.read_only_hint is True
    assert READ_ONLY.open_world_hint is False
    assert flagged({"documents": 1}, False) == {"documents": 1}
    assert flagged({"documents": 1}, True) == {"documents": 1, "indexing": "running"}


@pytest.mark.requirement("170-mcp-data-surface", "FR-011")
@pytest.mark.parametrize("state", ["missing", "blank", "empty"])
def test_describe_database_answers_without_an_index(tmp_path, state):
    path = tmp_path / "handbook.duckdb"
    settings = Settings(db_path=str(path), backend="hashing")
    if state == "blank":
        duckdb.connect(str(path)).close()
    elif state == "empty":
        with VectorStore(settings=settings) as store:
            assert store.list_vectors() == []
    answer = _json(build_server(settings), "describe_database")
    assert (answer["documents"], answer["chunks"]) == (0, 0)
    assert answer["title"] == "handbook"
    assert answer["indexed_at"] is None
    assert answer["folders"] == answer["topics"] == answer["sample_titles"] == []
    assert path.exists() is (state != "missing")


def test_describe_database_declares_that_it_only_reads(indexed_db):
    server = _server(indexed_db)
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    assert tools["describe_database"].annotations.read_only_hint is True
    result = asyncio.run(server.call_tool("describe_database", {}))
    assert result.structured_content == json.loads(result.content[0].text)


@pytest.mark.requirement("170-mcp-data-surface", "FR-010")
def test_two_servers_introduce_themselves(tmp_path):
    seen = set()
    for name in ("engines", "wings"):
        (tmp_path / name).mkdir()
        manifest = tmp_path / name / ".duckdb-vectors.yaml"
        manifest.write_text(f"title: About {name}\nembeddings: hashing\n")
        server = build_server(Settings(manifest=manifest))
        assert server.title == f"About {name}"
        assert f"About {name}" in server.instructions.splitlines()[0]
        seen.add(server.instructions)
    assert len(seen) == 2


# The ranking of ``fixtures/skos`` before search was aligned with the data
# surface (issue #170, FR-022): the alignment must not move a hit.
REFERENCE_RANKING = {
    "relational database": [
        ("relational.md:0", 0.032787),
        ("skos-labels.yaml:0", 0.031054),
        ("skos-hierarchy.yaml:0", 0.031025),
        ("extensions.md:0", 0.016129),
        ("owned.md:0", 0.015873),
        ("servers.md:0", 0.015625),
        ("servers.md:1", 0.015385),
        ("storage.md:0", 0.014706),
    ],
    "storage of data": [
        ("skos-labels.yaml:0", 0.032787),
        ("skos-hierarchy.yaml:0", 0.032258),
        ("extensions.md:0", 0.015873),
        ("owned.md:0", 0.015625),
        ("relational.md:0", 0.015385),
        ("servers.md:0", 0.015152),
        ("servers.md:1", 0.014925),
        ("storage.md:0", 0.014706),
    ],
}


@pytest.fixture
def ranked_server(tmp_path):
    settings = Settings(db_path=str(tmp_path / "ranked.duckdb"), backend="hashing")
    with VectorStore(settings=settings) as store:
        index_folder(
            store, str(Path(__file__).resolve().parent.parent / "fixtures" / "skos")
        )
    return build_server(settings)


@pytest.mark.requirement("170-mcp-data-surface", "FR-022")
@pytest.mark.parametrize("query", REFERENCE_RANKING)
@pytest.mark.parametrize("extra", [{}, {"attributes": ["document.title"]}])
def test_search_ranks_as_before_the_data_surface(ranked_server, query, extra):
    result = asyncio.run(
        ranked_server.call_tool("search", {"query": query, "top_k": 8, **extra})
    )
    hits = result.structured_content["result"]
    ranking = [(hit["chunk_id"], round(hit["score"], 6)) for hit in hits]
    assert ranking == REFERENCE_RANKING[query]


def test_index_says_that_it_writes_without_destroying(tmp_path):
    server = build_server(
        Settings(db_path=str(tmp_path / "i.duckdb"), backend="hashing"),
        pages=str(tmp_path),
    )
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    hints = tools["index"].annotations
    assert hints.read_only_hint is False
    assert hints.destructive_hint is False
    assert hints.idempotent_hint is True
    assert hints.open_world_hint is False
    assert "describe_database" in tools["index"].description
    assert "indexed_at" in tools["index"].description


# The surface as a whole (issue #170): one tool per question, and answers that
# can be passed from one tool to the next.

DATA_TOOLS = {
    "describe_database",
    "describe_attributes",
    "list_values",
    "list_concepts",
    "count_documents",
    "list_documents",
    "describe_documents",
    "list_chunks",
    "search",
    "read_document",
    "index",
}
GROUP_TOOLS = {"cluster_chunks", "describe_clusters"}
SKOS_PAGES = Path(__file__).resolve().parent.parent / "fixtures" / "skos"


@pytest.fixture
def surface(tmp_path):
    settings = Settings(
        manifest=SKOS_PAGES / "skos-hierarchy.yaml",
        db_path=str(tmp_path / "surface.duckdb"),
        backend="hashing",
    )
    return build_server(settings, index_folder=str(SKOS_PAGES), foreground=True)


def _definitions(server) -> dict:
    return {tool.name: tool for tool in asyncio.run(server.list_tools())}


@pytest.mark.requirement("170-knowledge-loop", "FR-027")
@pytest.mark.requirement("170-mcp-data-surface", "FR-026", "FR-028")
def test_the_surface_has_thirteen_tools_and_no_sql(surface, indexed_db):
    assert set(_definitions(surface)) == DATA_TOOLS | GROUP_TOOLS
    without_folder = set(_definitions(_server(indexed_db)))
    assert without_folder == (DATA_TOOLS | GROUP_TOOLS) - {"index"}


@pytest.mark.requirement("170-mcp-data-surface", "FR-027")
def test_only_index_and_cluster_write(surface):
    for name, tool in _definitions(surface).items():
        assert tool.annotations is not None, name
        writes = name in {"index", "cluster_chunks"}
        assert tool.annotations.read_only_hint is not writes, name
        assert tool.annotations.open_world_hint is False, name
        assert tool.output_schema is not None, name


def test_the_definitions_stay_small(surface):
    """An agent pays for the definitions in every conversation (SC-007)."""
    sizes = {
        name: len(
            json.dumps(
                {
                    "name": name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                }
            )
        )
        // 4
        for name, tool in _definitions(surface).items()
        if name in DATA_TOOLS
    }
    assert sum(sizes.values()) <= 2200, sizes


def test_every_definition_stays_small_with_the_permission_to_write(tmp_path):
    definitions = _definitions(_writing_server(tmp_path))
    assert set(definitions) >= DATA_TOOLS | GROUP_TOOLS | WRITING_TOOLS
    size = sum(
        len(json.dumps([name, tool.description, tool.input_schema]))
        for name, tool in definitions.items()
    )
    assert size // 4 <= 3100


@pytest.fixture
def every_tool(tmp_path):
    """A server with all its tools: a folder, a memory, and may write."""
    return _writing_server(
        tmp_path, text="embeddings: hashing\nmemory:\n  write: true\n"
    )


def _schemas(value, place=""):
    """Each schema inside ``value``, with its place. Names of fields are no schema."""
    if isinstance(value, list):
        for number, item in enumerate(value):
            yield from _schemas(item, f"{place}/{number}")
    elif isinstance(value, dict):
        if not place.endswith(("/properties", "/$defs")):
            yield place, value
        for key, item in value.items():
            yield from _schemas(item, f"{place}/{key}")


def test_the_schemas_have_nothing_that_an_agent_does_not_need(every_tool):
    noise = [
        f"{name}{place}"
        for name, tool in _definitions(every_tool).items()
        for place, schema in _schemas(tool.input_schema)
        if "title" in schema
        or {"type": "null"} in schema.get("anyOf", [])
        or schema.get("default", "") is None
        or schema.get("additionalProperties") is True
    ]
    assert noise == []


def test_the_schemas_keep_what_guides_a_call(every_tool):
    schemas = {
        name: tool.input_schema for name, tool in _definitions(every_tool).items()
    }
    chunks = schemas["list_chunks"]["properties"]
    assert chunks["limit"] == {
        "default": 20,
        "maximum": 100,
        "minimum": 1,
        "type": "integer",
    }
    assert chunks["filters"] == {"type": "object"}
    assert chunks["cursor"] == {"type": "string"}
    assert chunks["excerpts"] == {"default": False, "type": "boolean"}
    assert schemas["search"]["properties"]["format"]["enum"] == ["json", "context"]
    assert schemas["search"]["required"] == ["query"]
    groups = schemas["describe_clusters"]["properties"]["groups"]
    assert groups["items"] == {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    assert groups["minItems"] == 1
    note = schemas["remember"]["$defs"]["NoteIn"]
    assert note["properties"]["title"] == {"type": "string"}
    assert "title" in note["required"]
    change = schemas["update_vocabulary"]["$defs"]["Change"]
    assert change["additionalProperties"] is False


def test_the_calls_are_checked_as_before(tmp_path, every_tool):
    """The models of the server check a call, not the schema that it publishes."""
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)

    async def refused(*calls: dict, tool="list_chunks", server=server) -> list[bool]:
        async with Client(server) as client:
            answers = [await client.call_tool(tool, call) for call in calls]
        return [bool(answer.is_error) for answer in answers]

    accepted = [{}, {"filters": None, "cursor": None, "attributes": None}]
    assert asyncio.run(refused(*accepted)) == [False, False]
    wrong = [{"limit": 500}, {"filters": "x"}, {"order": "bad"}]
    assert asyncio.run(refused(*wrong)) == [True, True, True]
    topic = {"add": "topic", "label": "Wing"}
    changes = [
        {"changes": [topic], "dry_run": True},
        {"changes": [topic | {"colour": "red"}], "dry_run": True},
    ]
    unknown_field = refused(*changes, tool="update_vocabulary", server=every_tool)
    assert asyncio.run(unknown_field) == [False, True]


WRITING_TOOLS = {"assign_labels", "update_vocabulary"}


def _writing_server(tmp_path, folder=True, text="embeddings: hashing\n"):
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text(text + "mcp:\n  write: true\n")
    pages = str(tmp_path) if folder else None
    return build_server(Settings(manifest=manifest), pages=pages)


@pytest.mark.requirement("170-knowledge-loop", "FR-020")
def test_a_server_without_a_folder_writes_no_file(tmp_path):
    server = _writing_server(tmp_path, folder=False)
    assert not WRITING_TOOLS & set(_definitions(server))
    assert "assign_labels" not in server.instructions
    assert "write: true" in server.instructions


@pytest.mark.requirement("170-knowledge-loop", "FR-020")
@pytest.mark.requirement("176-agentic-memory", "FR-008")
@pytest.mark.parametrize(
    "text", ["", "mcp:\n  write: false\n", "memory:\n  write: true\n"]
)
def test_the_tools_that_write_files_are_absent_by_default(tmp_path, text):
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text("embeddings: hashing\n" + text)
    server = build_server(Settings(manifest=manifest), pages=str(tmp_path))
    assert "index" in _definitions(server)
    assert not WRITING_TOOLS & set(_definitions(server))


@pytest.mark.requirement("170-knowledge-loop", "FR-024")
def test_every_tool_declares_whether_it_writes_and_destroys(tmp_path):
    hints = {
        name: tool.annotations
        for name, tool in _definitions(_writing_server(tmp_path)).items()
    }
    writers = {name for name, hint in hints.items() if not hint.read_only_hint}
    assert writers == WRITING_TOOLS | {"index", "cluster_chunks"}
    # A draft can be made again, so replacing one destroys nothing.
    destructive = {name: hints[name].destructive_hint for name in writers}
    assert destructive == {
        "assign_labels": True,
        "cluster_chunks": False,
        "index": False,
        "update_vocabulary": False,
    }


@pytest.mark.requirement("170-knowledge-loop", "FR-022", "FR-025")
def test_labels_write_no_document_and_start_no_indexing(tmp_path):
    (tmp_path / "a.md").write_text("# A\n\nOne.\n")
    (tmp_path / "b.md").write_text("# B\n\nTwo.\n")
    server = _writing_server(tmp_path)
    asyncio.run(server.call_tool("index", {}))
    _wait_for(server, lambda job: job["state"] == "idle")

    def files():
        return {
            path.name: path.read_bytes()
            for path in tmp_path.iterdir()
            # The work folder holds the lock of the writers.
            if path.is_file() and not path.name.startswith("vectors.duckdb")
        }

    before, job = files(), _describe(server)["indexing"]
    change = {"add": "topic", "label": "Safety", "description": "Safe use."}
    _json(server, "update_vocabulary", {"changes": [change]})
    answer = _json(server, "assign_labels", {"label": "Safety", "targets": ["a.md"]})
    assert "call index" in answer["next"]
    after = files()
    assert {name: after[name] for name in before} == before
    assert set(after) - set(before) == {".topics.yaml", "a.md.sidematter.yaml"}
    assert _describe(server)["indexing"] == job
    labelled = {"filters": {"topics": {"eq": "Safety"}}}
    try:
        assert _json(server, "count_documents", labelled)["documents"] == 0
    except ToolError as error:
        assert "topics" in str(error)


def test_the_instructions_name_the_writing_tools_when_allowed(tmp_path):
    instructions = _writing_server(tmp_path).instructions
    assert "write: true" not in instructions
    assert all(name in instructions for name in WRITING_TOOLS)
    assert "{keep}" not in instructions


@pytest.mark.parametrize("arguments", [{}, {"group": "a/1", "targets": ["a.md"]}])
def test_labels_need_a_group_or_targets(tmp_path, arguments):
    server = _writing_server(tmp_path)
    with pytest.raises(ToolError, match="either `group` or `targets`"):
        asyncio.run(server.call_tool("assign_labels", {"label": "x", **arguments}))


def test_labels_reach_the_filters_without_a_restart(tmp_path):
    """The server starts without any vocabulary, and its own job reads the new one."""
    (tmp_path / "a.md").write_text("# A\n\nOne.\n\n## B\n\nTwo.\n")
    (tmp_path / "plain.txt").write_text("Some text without a heading.\n")
    server = _writing_server(tmp_path)

    def call(tool, **arguments):
        return asyncio.run(server.call_tool(tool, arguments)).structured_content

    def index():
        call("index")
        for _ in range(200):
            state = call("describe_database")["indexing"]
            if state["state"] != "running":
                break
            time.sleep(0.05)
        assert state["state"] == "idle", state

    index()
    changes = [
        {"add": "concept", "label": "Parent"},
        {"add": "concept", "label": "Child", "broader": "parent"},
    ]
    call("update_vocabulary", changes=changes)
    answer = call("assign_labels", label="kb:child", targets=["a.md#a/b", "plain.txt"])
    assert (answer["changed"], answer["written"]) == (2, True)
    assert "index" in answer["next"]
    index()
    under = {"skos.subject": {"under": "kb:parent"}}
    assert call("count_documents", filters=under)["documents"] == 2
    call("cluster_chunks", groups=2, name="parts")
    with pytest.raises(ToolError, match="unknown group 'parts/99'"):
        call("assign_labels", label="kb:child", group="parts/99")
    call("assign_labels", label="kb:child", group="parts/1", dry_run=True)


@pytest.mark.requirement("170-mcp-data-surface", "FR-026")
def test_no_text_for_agents_names_a_removed_tool(surface):
    # ``documents`` is also a field of the answers.
    removed = "report|schema|stat|find|get|count|vocabulary|cluster|clusters"
    texts = {name: tool.description for name, tool in _definitions(surface).items()}
    texts["instructions"] = surface.instructions
    texts["notice"] = _BUILDING_NOTICE
    for name, text in texts.items():
        assert not re.search(rf"`({removed})`|\b({removed})\(", text), name
    for name in DATA_TOOLS | GROUP_TOOLS:
        assert f"`{name}`" in surface.instructions, name


def _surface_calls(filters: dict | None = None) -> dict[str, dict]:
    extra = {"filters": filters} if filters else {}
    return {
        "describe_attributes": extra,
        "list_values": {"attribute": "document.path", **extra},
        "count_documents": extra,
        "list_documents": extra,
        "list_chunks": extra,
        "search": {"query": "database", **extra},
    }


@pytest.mark.requirement("170-mcp-data-surface", "FR-027")
def test_every_tool_returns_structured_content(surface):
    calls = {
        **_surface_calls(),
        "describe_database": {},
        "list_concepts": {},
        "describe_documents": {"locators": ["file://storage.md"]},
        "read_document": {"reference": "file://storage.md"},
        "cluster_chunks": {"dry_run": True},
        "describe_clusters": {},
        "index": {"cancel": True},
    }
    assert set(calls) == DATA_TOOLS | GROUP_TOOLS
    for tool, arguments in calls.items():
        result = asyncio.run(surface.call_tool(tool, arguments))
        assert isinstance(result.structured_content, dict), tool
        assert result.structured_content, tool


@pytest.mark.requirement("170-mcp-data-surface", "FR-001")
@pytest.mark.parametrize(
    "filters",
    [
        {"skos.subject": {"under": "kb:database"}},
        {"locator": {"in": ["file://relational.md", "file://servers.md"]}},
        {"indexed_at": {"gte": "2020-01-01"}, "position": {"gte": 0}},
        {"document.path": {"prefix": "s", "ne": "storage.md"}},
    ],
)
def test_the_same_filter_works_in_the_six_tools(surface, filters):
    answers = {
        tool: _structured(surface, tool, arguments)
        for tool, arguments in _surface_calls(filters).items()
    }
    documents = {item["locator"] for item in answers["list_documents"]["documents"]}
    assert documents
    assert answers["count_documents"]["documents"] == len(documents)
    assert answers["list_values"]["total"] == len(documents)
    assert answers["describe_attributes"]["attributes"]
    # Documents match as a whole, passages one by one.
    for tool, key in (("list_chunks", "chunks"), ("search", "result")):
        found = {item["locator"] for item in answers[tool][key]}
        assert found and found <= documents


@pytest.mark.requirement("170-mcp-data-surface", "FR-008")
def test_an_invalid_filter_is_refused_by_the_six_tools(surface):
    for tool, arguments in _surface_calls({"skos.subjet": {"eq": "x"}}).items():
        with pytest.raises(ToolError, match=r"skos\.subjet.*skos\.subject"):
            asyncio.run(surface.call_tool(tool, arguments))


@pytest.mark.requirement("170-mcp-data-surface", "FR-007")
def test_an_identifier_goes_from_one_tool_to_the_next(surface):
    def ask(tool, **arguments):
        return _structured(surface, tool, arguments)

    def total(attribute, operator, value):
        return ask("count_documents", filters={attribute: {operator: value}})[
            "documents"
        ]

    for name in [item["name"] for item in ask("describe_attributes")["attributes"]]:
        detail = ask("describe_attributes", names=[name])["attributes"][0]
        assert ask("count_documents", filters=detail["example"])["documents"], name
        for item in ask("list_values", attribute=name)["values"]:
            if not item.get("truncated"):
                assert total(name, "eq", item["value"]) == item["documents"], name
    for concept in ask("list_concepts", depth=20)["concepts"]:
        found = total("skos.subject", "under", concept["id"])
        assert found == concept["documents_under"]
    for item in ask("list_documents")["documents"]:
        locator = item["locator"]
        assert total("locator", "eq", locator) == 1
        described = ask("describe_documents", locators=[locator])["documents"][0]
        assert described["chunks"] == item["chunks"]
        assert ask("read_document", reference=locator)["locator"] == locator
    chunks = ask("list_chunks")["chunks"] + ask("search", query="database")["result"]
    for chunk in chunks:
        for reference in (chunk["chunk_id"], chunk["fragment"]):
            read = ask("read_document", reference=reference)
            assert read["locator"] == chunk["locator"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-018")
def test_list_concepts_takes_a_root_and_a_depth(surface):
    def listed(**arguments):
        concepts = _structured(surface, "list_concepts", arguments)["concepts"]
        return [(item["id"], item["level"]) for item in concepts]

    assert listed(root="kb:database", depth=1) == [("kb:database", 1)]
    branch = listed(root="kb:database")
    assert branch[0] == ("kb:database", 1)
    assert {level for _, level in branch[1:]} == {2}
    assert {level for _, level in listed(depth=3)} == {1, 2, 3}


@pytest.mark.requirement("170-mcp-data-surface", "FR-019")
@pytest.mark.parametrize(
    ("tool", "key"),
    [("list_values", "values"), ("list_documents", "documents")],
)
def test_a_cursor_gives_the_next_page(surface, tool, key):
    request = {"attribute": "document.path"} if tool == "list_values" else {}
    everything = _structured(surface, tool, request)[key]
    first = _structured(surface, tool, {**request, "limit": 2})
    cursor = {"cursor": first["next_cursor"]}
    second = _structured(surface, tool, {**request, "limit": 2, **cursor})
    assert first[key] + second[key] == everything[:4]


def test_an_agent_can_call_the_tools_in_parallel(surface):
    calls = [*_surface_calls().items(), ("describe_database", {})] * 5

    async def together():
        return await asyncio.gather(
            *(surface.call_tool(tool, arguments) for tool, arguments in calls)
        )

    assert len(asyncio.run(together())) == len(calls)


def _recipe(server):
    answer = asyncio.run(server.get_prompt("organise_knowledge_base", {}))
    return " ".join(answer.messages[0].content.text.split())


@pytest.mark.requirement("170-knowledge-loop", "FR-033")
def test_the_recipe_reads_the_sections_before_it_labels_them(tmp_path):
    recipe = _recipe(_writing_server(tmp_path))
    read = recipe.index("read all the sections")
    assert read < recipe.index("Ask the person to approve")
    assert recipe.index("Ask the person to approve") < recipe.index("`targets`")
    # The cut of a group remains, for the groups that are too large to read.
    assert "too large to read" in recipe
    assert recipe.index("`targets`") < recipe.index("`examples`")


@pytest.mark.requirement("170-knowledge-loop", "FR-033")
def test_the_recipe_without_writing_still_reads_the_sections(surface):
    recipe = _recipe(surface)
    assert "read all the sections" in recipe
    assert "`targets`" not in recipe


def _instructions(server) -> str:
    return " ".join(server.instructions.split())


@pytest.mark.requirement("170-mcp-data-surface", "FR-009", "FR-010", "FR-011")
def test_the_title_and_the_description_come_from_the_manifest(tmp_path):
    pages = tmp_path / "handbook"
    pages.mkdir()
    (pages / "a.md").write_text("# A\n\nOne.\n")
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text("embeddings: hashing\npages: handbook\n")
    plain = build_server(Settings(manifest=manifest), pages=str(pages))
    answer = _json(plain, "describe_database")
    assert (answer["title"], answer["description"]) == ("handbook", None)

    manifest.write_text(
        manifest.read_text()
        + "title: Engine handbook\ndescription: Maintenance of the engines\n"
        "prefix:\n  fields: ['title: $.document.title']\n"
        "suffix:\n  fields: ['topics: $.topics']\n"
    )
    server = build_server(
        Settings(manifest=manifest), index_folder=str(pages), foreground=True
    )
    assert "Engine handbook" in _instructions(server)
    assert "Maintenance of the engines" in _instructions(server)
    answer = _json(server, "describe_database")
    assert answer["title"] == "Engine handbook"
    assert answer["description"] == "Maintenance of the engines"
    assert answer["prefix_fields"] == ["document.title"]
    assert answer["suffix_fields"] == ["topics"]
    assert "hashing" in answer["embedding"]["model"]
    assert answer["embedding"]["dimensions"] > 0
    assert answer["indexed_at"].endswith("Z")


@pytest.mark.requirement("170-mcp-data-surface", "FR-023")
def test_the_index_tool_takes_no_path(tmp_path):
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, pages=str(docs))
    properties = _definitions(server)["index"].input_schema["properties"]
    assert not {"path", "folder"} & set(properties)
    assert _json(server, "index", {"folder": "/etc"})["folder"] == str(docs)
    _wait_for(server, lambda job: job["state"] != "running")
    assert _paths(server) == ["a.md", "b.md", "c.md"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-002", "FR-024")
def test_the_documents_indexed_since_a_job_are_those_that_changed(tmp_path):
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, pages=str(docs))
    assert _describe(server)["indexing"]["state"] == "idle"
    assert _describe(server)["documents"] == 0, "the pages wait for a call of index"

    def index() -> dict:
        started = _json(server, "index")
        _wait_for(server, lambda job: job["state"] != "running")
        return started

    index()
    (docs / "b.md").write_text("# Beta\n\nParquet is a file format.\n")
    # The two times that an agent can read: from the job, and from its record.
    called = index()["started_at"]
    recorded = _describe(server)["indexing"]["last_job"]["started_at"]
    for started_at in (called, recorded):
        filters = {"indexed_at": {"gte": started_at}}
        found = _json(server, "list_documents", {"filters": filters})["documents"]
        assert [item["locator"] for item in found] == ["file://b.md"]


@pytest.mark.requirement("170-mcp-data-surface", "FR-025")
def test_every_answer_during_a_job_says_that_it_may_be_incomplete(
    tmp_path, monkeypatch
):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    calls = {
        **_surface_calls(),
        "describe_documents": {"locators": ["file://a.md"]},
        "read_document": {"reference": "a.md"},
        "list_concepts": {},
    }
    try:
        _wait_for(server, lambda job: job["files_done"] >= 1)
        for tool, arguments in calls.items():
            assert _structured(server, tool, arguments)["indexing"] == "running", tool
        state = _structured(server, "describe_database")["indexing"]["state"]
        assert state == "running"
    finally:
        embedder.release.set()
    _wait_for(server, lambda job: job["state"] != "running")
    for tool, arguments in calls.items():
        assert "indexing" not in _structured(server, tool, arguments), tool


# The knowledge loop through the tools (issue #170): group, label, index, filter.

LOOP_FAMILIES = {
    "engine": (6, "turbine thrust compressor nozzle blade rotor shaft"),
    "wing": (5, "airfoil lift flap spar slat aileron rib"),
    "cabin": (4, "seat galley window aisle luggage carpet curtain"),
}
LOOP_TOPICS = """\
version: 1
topics:
  - id: wing
    label: Wing
  - id: flight
    label: Flight
"""


@pytest.fixture
def loop(tmp_path):
    """A server that may write, over families of documents with a vocabulary."""
    for family, (size, words) in LOOP_FAMILIES.items():
        for number in range(size):
            (tmp_path / f"{family}-{number}.md").write_text(
                f"---\ntopics: [{family.title()}]\n---\n# {family.title()} parts\n\n"
                f"{words} item{number}.\n"
            )
    (tmp_path / ".topics.yaml").write_text(LOOP_TOPICS)
    for name in (".skos.ttl", ".skos.yaml"):
        shutil.copyfile(SKOS_PAGES / name, tmp_path / name)
    server = _writing_server(tmp_path)
    _index(server)
    return server


def _index(server) -> None:
    _json(server, "index")
    assert _wait_for(server, lambda job: job["state"] != "running")["state"] == "idle"


def _selected(server, **filters) -> set[str]:
    """The names of the documents that a filter selects."""
    found = _json(server, "list_documents", {"filters": filters, "limit": 200})
    return {item["locator"].removeprefix("file://") for item in found["documents"]}


def _files(folder) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes()
        for path in folder.iterdir()
        if not path.name.startswith("vectors.duckdb")
    }


@pytest.mark.requirement("170-knowledge-loop", "FR-002", "FR-004", "FR-005", "FR-021")
def test_a_preview_of_groups_is_what_the_same_request_saves(loop):
    request = {"groups": 3}
    preview = _json(loop, "cluster_chunks", {**request, "dry_run": True})
    assert preview["saved"] is False
    assert _json(loop, "describe_clusters")["drafts"] == []
    saved = _json(loop, "cluster_chunks", request)
    assert preview["groups"] == saved["groups"] != []
    assert sum(group["chunks"] for group in saved["groups"]) == saved["chunks"] == 15
    again = _json(loop, "cluster_chunks", request)
    assert again["replaced"] is True
    assert again["groups"] == saved["groups"]
    assert len(_json(loop, "describe_clusters")["drafts"]) == 1


@pytest.mark.requirement("170-knowledge-loop", "FR-002", "FR-005")
def test_a_part_is_grouped_without_changing_the_other_drafts(loop):
    _json(loop, "cluster_chunks", {"groups": 3, "name": "kept"})
    kept = _json(loop, "describe_clusters", {"name": "kept"})
    part = {"topics": {"in": ["Engine", "Wing"]}}
    assert _json(loop, "cluster_chunks", {"filters": part})["chunks"] == 11
    assert _json(loop, "describe_clusters", {"name": "kept"}) == kept
    two = _json(loop, "cluster_chunks", {"groups": 2, "dry_run": True})
    assert len(two["groups"]) <= 2 < len(kept["groups"])


@pytest.mark.requirement("170-knowledge-loop", "FR-007")
def test_a_grouping_above_the_limit_is_refused_with_the_size(loop, monkeypatch):
    monkeypatch.setattr("duckdb_vectors.drafts.MAX_CHUNKS", 10)
    with pytest.raises(ToolError, match="15 chunks to group, above the limit of 10"):
        _json(loop, "cluster_chunks")


@pytest.mark.requirement("170-knowledge-loop", "FR-011")
def test_every_tool_selects_the_members_of_a_group(loop):
    _json(loop, "cluster_chunks", {"groups": 3})
    group = {"cluster_group": {"eq": "corpus/1"}}
    members = _selected(loop, **group)
    assert members == {f"engine-{number}.md" for number in range(6)}
    assert _json(loop, "count_documents", {"filters": group})["documents"] == 6
    for tool, key in (("list_chunks", "chunks"), ("search", "result")):
        query = {"query": "parts"} if tool == "search" else {}
        found = _structured(loop, tool, {"filters": group, **query})[key]
        assert {local_path(item["locator"]) for item in found} == members, tool


@pytest.mark.requirement("170-knowledge-loop", "FR-012", "FR-013", "FR-014")
def test_a_topic_goes_to_a_group_then_goes_away(loop):
    _json(loop, "cluster_chunks", {"groups": 3})
    members = _selected(loop, cluster_group={"eq": "corpus/1"})
    request = {"label": "Flight", "group": "corpus/1"}
    (out,) = [
        f"{chunk['locator']}#{chunk['attributes']['section_path']}"
        for chunk in _json(
            loop,
            "list_chunks",
            {
                "filters": {"locator": {"eq": "file://engine-0.md"}},
                "attributes": ["section_path"],
            },
        )["chunks"]
    ]
    _json(loop, "assign_labels", {**request, "exclude": [out], "share": 1})
    _index(loop)
    assert _selected(loop, topics={"eq": "Flight"}) == members - {"engine-0.md"}
    assert _selected(loop, topics={"eq": "Engine"}) == members
    _json(loop, "assign_labels", {**request, "remove": True})
    _index(loop)
    assert _selected(loop, topics={"eq": "Engine"}) == members
    assert _selected(loop, topics={"eq": "Flight"}) == set()


@pytest.mark.requirement("170-knowledge-loop", "FR-012", "FR-014")
def test_a_concept_goes_to_one_section(loop, tmp_path):
    (tmp_path / "two.md").write_text(
        "---\ntopics: [Engine]\n---\n# Two\n\nturbine thrust.\n\n"
        "## Fuel\n\nnozzle blade.\n"
    )
    _index(loop)
    request = {"label": "kb:parquet", "targets": ["two.md#two/fuel"]}
    _json(loop, "assign_labels", request)
    _index(loop)
    about = {"skos.subject": {"contains": "kb:parquet"}}
    (chunk,) = _json(loop, "list_chunks", {"filters": about, "attributes": ["topics"]})[
        "chunks"
    ]
    assert (chunk["locator"], chunk["title"]) == ("file://two.md", "Fuel")
    assert chunk["attributes"]["topics"] == ["Engine"]


@pytest.mark.requirement("170-knowledge-loop", "FR-015")
def test_a_label_out_of_the_vocabulary_is_refused(loop, tmp_path):
    before = _files(tmp_path)
    with pytest.raises(ToolError, match="unknown label 'Fligth'.*Flight"):
        _json(loop, "assign_labels", {"label": "Fligth", "targets": ["wing-0.md"]})
    assert _files(tmp_path) == before


@pytest.mark.requirement("170-knowledge-loop", "FR-017")
def test_a_new_concept_is_listed_under_its_parent(loop):
    change = {"add": "concept", "label": "Vector store", "broader": "kb:database"}
    _json(loop, "update_vocabulary", {"changes": [change]})
    _index(loop)
    listed = _json(loop, "list_concepts", {"root": "kb:database"})["concepts"]
    (concept,) = [item for item in listed if item["id"] == "kb:vector-store"]
    assert concept["broader"] == ["kb:database"]
    assert concept["documents"] == 0


@pytest.mark.requirement("170-knowledge-loop", "FR-021")
def test_a_preview_of_the_vocabulary_writes_no_file(loop, tmp_path):
    before = _files(tmp_path)
    changes = [{"add": "topic", "label": "Landing gear"}]
    request = {"changes": changes, "dry_run": True}
    answer = _json(loop, "update_vocabulary", request)
    assert answer["written"] is False
    assert "label: Landing gear" in answer["text"][".topics.yaml"]
    assert _files(tmp_path) == before


@pytest.mark.requirement("170-knowledge-loop", "FR-019")
def test_a_wrong_change_of_the_vocabulary_writes_no_file(loop, tmp_path):
    before = _files(tmp_path)
    changes = [
        {"add": "topic", "label": "Landing gear"},
        {"add": "concept", "label": "New", "broader": "kb:none"},
    ]
    with pytest.raises(ToolError, match="unknown parent"):
        _json(loop, "update_vocabulary", {"changes": changes})
    assert _files(tmp_path) == before


@pytest.mark.requirement("170-knowledge-loop", "FR-026")
def test_the_recipe_is_offered_with_an_optional_subject(loop):
    (prompt,) = asyncio.run(loop.list_prompts())
    assert prompt.name == "organise_knowledge_base"
    assert [(item.name, item.required) for item in prompt.arguments] == [
        ("subject", False)
    ]
    answer = asyncio.run(loop.get_prompt(prompt.name, {"subject": "wings"}))
    assert "'wings'" in answer.messages[0].content.text


@pytest.mark.requirement("170-knowledge-loop", "FR-026")
def test_the_recipe_asks_for_approval_before_the_tools_that_write(tmp_path):
    recipe = _recipe(_writing_server(tmp_path))
    approval = recipe.index("Ask the person to approve")
    assert all(recipe.index(name) > approval for name in WRITING_TOOLS)


@pytest.mark.requirement("170-knowledge-loop", "FR-026")
def test_the_recipe_without_the_permission_ends_with_the_proposals(surface):
    recipe = _recipe(surface)
    assert "Stop at these proposals" in recipe
    assert "write: true" in recipe
    assert not any(name in recipe for name in WRITING_TOOLS)


# The server before the tools of the memory (#176). A change made on purpose is
# copied to the fixture, from the file that the test names.
SURFACE = Path(__file__).parent / "fixtures" / "mcp_surface.json"
ANSWERS = Path(__file__).parent / "fixtures" / "document_answers.json"


def _surface(root, settings="") -> dict:
    """What an agent gets when it connects: tools, prompts and instructions."""
    root.mkdir()
    manifest = root / ".duckdb-vectors.yaml"
    manifest.write_text("title: Handbook\nembeddings: hashing\n" + settings)
    server = build_server(Settings(manifest=manifest), pages=str(root))
    return {
        "instructions": server.instructions,
        "tools": {
            name: tool.model_dump(
                mode="json", include={"description", "input_schema", "annotations"}
            )
            for name, tool in _definitions(server).items()
        },
        "prompts": [
            prompt.model_dump(mode="json", exclude_none=True)
            for prompt in asyncio.run(server.list_prompts())
        ],
    }


@pytest.mark.requirement("176-memory-tools", "FR-019")
def test_nothing_changes_for_an_agent_without_a_memory(tmp_path):
    found = {
        "read": _surface(tmp_path / "read"),
        "write": _surface(tmp_path / "write", "mcp:\n  write: true\n"),
    }
    actual = tmp_path / "mcp_surface.json"
    actual.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
    assert found == json.loads(SURFACE.read_text("utf-8")), f"see {actual}"


@pytest.mark.requirement("176-memory-tools", "FR-006")
@pytest.mark.parametrize("memory", ["", "memory: {}\n"])
def test_the_search_tool_keeps_its_answers_on_documents(
    tmp_path, tagged_folder, memory
):
    """They are the answers of the release before the memory (SC-007)."""
    expected = json.loads(ANSWERS.read_text("utf-8"))["bm25=False"]
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text("embeddings: hashing\n" + memory)
    settings = Settings(
        manifest=manifest,
        prefix_fields=["product: $.product.name", "audience: $.audience[*]"],
    )
    with VectorStore(settings=settings) as store:
        index_folder(store, tagged_folder)
    server = build_server(settings, pages=str(tmp_path))
    for question, passages in expected.items():
        hits = _structured(server, "search", {"query": question, "top_k": 10})["result"]
        assert [[hit["chunk_id"], round(hit["score"], 10)] for hit in hits] == [
            passage[:2] for passage in passages
        ]
        assert all("note" not in hit for hit in hits)


@pytest.mark.requirement("176-memory-tools", "FR-006")
def test_the_search_tool_leaves_out_replaced_notes(tmp_path):
    manifest = memory_base(tmp_path)
    # A page of a person may have an attribute of the same name.
    (tmp_path / "pages" / "own.md").write_text(
        "---\nmemory:\n  status: retired\n---\n# Own\n\nRefunds of a person.\n"
    )
    with VectorStore(manifest=manifest) as store:
        index_folder(store, tmp_path / "pages")
        memory = Memory(store, manifest)
        [old] = memory.write([new_note(title="Old", text="Refunds take 14 days.")])
        links = NoteLinks(supersedes=[old.note.id])
        [new] = memory.write([new_note(title="New", links=links)])
    server = build_server(Settings(manifest=manifest), pages=str(tmp_path / "pages"))

    def found(**arguments) -> dict:
        arguments = {"query": "refunds take days", "top_k": 20, **arguments}
        hits = _structured(server, "search", arguments)["result"]
        return {hit["locator"]: hit.get("note") for hit in hits}

    current = found()
    assert old.note.locator not in current
    assert current["file://own.md"] is None
    assert current[new.note.locator] == {
        "id": new.note.id,
        "status": "active",
        "created": format_time(new.note.created),
    }
    assert set(found(filters={"title": {"in": ["Old", "New"]}})) == {new.note.locator}
    for name in ("memory.status", "$.memory.status"):
        replaced = found(filters={name: "superseded"})
        assert replaced[old.note.locator]["status"] == "superseded"


@pytest.mark.requirement("190-managed-documentation", "FR-022", "FR-023", "FR-025")
def test_the_recipe_follows_the_cycle_and_lets_a_person_delegate(tmp_path):
    recipe = _recipe(_writing_server(tmp_path))
    stages = ["write five to ten questions", "`cluster_chunks`", "`update_vocabulary`"]
    stages += ["`assign_labels`", "Call `index`", "Report the names"]
    places = [recipe.index(stage) for stage in stages]
    assert places == sorted(places)
    assert "once for all the proposals together" in recipe
    assert "delegates the decision" in recipe
    assert "write with the same arguments" in recipe
    assert "preview again when you change" in recipe
    assert "does not cover commands that call a paid model" in recipe
    assert "`remove: true`" in recipe


# --- Exact matches on the text (issue #191) -----------------------------------


@pytest.fixture
def exact_server(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "errors.md").write_text(
        "# Errors\n\nThe code E404 is raised.\n\n## Retry\n\nE404 again, then E500.\n"
    )
    (pages / "guide.md").write_text(
        "# Guide\n\nCall it after E404.\n\n## End\n\nBye.\n"
    )
    (pages / "other.md").write_text("# Other\n\nNothing about errors.\n")
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    return build_server(settings, index_folder=str(pages), foreground=True)


@pytest.mark.requirement("191-exact-matches", "FR-003")
def test_the_six_tools_find_an_exact_string(exact_server):
    filters = {"text": {"contains": "E404"}}

    def ask(name, **arguments):
        return _json(exact_server, name, {"filters": filters, **arguments})

    assert ask("list_chunks", limit=1)["total"] == 3
    # The two documents that match, with all the chunks that they hold.
    assert ask("count_documents") == {"documents": 2, "chunks": 4}
    names = [item["locator"] for item in ask("list_documents")["documents"]]
    assert names == ["file://errors.md", "file://guide.md"]
    values = ask("list_values", attribute="document.title")["values"]
    assert sum(item["documents"] for item in values) == 2
    assert ask("describe_attributes")["attributes"][0]["documents"] == 2
    arguments = {"filters": filters, "query": "unrelated words"}
    hits = _structured(exact_server, "search", arguments)["result"]
    assert len(hits) == 3 and all("E404" in hit["text"] for hit in hits)


@pytest.mark.requirement("191-exact-matches", "FR-003")
def test_an_absent_string_is_a_real_zero(exact_server):
    filters = {"filters": {"text": {"contains": "E999"}}}
    counted = _json(exact_server, "count_documents", filters)
    assert counted == {"documents": 0, "chunks": 0}
    assert _json(exact_server, "list_chunks", filters)["total"] == 0


@pytest.mark.requirement("191-exact-matches", "FR-005")
def test_an_agent_reads_excerpts(exact_server):
    filters = {"text": {"matches": r"E\d+"}}
    answer = _json(exact_server, "list_chunks", {"filters": filters, "excerpts": True})
    assert all("text" not in item for item in answer["chunks"])
    assert any("E500" in part for c in answer["chunks"] for part in c["excerpts"])


@pytest.mark.requirement("191-exact-matches", "FR-004")
@pytest.mark.parametrize("name", ["list_chunks", "count_documents", "search"])
def test_a_refused_expression_reaches_the_agent(exact_server, name):
    arguments = {"filters": {"text": {"matches": "E(?=4)"}}}
    if name == "search":
        arguments["query"] = "errors"
    with pytest.raises(ToolError, match="lookahead.*wider pattern"):
        asyncio.run(exact_server.call_tool(name, arguments))


@pytest.mark.requirement("191-exact-matches", "FR-007")
def test_an_agent_is_sent_to_an_exact_match_for_an_identifier(surface):
    texts = {name: tool.description for name, tool in _definitions(surface).items()}
    assert "Do not use `search`" in surface.instructions
    assert '{"text": {"contains":' in surface.instructions
    assert "Zero means" in surface.instructions
    assert "exact identifier" in texts["search"] and "``text``" in texts["search"]
    assert "acronyms" not in texts["search"]
    assert "all the uses of an identifier" in " ".join(texts["list_chunks"].split())


@pytest.mark.requirement("191-exact-matches", "FR-008")
def test_the_limits_of_the_expressions_are_in_the_definition(surface):
    text = _definitions(surface)["count_documents"].description
    for limit in ("RE2", "lookahead", "backreference", "(?m)", "(?s)", "accents"):
        assert limit in text, limit
    assert r'"E4\\d+|E5\\d+"' in text  # as JSON needs it


@pytest.mark.requirement("190-managed-documentation", "FR-023")
def test_the_tool_asks_to_say_how_to_undo_the_labels(tmp_path):
    tool = _definitions(_writing_server(tmp_path))["assign_labels"]
    description = " ".join(tool.description.split())
    assert "say how to undo it: the same call with ``remove: true``" in description
