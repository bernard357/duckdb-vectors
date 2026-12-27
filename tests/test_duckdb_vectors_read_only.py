"""A database file that cannot be written: search works, writes are refused."""

import asyncio
import json
import os

import duckdb
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from typer.testing import CliRunner

from duckdb_vectors import ReadOnlyDatabaseError
from duckdb_vectors import store as store_module
from duckdb_vectors.cli import app, main
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import IndexJob, index_folder, write_index_job
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore
from duckdb_vectors.views import VIEWS_KEY

pytestmark = [
    pytest.mark.skipif(
        os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
        reason="the permission bits do not bind this user",
    ),
]


@pytest.fixture
def docs(tmp_path):
    folder = tmp_path / "docs"
    (folder / "sub").mkdir(parents=True)
    (folder / "a.md").write_text("# A\n\nAlpha text.\n", encoding="utf-8")
    (folder / "sub" / "b.md").write_text(
        "---\nkind: runbook\n---\n# B\n\nError E4711.\n", encoding="utf-8"
    )
    return folder


def build(tmp_path, docs, edit=None):
    """Index ``docs``, apply ``edit`` to the file, then remove write access."""
    folder = tmp_path / "baked"
    folder.mkdir()
    path = folder / "kb.duckdb"
    with VectorStore(db_path=str(path), backend="hashing") as store:
        index_folder(store, docs, recursive=True)
        if edit is not None:
            edit(store)
    path.chmod(0o444)
    folder.chmod(0o555)
    return path


@pytest.fixture
def baked(tmp_path, docs):
    path = build(tmp_path, docs)
    yield str(path)
    path.parent.chmod(0o755)


@pytest.fixture
def release(tmp_path):
    yield
    if (tmp_path / "baked").exists():
        (tmp_path / "baked").chmod(0o755)


def test_a_search_uses_both_signals(baked):
    before = os.stat(baked).st_mtime_ns
    with VectorStore(db_path=baked, backend="hashing") as store:
        hit = store.query("E4711", top_k=1)[0]
        assert store.read_only
        assert hit.chunk.locator == "file://sub/b.md"
        assert hit.text_rank == 1
        assert store.query("error", filter={"kind": "runbook"})
        assert store.get_document("sub/b.md").text
    assert os.stat(baked).st_mtime_ns == before


def test_a_writable_file_in_a_read_only_folder_is_read_only(baked):
    """DuckDB commits through a log file that it creates next to the database."""
    os.chmod(baked, 0o644)
    with VectorStore(db_path=baked, backend="hashing") as store:
        assert store.read_only
        assert store.query("E4711")
        with pytest.raises(ReadOnlyDatabaseError):
            store.write_state("k", "v")


def test_a_writable_file_is_not_read_only(tmp_path):
    with VectorStore(db_path=str(tmp_path / "w.duckdb"), backend="hashing") as store:
        assert not store.read_only


@pytest.mark.parametrize(
    "write",
    [
        lambda store, docs: store.add_texts(["x"], ["x"], locator="memory://x"),
        lambda store, docs: store.delete_vectors(["a.md:0"]),
        lambda store, docs: store.merge_metadata({"a.md:0": {"k": "v"}}),
        lambda store, docs: store.write_state("k", "v"),
        lambda store, docs: index_folder(store, docs),
    ],
)
def test_a_write_is_refused_by_name(baked, docs, write):
    with VectorStore(db_path=baked, backend="hashing") as store:
        with pytest.raises(ReadOnlyDatabaseError, match="kb.duckdb"):
            write(store, docs)


def test_status_and_search_commands_work(baked):
    base = ["--database", baked, "--embeddings", "hashing"]
    status = CliRunner().invoke(app, ["status", *base])
    assert status.exit_code == 0, status.output
    assert json.loads(status.stdout)["database"]["chunks"] == 2
    search = CliRunner().invoke(app, ["search", "E4711", *base])
    assert search.exit_code == 0, search.output
    assert json.loads(search.stdout)[0]["chunk"]["locator"] == "file://sub/b.md"


def test_the_index_command_fails_without_a_traceback(baked, docs, monkeypatch, capsys):
    argv = ["dv", "index", str(docs), "--database", baked, "--embeddings", "hashing"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        main()
    assert stop.value.code == 1
    assert "read-only" in capsys.readouterr().err


def call(server, name, arguments=None):
    return asyncio.run(server.call_tool(name, arguments or {}))


def test_the_mcp_read_tools_work(baked):
    server = build_server(Settings(db_path=baked, backend="hashing"))
    hits = call(server, "search", {"query": "E4711"}).structured_content["result"]
    assert hits[0]["locator"] == "file://sub/b.md"
    for name, arguments in (
        ("describe_database", {}),
        ("describe_attributes", {"names": ["kind"]}),
        ("list_values", {"attribute": "kind"}),
        ("count_documents", {}),
        ("list_documents", {}),
        ("describe_documents", {"locators": ["file://sub/b.md"]}),
        ("list_chunks", {"filters": {"kind": {"eq": "runbook"}}}),
        ("list_concepts", {}),
        ("describe_clusters", {}),
        ("cluster_documents", {"dry_run": True}),
        ("read_document", {"reference": "sub/b.md"}),
    ):
        call(server, name, arguments)


def test_the_mcp_cluster_tool_says_why_it_cannot_write(baked):
    server = build_server(Settings(db_path=baked, backend="hashing"))
    with pytest.raises(ToolError, match="read-only"):
        call(server, "cluster_documents")


@pytest.mark.parametrize(
    "name,arguments,message",
    [
        ("search", {"query": "x"}, "holds no index"),
        ("read_document", {"reference": "a.md"}, "no index yet"),
        ("list_documents", {}, "no index yet"),
    ],
)
def test_the_mcp_tools_explain_a_file_they_cannot_update(
    tmp_path, name, arguments, message
):
    path = tmp_path / "other.duckdb"
    duckdb.connect(str(path)).close()
    path.chmod(0o444)
    server = build_server(Settings(db_path=str(path), backend="hashing"))
    with pytest.raises(ToolError, match=message):
        call(server, name, arguments)


def test_a_dead_job_is_reported_without_being_rewritten(tmp_path, docs, release):
    path = build(
        tmp_path,
        docs,
        lambda store: write_index_job(store, IndexJob(run_id="gone")),
    )
    server = build_server(Settings(db_path=str(path), backend="hashing"))
    answer = call(server, "describe_database").structured_content
    assert answer["indexing"]["last_job"]["status"] == "interrupted"


def test_older_views_are_replaced_for_the_connection(tmp_path, docs, release):
    def older(store):
        store._con.execute("DROP VIEW kb_projection")
        store.write_state(VIEWS_KEY, "1")

    path = build(tmp_path, docs, older)
    with VectorStore(db_path=str(path), backend="hashing") as store:
        assert store._con.execute("SELECT count(*) FROM kb_projection").fetchone()


def test_a_stale_keyword_index_is_an_error_not_a_weaker_search(tmp_path, docs, release):
    def interrupted(store):
        store._mark_stale()
        store.release()

    path = build(tmp_path, docs, interrupted)
    with VectorStore(db_path=str(path), backend="hashing") as store:
        with pytest.raises(ReadOnlyDatabaseError, match="keyword index"):
            store.query("alpha")
        assert store.query("alpha", hybrid=False)


def test_a_keyword_index_without_digits_still_answers(tmp_path, docs, release):
    def former(store):
        store._con.execute(
            "PRAGMA create_fts_index('chunks', 'chunk_id', 'text', 'title', "
            "stemmer = 'none', stopwords = 'none', overwrite = 1)"
        )

    path = build(tmp_path, docs, former)
    with VectorStore(db_path=str(path), backend="hashing") as store:
        assert store._keyword_tokens_changed()
        assert any(hit.text_rank for hit in store.query("alpha"))


def test_an_older_schema_asks_for_one_writable_open(tmp_path):
    path = tmp_path / "old.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE chunks (chunk_id TEXT, source TEXT)")
    con.close()
    path.chmod(0o444)
    store = VectorStore(db_path=str(path), backend="hashing")
    with pytest.raises(ReadOnlyDatabaseError, match="older release"):
        store.count()
    store.close()


def test_a_file_that_is_no_index_says_so(tmp_path):
    path = tmp_path / "other.duckdb"
    duckdb.connect(str(path)).close()
    path.chmod(0o444)
    store = VectorStore(db_path=str(path), backend="hashing")
    with pytest.raises(ReadOnlyDatabaseError, match="holds no index"):
        store.count()
    store.close()


def test_the_check_reads_the_permission_and_opens_no_file(baked, monkeypatch):
    """Opening the file to probe it would drop DuckDB's lock on POSIX."""
    modes = []
    connect = store_module.extensions.connect

    def spy(path, **kwargs):
        modes.append(kwargs)
        return connect(path, **kwargs)

    monkeypatch.setattr(store_module.extensions, "connect", spy)
    with VectorStore(db_path=baked, backend="hashing") as store:
        store.count()
    assert modes == [{"read_only": True}]
