"""In-process tests for the MCP stdio server's search and report tools.

Offline and deterministic: the ``hashing`` backend needs no model download and
no network. Tools are exercised through the server's own ``call_tool`` /
``list_tools`` API (no real subprocess, no stdio pipe).
"""

import asyncio
import json
import threading

import duckdb
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from duckdb_vectors.config import Settings
from duckdb_vectors.mcp_server import build_server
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
    assert {"chunk_id", "text", "source", "title", "metadata", "score"} == set(hits[0])
    # metadata round-trips, and internal scoring is not exposed.
    assert hits[0]["metadata"] == {"kind": "reference", "topic": "database"}
    assert "vector_rank" not in hits[0]
    assert "text_rank" not in hits[0]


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
        import threading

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
        import threading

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
        assert hits and hits[0]["source"] == "a.md"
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
    assert result.structured_content["result"][0]["source"] == "a.md"
    assert not result.meta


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
    assert names(build_server(settings)) == {"search", "report", "schema", "sql"}
    docs = _three_docs(tmp_path)
    paged = build_server(settings, pages=str(docs))
    assert names(paged) == {"search", "report", "schema", "sql", "index"}
    assert _report(paged)["indexing"]["state"] == "idle"


# The schema and sql tools (issue #122), over the pages of fixtures/topics.


def _json(server, tool: str, arguments: dict | None = None):
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False
    return json.loads(result.content[0].text)


@pytest.fixture
def topics_server(topics_settings, tmp_path):
    local = tmp_path / ".sql"
    local.mkdir()
    (local / "billing.sql").write_text(
        "-- Chunks of billing.md.\nSELECT chunk_id FROM kb_chunks "
        "WHERE source = 'billing.md' ORDER BY chunk_id;\n",
        encoding="utf-8",
    )
    (local / "check-nothing.sql").write_text(
        "-- Never fails.\nSELECT 1 WHERE false;\n", encoding="utf-8"
    )
    return build_server(topics_settings, sql_folder=local)


def test_schema_lists_the_views_with_their_columns(topics_server):
    views = {view["name"]: view for view in _json(topics_server, "schema")["views"]}
    assert set(views) == {
        "kb_chunks",
        "kb_documents",
        "kb_annotations",
        "kb_topics",
        "kb_subjects",
        "kb_projection",
    }
    assert views["kb_topics"]["columns"] == [
        {"name": "chunk_id", "type": "VARCHAR"},
        {"name": "topic", "type": "VARCHAR"},
    ]


def test_schema_lists_the_statements_local_and_reference(topics_server):
    statements = {
        item["name"]: item for item in _json(topics_server, "schema")["statements"]
    }
    assert statements["billing"] == {
        "name": "billing",
        "description": "Chunks of billing.md.",
        "origin": "local",
        "check": False,
    }
    assert statements["check-nothing"]["check"] is True
    assert statements["topics"]["origin"] == "reference"
    assert statements["check-empty-chunks"]["check"] is True


def test_sql_runs_a_named_statement(topics_server):
    answer = _json(topics_server, "sql", {"statement": "billing"})
    assert answer["statement"] == "billing"
    assert answer["columns"] == ["chunk_id"]
    assert answer["row_count"] == len(answer["rows"]) > 0
    assert all(row["chunk_id"].startswith("billing.md") for row in answer["rows"])
    assert answer["truncated"] is False


def test_sql_runs_a_select_over_the_views(topics_server):
    answer = _json(
        topics_server,
        "sql",
        {"statement": "SELECT DISTINCT topic FROM kb_topics ORDER BY topic"},
    )
    assert answer["statement"] is None
    assert answer["rows"] == [{"topic": "Invoicing"}]


def test_sql_caps_the_rows_and_says_so(topics_server):
    every = _json(topics_server, "sql", {"statement": "SELECT * FROM kb_chunks"})
    assert every["row_count"] > 1
    capped = _json(
        topics_server, "sql", {"statement": "SELECT * FROM kb_chunks", "max_rows": 1}
    )
    assert capped["row_count"] == 1
    assert len(capped["rows"]) == 1
    assert capped["truncated"] is True


def test_sql_refuses_an_unknown_name(topics_server):
    with pytest.raises(ToolError, match="no statement named 'nothing'"):
        asyncio.run(topics_server.call_tool("sql", {"statement": "nothing"}))


def test_sql_reports_an_sql_error(topics_server):
    with pytest.raises(ToolError, match="kb_nothing"):
        asyncio.run(
            topics_server.call_tool("sql", {"statement": "SELECT * FROM kb_nothing"})
        )


@pytest.mark.parametrize(
    "statement",
    [
        "COPY (SELECT 1) TO '{tmp}/leak.csv'",
        "SELECT * FROM read_csv('{tmp}/.sql/billing.sql')",
        "ATTACH '{tmp}/other.duckdb' AS other",
        "SET enable_external_access = true",
        "DELETE FROM chunks",
    ],
    ids=["copy", "read-csv", "attach", "set", "delete"],
)
def test_sql_is_locked_down(topics_server, tmp_path, statement):
    with pytest.raises(ToolError):
        asyncio.run(
            topics_server.call_tool(
                "sql", {"statement": statement.format(tmp=tmp_path)}
            )
        )
    assert not (tmp_path / "leak.csv").exists()
    assert not (tmp_path / "other.duckdb").exists()


def test_the_lockdown_does_not_reach_the_other_tools(topics_server):
    _json(topics_server, "sql", {"statement": "topics"})
    assert _json(topics_server, "search", {"query": "invoice"})
    assert _report(topics_server)["chunks"] > 0


def test_sql_waits_for_a_writer_of_the_same_process(topics_settings, tmp_path):
    server = build_server(topics_settings, sql_folder=tmp_path / ".sql")
    writer = duckdb.connect(topics_settings.db_path)
    timer = threading.Timer(0.3, writer.close)
    timer.start()
    try:
        answer = _json(server, "sql", {"statement": "SELECT count(*) AS n FROM chunks"})
    finally:
        timer.join()
    assert answer["rows"][0]["n"] > 0


def test_report_counts_documents_topics_and_subjects(topics_server):
    report = _report(topics_server)
    assert report["documents"] == 2
    assert report["topics"] == 1
    assert report["subjects"] == 0


def test_the_instructions_point_to_schema_and_sql(topics_server):
    assert "`schema`" in topics_server.instructions
    assert "`sql`" in topics_server.instructions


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
