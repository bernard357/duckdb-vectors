"""In-process tests for the MCP stdio server's search and report tools.

Offline and deterministic: the ``hashing`` backend needs no model download and
no network. Tools are exercised through the server's own ``call_tool`` /
``list_tools`` API (no real subprocess, no stdio pipe).
"""

import asyncio
import base64
import json
import threading
from pathlib import Path

import duckdb
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from duckdb_vectors.attribute_stats import rebuild
from duckdb_vectors.catalog import CatalogError
from duckdb_vectors.config import Settings
from duckdb_vectors.filters import FilterError
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import (
    READ_ONLY,
    build_server,
    flagged,
    open_catalog,
)
from duckdb_vectors.models import Chunk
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


def test_tools_are_registered(indexed_db):
    server = _server(indexed_db)
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {"search", "report"} <= names


def test_tool_descriptions_are_non_trivial(indexed_db):
    server = _server(indexed_db)
    tools = {
        tool.name: tool.description or "" for tool in asyncio.run(server.list_tools())
    }
    assert "knowledge base" in tools["search"].lower()
    assert "keyword" in tools["search"].lower()
    assert "knowledge base" in tools["report"].lower()


def test_server_carries_description_and_instructions(indexed_db):
    """The server is self-describing at the MCP `initialize` handshake.

    Beyond the per-tool docstrings, the client sees a server-level
    `description` and an `instructions` block framing the tools (scope with
    `report`, ground with `search`, refresh with `index`; documents never
    changed; JSON),
    and it states the file-creation and embedding facts honestly rather than
    claiming the tools are read-only.
    """
    server = _server(indexed_db)
    assert "knowledge base" in (server.description or "").lower()
    instructions = (server.instructions or "").lower()
    assert "report" in instructions
    assert "search" in instructions
    assert "`schema`" in instructions
    assert "`stat`" in instructions
    assert "`find`" in instructions
    assert "`count`" in instructions
    assert "`vocabulary`" in instructions
    assert "`sql`" not in instructions
    assert "`index`" in instructions
    assert "never change your documents" in instructions
    assert "create an empty database file" in instructions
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


def test_report_tool_describes_index(indexed_db):
    server = _server(indexed_db)
    result = asyncio.run(server.call_tool("report", {}))
    assert result.is_error is False
    payload = json.loads(result.content[0].text)
    assert payload["backend"] == "hashing"
    assert payload["chunks"] == 3
    assert payload["dimensions"] == 384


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
    indexing = _report(server)["indexing"]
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
    asyncio.run(server.call_tool("report", {}))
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


def _report(server) -> dict:
    return json.loads(asyncio.run(server.call_tool("report", {})).content[0].text)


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
        indexing = _report(server)["indexing"]
        if condition(indexing):
            return indexing
        assert time.monotonic() < deadline, indexing
        time.sleep(0.02)


def test_the_server_answers_before_background_indexing_ends(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        names = {tool.name for tool in asyncio.run(server.list_tools())}
        assert {"search", "report"} <= names
        indexing = _report(server)["indexing"]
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
    assert _report(server)["chunks"] == indexing["chunks"] > 0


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
    before = _report(server)["chunks"]
    docs.rename(tmp_path / "away")

    asyncio.run(server.call_tool("index", {}))

    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "failed"
    assert "does not exist" in indexing["error"]
    assert _report(server)["chunks"] == before > 0


def test_the_index_tool_keeps_the_index_when_the_folder_is_empty(tmp_path):
    docs = _three_docs(tmp_path)
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)
    before = _report(server)["chunks"]
    for path in docs.iterdir():
        path.unlink()

    asyncio.run(server.call_tool("index", {}))

    indexing = _wait_for(server, lambda item: item["state"] != "running")
    assert indexing["state"] == "failed"
    assert "holds 3 documents;" in indexing["error"]
    assert _report(server)["chunks"] == before > 0


def test_a_server_without_index_reports_an_idle_job(indexed_db):
    indexing = _report(_server(indexed_db))["indexing"]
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
    assert _report(server)["sources"] == ["a.md", "b.md", "c.md"]
    (docs / "d.md").write_text("# Delta\n\nZebra crossing.\n")
    started = json.loads(asyncio.run(server.call_tool("index", {})).content[0].text)
    assert started["state"] == "running"
    _wait_for(server, lambda item: item["state"] != "running")
    assert chunker.walked[-1] == (str(docs), True)
    assert _report(server)["sources"] == ["a.md", "b.md", "c.md", "d.md"]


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


def test_the_index_tool_is_registered_only_with_a_folder(indexed_db, tmp_path):
    def names(server):
        return {tool.name for tool in asyncio.run(server.list_tools())}

    settings = Settings(db_path=indexed_db, backend="hashing")
    expected = {
        "search",
        "describe_database",
        "count_documents",
        "list_documents",
        "describe_attributes",
        "list_values",
        "describe_documents",
        "list_chunks",
        "read_document",
        "list_concepts",
        "report",
        "schema",
        "stat",
        "find",
        "get",
        "count",
        "documents",
        "vocabulary",
        "clusters",
        "cluster",
    }
    assert names(build_server(settings)) == expected
    docs = _three_docs(tmp_path)
    paged = build_server(settings, pages=str(docs))
    assert names(paged) == expected | {"index"}
    assert _report(paged)["indexing"]["state"] == "idle"


def test_documents_lists_indexed_locators_with_chunk_counts(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\nFirst passage.\n", encoding="utf-8")
    (docs / "b.md").write_text("# B\n\nSecond passage.\n", encoding="utf-8")
    settings = Settings(db_path=str(tmp_path / "files.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(docs), foreground=True)
    result = asyncio.run(server.call_tool("documents", {}))
    payload = json.loads(result.content[0].text)
    assert payload["documents"] == [
        {"locator": "file://a.md", "chunks": 1},
        {"locator": "file://b.md", "chunks": 1},
    ]
    assert payload["returned"] == 2
    assert payload["has_more"] is False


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


def test_report_shows_the_persisted_job_after_a_restart(tmp_path):
    docs = _three_docs(tmp_path)
    db = str(tmp_path / "persisted.duckdb")
    first = build_server(
        Settings(db_path=db, backend="hashing"),
        index_folder=str(docs),
        foreground=True,
    )
    assert _report(first)["indexing"]["last_job"]["status"] == "succeeded"

    second = build_server(Settings(db_path=db, backend="hashing"))
    indexing = _report(second)["indexing"]
    assert indexing["state"] == "idle"
    assert indexing["last_job"]["status"] == "succeeded"
    assert indexing["last_job"]["files_done"] == 3


def test_report_settles_a_stale_running_job(tmp_path):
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

    indexing = _report(_server(db))["indexing"]
    assert indexing["last_job"]["status"] == "interrupted"
    assert "gone" in indexing["last_job"]["error"]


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


def test_report_during_a_run_keeps_the_job_running(tmp_path, monkeypatch):
    embedder = _GatedEmbedder()
    server = _background_server(tmp_path, monkeypatch, embedder)
    try:
        _wait_for(server, lambda item: item["files_done"] >= 1)
        assert _report(server)["indexing"]["last_job"]["status"] == "running"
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


def test_new_tools_are_registered(typed_server):
    names = {tool.name for tool in asyncio.run(typed_server.list_tools())}
    expected = {
        "search",
        "find",
        "get",
        "count",
        "schema",
        "stat",
        "vocabulary",
        "report",
    }
    assert expected <= names


def test_schema_exposes_attributes_not_views(typed_server):
    answer = _json(typed_server, "schema")
    paths = {item["path"] for item in answer["attributes"]}
    assert {"$.audience", "$.topics[*]", "$.priority"} <= paths
    assert "views" not in answer
    assert set(answer["attributes"][0]) == {
        "path",
        "kind",
        "type",
        "coverage",
        "filterable",
        "origin",
        "operators",
    }


def test_stat_returns_detail_and_an_example(typed_server):
    answer = _json(typed_server, "stat", {"attributes": ["audience"]})
    detail = answer["audience"]
    assert detail["coverage"] > 0
    assert detail["top_values"]
    assert detail["example"] == {"audience": {"eq": "staff"}}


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
def test_search_and_find_match_the_same_list_attribute(typed_server, path):
    filters = {path: {"in": ["sql"]}}
    result = asyncio.run(
        typed_server.call_tool("search", {"query": "incident", "filters": filters})
    )
    found = _json(typed_server, "find", {"filters": filters, "limit": 100})
    searched = {hit["chunk_id"] for hit in result.structured_content["result"]}
    assert searched
    assert searched == {chunk["chunk_id"] for chunk in found["chunks"]}


@pytest.mark.parametrize("tool", ["search", "find"])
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


def test_find_pages_in_stable_order_and_rejects_a_stale_cursor(typed_server):
    first = _json(
        typed_server,
        "find",
        {"filters": {"audience": {"eq": "staff"}}, "limit": 1},
    )
    assert first["returned"] == 1
    assert first["has_more"] is True
    second = _json(
        typed_server,
        "find",
        {
            "filters": {"audience": {"eq": "staff"}},
            "limit": 1,
            "cursor": first["next_cursor"],
        },
    )
    assert second["chunks"][0]["chunk_id"] != first["chunks"][0]["chunk_id"]
    with pytest.raises(ToolError, match="stale cursor"):
        asyncio.run(
            typed_server.call_tool(
                "find",
                {
                    "filters": {"audience": {"eq": "public"}},
                    "cursor": first["next_cursor"],
                },
            )
        )


def _all_find_chunks(server, arguments):
    chunks = []
    cursor = None
    while True:
        page_args = dict(arguments)
        if cursor is not None:
            page_args["cursor"] = cursor
        page = _json(server, "find", page_args)
        chunks.extend(page["chunks"])
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    return chunks


def test_find_defaults_to_stamp_order(typed_server):
    args = {"filters": {"audience": {"eq": "staff"}}, "limit": 1}
    default = _all_find_chunks(typed_server, args)
    explicit = _all_find_chunks(typed_server, {**args, "order": "stamp"})
    assert default
    assert [chunk["chunk_id"] for chunk in default] == [
        chunk["chunk_id"] for chunk in explicit
    ]


def test_find_orders_by_locator_with_stable_tiebreaker(typed_server):
    filters = {"document.title": {"eq": "Incident runbook"}}
    chunks = _all_find_chunks(
        typed_server, {"filters": filters, "limit": 1, "order": "locator"}
    )
    assert chunks
    tuples = [
        (chunk["locator"], chunk["position"], chunk["chunk_id"]) for chunk in chunks
    ]
    assert tuples == sorted(tuples)
    assert len({chunk["chunk_id"] for chunk in chunks}) == len(chunks)


def test_find_orders_by_title_with_tiebreaker(typed_server):
    chunks = _all_find_chunks(
        typed_server,
        {
            "filters": {"topics": {"in": ["duckdb"]}},
            "limit": 1,
            "order": "title",
        },
    )
    assert chunks
    tuples = [
        (chunk["title"], chunk["locator"], chunk["position"], chunk["chunk_id"])
        for chunk in chunks
    ]
    assert tuples == sorted(tuples)


def test_find_orders_by_chunk_id(typed_server):
    chunks = _all_find_chunks(
        typed_server,
        {
            "filters": {"audience": {"eq": "staff"}},
            "limit": 1,
            "order": "chunk_id",
        },
    )
    ids = [chunk["chunk_id"] for chunk in chunks]
    assert ids == sorted(ids)


@pytest.mark.parametrize("order", ["stamp", "locator", "title", "chunk_id"])
def test_find_keeps_the_filter_on_every_page(tmp_path, order):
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

    chunks = _all_find_chunks(
        build_server(settings),
        {"filters": {"kind": "keep"}, "limit": 2, "order": order},
    )

    expected = [f"{name}:{n}" for name in ("a.md", "b.md") for n in (1, 3, 5)]
    assert [chunk["chunk_id"] for chunk in chunks] == expected


def test_find_rejects_cursor_from_another_order(typed_server):
    args = {"filters": {"audience": {"eq": "staff"}}, "limit": 1}
    first = _json(typed_server, "find", args)
    assert first["next_cursor"] is not None
    with pytest.raises(ToolError, match="stale cursor"):
        asyncio.run(
            typed_server.call_tool(
                "find", {**args, "order": "locator", "cursor": first["next_cursor"]}
            )
        )


def test_find_rejects_version_1_cursor(typed_server):
    args = {"filters": {"audience": {"eq": "staff"}}, "limit": 1}
    first = _json(typed_server, "find", args)
    payload = json.loads(base64.urlsafe_b64decode(first["next_cursor"].encode()))
    assert payload["v"] == 2
    payload["v"] = 1
    old_cursor = base64.urlsafe_b64encode(
        json.dumps(payload, sort_keys=True).encode()
    ).decode()
    with pytest.raises(ToolError, match="stale cursor"):
        asyncio.run(typed_server.call_tool("find", {**args, "cursor": old_cursor}))


def test_count_agrees_with_find_and_supports_grouping(typed_server):
    filters = {"audience": {"eq": "staff"}}
    answer = _json(typed_server, "count", {"filters": filters})
    found = _json(typed_server, "find", {"filters": filters, "limit": 100})
    assert answer["count"] == len(found["chunks"])
    grouped = _json(
        typed_server, "count", {"filters": filters, "group_by": "topics[*]"}
    )
    assert grouped["count"] == answer["count"]
    assert grouped["groups"]
    assert grouped["truncated"] is False


def test_grouped_count_is_stable_and_typed(typed_server):
    first = _json(typed_server, "count", {"group_by": "topics[*]", "limit": 2})
    second = _json(typed_server, "count", {"group_by": "topics[*]", "limit": 2})
    assert first["groups"] == second["groups"]
    counts = [group["count"] for group in first["groups"]]
    assert counts == sorted(counts, reverse=True)
    numeric = _json(typed_server, "count", {"group_by": "priority", "limit": 10})
    assert {group["value"] for group in numeric["groups"]} == {1, 3}
    reviewed = _json(typed_server, "count", {"group_by": "reviewed", "limit": 10})
    assert {group["value"] for group in reviewed["groups"]} == {True, False}


def test_grouped_count_pages_every_value_once(paged_server):
    values = []
    pages = 0
    cursor = None
    while True:
        arguments = {"group_by": "topics[*]", "limit": 10}
        if cursor is not None:
            arguments["cursor"] = cursor
        page = _json(paged_server, "count", arguments)
        pages += 1
        assert set(page) == {
            "count",
            "unit",
            "groups",
            "returned",
            "has_more",
            "next_cursor",
        }
        assert "other" not in page and "truncated" not in page
        assert page["returned"] == len(page["groups"])
        values.extend(group["value"] for group in page["groups"])
        if not page["has_more"]:
            assert page["next_cursor"] is None
            break
        cursor = page["next_cursor"]
    assert pages == 5
    assert values == [f"topic-{index:02d}" for index in range(1, 51)]


def test_grouped_count_rejects_stale_and_malformed_cursors(typed_server):
    arguments = {"group_by": "topics[*]", "limit": 1}
    first = _json(typed_server, "count", arguments)
    cursor = first["next_cursor"]
    assert cursor is not None
    changed_filter = {
        **arguments,
        "filters": {"audience": {"eq": "staff"}},
        "cursor": cursor,
    }
    with pytest.raises(ToolError, match="stale cursor"):
        asyncio.run(typed_server.call_tool("count", changed_filter))
    with pytest.raises(ToolError, match="stale cursor"):
        asyncio.run(
            typed_server.call_tool(
                "count", {"group_by": "priority", "limit": 1, "cursor": cursor}
            )
        )
    payload = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    payload["index"] = "changed"
    changed_index = base64.urlsafe_b64encode(
        json.dumps(payload, sort_keys=True).encode()
    ).decode()
    with pytest.raises(ToolError, match="stale cursor"):
        asyncio.run(
            typed_server.call_tool("count", {**arguments, "cursor": changed_index})
        )
    with pytest.raises(ToolError, match="invalid cursor"):
        asyncio.run(typed_server.call_tool("count", {**arguments, "cursor": "!!!"}))


def test_grouped_count_without_cursor_keeps_bounded_shape(typed_server):
    default = _json(typed_server, "count", {"group_by": "topics[*]"})
    paged = _json(typed_server, "count", {"group_by": "topics[*]", "limit": 1})
    assert set(default) == {"count", "unit", "groups", "other", "truncated"}
    assert len(default["groups"]) <= 20
    assert default["count"] == paged["count"]
    assert default["unit"] == "chunks"
    assert "other" not in paged and "truncated" not in paged
    assert paged["returned"] == 1


def test_grouped_count_rejects_limit_above_maximum(typed_server):
    with pytest.raises(ToolError, match="100"):
        asyncio.run(
            typed_server.call_tool("count", {"group_by": "topics[*]", "limit": 101})
        )


def test_vocabulary_reports_unavailable_without_a_scheme(typed_server):
    answer = _json(typed_server, "vocabulary")
    assert answer["available"] is False
    assert answer["concepts"] == []


def test_the_cluster_tools_round_trip(tmp_path):
    db = str(tmp_path / "clustered.duckdb")
    writer = VectorStore(db_path=db, backend="hashing")
    try:
        index_folder(writer, CLUSTER_PAGES)
    finally:
        writer.close()
    server = _server(db)
    report = _json(server, "cluster", {"min_size": 2})
    assert report["written"] is True
    answer = _json(server, "clusters")
    assert answer["available"] is True
    assert answer["state"] == "current"
    assert answer["parameters"]["threshold"] == 0.25
    assert answer["parameters"]["min_size"] == 2
    group = answer["clusters"][0]
    assert group["id"].startswith("c-")
    assert group["medoid"]
    assert not group["medoid"].startswith("file://")
    assert group["pinned"] is False
    assert answer["returned"] == len(answer["clusters"])
    assert answer["truncated"] is False
    one = _json(server, "clusters", {"cluster": group["id"]})
    assert one["returned"] == 1
    assert one["clusters"][0]["members"]


def test_an_index_invalidates_the_groups_and_keeps_the_pinned_one(tmp_path):
    settings = Settings(db_path=str(tmp_path / "invalidated.duckdb"), backend="hashing")
    server = build_server(settings, index_folder=str(CLUSTER_PAGES), foreground=True)
    _json(server, "cluster", {"min_size": 2})
    asyncio.run(server.call_tool("index", {}))
    _wait_for(server, lambda item: item["state"] != "running")
    answer = _json(server, "clusters")
    assert answer["state"] == "invalidated"
    assert answer["invalidated_at"]
    assert answer["parameters"]["min_size"] == 2
    assert [group["id"] for group in answer["clusters"]] == ["manual"]
    assert answer["clusters"][0]["pinned"] is True


def test_clusters_refuses_an_unknown_id_noise_and_an_out_of_range_limit(tmp_path):
    db = str(tmp_path / "unknown.duckdb")
    writer = VectorStore(db_path=db, backend="hashing")
    writer.add_texts(["a#0"], ["alpha beta"], metadatas=[{"locator": "file://a.md"}])
    writer.close()
    server = _server(db)
    with pytest.raises(ToolError, match="unknown cluster id"):
        asyncio.run(server.call_tool("clusters", {"cluster": "c-nope"}))
    with pytest.raises(ToolError, match="noise"):
        asyncio.run(server.call_tool("clusters", {"cluster": "noise"}))
    with pytest.raises(ToolError):
        asyncio.run(server.call_tool("clusters", {"limit": 1001}))


def test_clusters_reads_a_legacy_record_as_unknown(tmp_path):
    db = str(tmp_path / "legacy.duckdb")
    writer = VectorStore(db_path=db, backend="hashing")
    try:
        writer.add_texts(
            ["a#0"],
            ["alpha beta"],
            metadatas=[{"locator": "file://a.md", "cluster": "c-old"}],
        )
        writer.write_state(
            "clusters",
            json.dumps(
                {
                    "generated_at": "2026-01-01T00:00:00Z",
                    "threshold": 0.2,
                    "min_size": 2,
                    "assignments": {"file://a.md": "c-old"},
                }
            ),
        )
    finally:
        writer.close()
    answer = _json(_server(db), "clusters")
    assert answer["state"] == "unknown"
    assert answer["parameters"]["threshold"] == 0.2
    assert answer["clusters"][0]["pinned"] is False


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
