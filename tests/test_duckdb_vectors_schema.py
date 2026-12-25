"""The versions that a database file records, and what a newer one does."""

import os

import duckdb
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from typer.testing import CliRunner

from duckdb_vectors import NewerSchemaError, Settings, schema, statements
from duckdb_vectors.cli import app, main
from duckdb_vectors.mcp_server import open_catalog
from duckdb_vectors.store import VectorStore

NEWER = str(schema.SCHEMA_VERSION + 1)


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "kb.duckdb")
    with VectorStore(db_path=path, backend="hashing") as store:
        store.add_texts(ids=["a"], texts=["alpha text"], locator="memory://a")
    return path


def _execute(db_path, sql, *args):
    with duckdb.connect(db_path) as con:
        return con.execute(sql, *args).fetchall()


def _recorded(db_path):
    rows = _execute(
        db_path, "SELECT value FROM index_state WHERE key = ?", [schema.SCHEMA_KEY]
    )
    return rows[0][0] if rows else None


def _mark(db_path, version):
    _execute(
        db_path,
        "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
        [schema.SCHEMA_KEY, version],
    )


def _open(db_path):
    return VectorStore(db_path=db_path, backend="hashing")


def test_a_new_file_records_its_schema_version(db_path):
    assert _recorded(db_path) == str(schema.SCHEMA_VERSION)


@pytest.mark.parametrize("older", [None, "1"])
def test_opening_an_older_file_records_the_version(db_path, older):
    _execute(db_path, "DELETE FROM index_state WHERE key = ?", [schema.SCHEMA_KEY])
    if older:
        _mark(db_path, older)
    with _open(db_path) as store:
        assert store.count() == 1
    assert _recorded(db_path) == str(schema.SCHEMA_VERSION)


@pytest.mark.parametrize("version", [NEWER, "3.1", "next"])
def test_a_newer_file_is_refused_and_left_as_it_is(db_path, version):
    _mark(db_path, version)
    _execute(db_path, "DROP INDEX idx_chunks_etag")
    store = _open(db_path)
    for _ in range(2):  # the refusal does not leave a half-open store
        with pytest.raises(NewerSchemaError, match="newer release"):
            store.query("alpha")
    with pytest.raises(NewerSchemaError):
        store.add_texts(ids=["b"], texts=["beta"], locator="memory://b")
    store.close()
    assert _recorded(db_path) == version
    indexes = _execute(db_path, "SELECT index_name FROM duckdb_indexes()")
    assert ("idx_chunks_etag",) not in indexes


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a file mode that the process obeys",
)
def test_a_read_only_file_is_checked_too(db_path):
    _execute(db_path, "DELETE FROM index_state WHERE key = ?", [schema.SCHEMA_KEY])
    os.chmod(db_path, 0o444)
    with _open(db_path) as store:  # no version: the columns are current
        assert store.read_only and store.query("alpha")
    os.chmod(db_path, 0o644)
    _mark(db_path, NEWER)
    os.chmod(db_path, 0o444)
    with _open(db_path) as store, pytest.raises(NewerSchemaError):
        store.query("alpha")


def test_the_sql_reader_refuses_a_newer_file(db_path):
    _mark(db_path, NEWER)
    with pytest.raises(NewerSchemaError):
        statements.connect(db_path)
    _execute(db_path, "SELECT 1")  # the refused connection is closed


def test_the_command_line_says_what_to_do(db_path, monkeypatch, capsys):
    _mark(db_path, NEWER)
    command = ["duckdb-vectors", "search", "alpha", "--database", db_path]
    monkeypatch.setattr("sys.argv", [*command, "--embeddings", "hashing"])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 1
    assert "upgrade duckdb-vectors" in capsys.readouterr().err


def test_the_mcp_tools_tell_the_agent(db_path):
    _mark(db_path, NEWER)
    settings = Settings(db_path=db_path, embeddings="hashing")
    with pytest.raises(ToolError, match="newer release"):
        with open_catalog(settings):
            pass


def test_doctor_reports_a_newer_file(db_path):
    _mark(db_path, NEWER)
    result = CliRunner().invoke(
        app, ["doctor", "--database", db_path, "--embeddings", "hashing"]
    )
    assert result.exit_code == 1
    assert "newer release" in " ".join(result.output.split())


def _storage(db_path):
    sql = "SELECT tags['storage_version'] FROM duckdb_databases() WHERE NOT internal"
    return _execute(db_path, sql)[0][0]


def test_a_new_file_has_the_fixed_storage_version(tmp_path, monkeypatch):
    # An earlier version than the default of DuckDB tells that ours is applied.
    monkeypatch.setattr(schema, "STORAGE_VERSION", "v1.5.0")
    path = str(tmp_path / "new" / "kb.duckdb")
    for name in ("a", "b"):  # writing again does not change it
        with _open(path) as store:
            store.add_texts(ids=[name], texts=[name], locator=f"memory://{name}")
    assert _storage(path).startswith("v1.5.0")


def test_the_storage_version_is_the_one_the_readers_know(db_path):
    assert schema.STORAGE_VERSION == "v2.0.0"
    assert _storage(db_path).startswith("v2.0.0")


def test_an_existing_file_keeps_its_storage_version(tmp_path):
    path = str(tmp_path / "it's.duckdb")
    with duckdb.connect(path, config={"storage_compatibility_version": "v1.5.0"}):
        pass
    with _open(path) as store:
        store.add_texts(ids=["a"], texts=["alpha"], locator="memory://a")
        assert store.query("alpha")
    assert _storage(path).startswith("v1.5.0")


def test_a_path_with_a_quote_can_be_created(tmp_path):
    path = str(tmp_path / "it's.duckdb")
    with _open(path) as store:
        assert store.count() == 0
    assert _recorded(path) == str(schema.SCHEMA_VERSION)


def test_another_connection_may_stay_open_beside_a_store(db_path):
    """The storage version is no connection option, which DuckDB would refuse."""
    with _open(db_path) as store:
        assert store.count() == 1
        with duckdb.connect(db_path) as beside:
            assert beside.execute("SELECT count(*) FROM chunks").fetchone() == (1,)
