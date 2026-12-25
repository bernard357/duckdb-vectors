"""SQL statements: the reference set, the .sql folder and read-only runs."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import pytest

from duckdb_vectors.config import Settings
from duckdb_vectors.manifest import load_manifest
from duckdb_vectors.models import Chunk
from duckdb_vectors.statements import (
    SQL_FOLDER_NAME,
    available,
    checks,
    connect,
    connect_locked,
    copy_references,
    is_name,
    local_folder,
    reference_folder,
    run,
)
from duckdb_vectors.store import DatabaseLockedError, VectorStore, open_when_free

TOPICS = Path(__file__).resolve().parent.parent / "fixtures" / "topics"


def _chunk(chunk_id: str, text: str, **metadata) -> Chunk:
    source = chunk_id.split(":")[0]
    return Chunk(
        chunk_id=chunk_id,
        text=text,
        locator=f"file://{source}",
        metadata={"document": {"title": source, "path": source}, **metadata},
    )


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "kb.duckdb")
    settings = Settings(db_path=path, embeddings="hashing")
    with VectorStore(settings=settings) as store:
        store.put_vectors(
            [
                _chunk("a.md:0", "Roll back a release.", topics=["releases"]),
                _chunk("a.md:1", "Roll back a release.", topics=["releases"]),
                _chunk("b.md:0", "Tag", skos={"subject": ["ex:Tag"]}),
            ]
        )
    return path


def test_the_reference_statements_are_found():
    folder = reference_folder()
    assert folder is not None
    names = set(available(None))
    assert {"documents", "check-empty-chunks", "check-duplicate-chunks"} <= names


def test_every_reference_statement_has_a_description_and_runs(db_path):
    con = connect(db_path)
    try:
        for statement in available(None).values():
            assert statement.description, statement.name
            run(con, statement.text)
    finally:
        con.close()


def test_the_reference_checks_find_what_they_say(db_path):
    con = connect(db_path)
    try:
        found = {s.name: len(run(con, s.text).rows) for s in checks(None) if s.check}
    finally:
        con.close()
    assert found["check-empty-chunks"] == 1
    assert found["check-duplicate-chunks"] == 2
    assert found["check-chunks-without-topics"] == 1
    assert found["check-dominant-topics"] == 1
    assert found["check-subjects-without-labels"] == 1
    assert found["check-oversized-chunks"] == 0


def test_a_local_statement_replaces_the_reference_one(tmp_path):
    local = tmp_path / ".sql"
    local.mkdir()
    (local / "documents.sql").write_text("-- Mine.\nSELECT 1;\n", encoding="utf-8")
    statement = available(local)["documents"]
    assert statement.origin == "local"
    assert statement.description == "Mine."


def test_a_sql_folder_decides_which_checks_run(tmp_path):
    local = tmp_path / ".sql"
    local.mkdir()
    (local / "check-mine.sql").write_text("SELECT 1 WHERE false;\n")
    (local / "report.sql").write_text("SELECT 1;\n")
    assert [s.name for s in checks(local)] == ["check-mine"]
    assert all(s.origin == "reference" for s in checks(tmp_path / "missing"))


def test_a_name_is_told_apart_from_sql():
    assert is_name("check-empty-chunks")
    assert is_name("documents")
    assert not is_name("SELECT 1")
    assert not is_name("pragma version;")


def test_copying_the_references_keeps_local_files(tmp_path):
    target = tmp_path / ".sql"
    target.mkdir()
    (target / "documents.sql").write_text("SELECT 1;\n")
    written = copy_references(target)
    assert (target / "documents.sql").read_text() == "SELECT 1;\n"
    assert target / "documents.sql" not in written
    assert (target / "check-empty-chunks.sql").is_file()
    assert target / "documents.sql" in copy_references(target, force=True)


def test_the_knowledge_base_is_opened_read_only(db_path):
    con = connect(db_path)
    try:
        with pytest.raises(duckdb.Error):
            run(con, "DELETE FROM chunks")
    finally:
        con.close()


def test_a_missing_database_is_refused(tmp_path):
    with pytest.raises(FileNotFoundError):
        connect(str(tmp_path / "nothing.duckdb"))


def test_a_statement_without_result_returns_no_column(db_path):
    con = connect(db_path)
    try:
        assert run(con, "SET threads = 1").rows == []
        assert run(con, "-- only a comment").columns == []
    finally:
        con.close()


def test_the_sql_folder_sits_at_the_root_of_the_pages(tmp_path, monkeypatch):
    manifest = load_manifest(TOPICS / ".duckdb-vectors.yaml")
    assert local_folder(manifest) == manifest.vocabulary_folder / SQL_FOLDER_NAME
    monkeypatch.chdir(tmp_path)
    assert local_folder(None) == tmp_path / SQL_FOLDER_NAME


def test_a_locked_connection_reads_the_views(db_path):
    con = connect_locked(db_path, timeout=1.0)
    try:
        assert run(con, "SELECT count(*) FROM kb_topics").rows == [[2]]
    finally:
        con.close()


def test_a_locked_connection_reaches_no_file(db_path, tmp_path):
    con = connect_locked(db_path, timeout=1.0)
    try:
        with pytest.raises(duckdb.PermissionException):
            run(con, f"COPY (SELECT 1) TO '{tmp_path}/leak.csv'")
        with pytest.raises(duckdb.InvalidInputException):
            run(con, "SET enable_external_access = true")
    finally:
        con.close()
    assert not (tmp_path / "leak.csv").exists()
    # The lockdown dies with the connection.
    writable = duckdb.connect(db_path)
    try:
        assert writable.execute(
            "SELECT current_setting('enable_external_access')"
        ).fetchone() == (True,)
    finally:
        writable.close()


def test_locked_connections_overlap(db_path):
    """DuckDB shares the settings of a file between its connections."""
    first = connect_locked(db_path, timeout=1.0)
    second = connect_locked(db_path, timeout=1.0)
    first.close()
    try:
        assert second.execute("SELECT count(*) FROM kb_documents").fetchone()
        for statement in (
            "SELECT * FROM read_text('/etc/hosts')",
            "SET enable_external_access = true",
            "SET lock_configuration = false",
        ):
            with pytest.raises(duckdb.Error):
                second.execute(statement)
    finally:
        second.close()


def test_threads_open_locked_connections_together(db_path):
    threads = 8
    together = threading.Barrier(threads)

    def read(_: int) -> int:
        together.wait(timeout=10)
        for _ in range(20):
            con = connect_locked(db_path, timeout=5.0)
            try:
                rows = con.execute("SELECT count(*) FROM kb_documents").fetchall()
            finally:
                con.close()
        return rows[0][0]

    with ThreadPoolExecutor(threads) as pool:
        assert len(set(pool.map(read, range(threads)))) == 1


def test_a_locked_connection_waits_for_a_writer(db_path):
    writer = duckdb.connect(db_path)
    timer = threading.Timer(0.3, writer.close)
    timer.start()
    try:
        con = connect_locked(db_path, timeout=5.0)
        con.close()
    finally:
        timer.join()


@pytest.mark.slow
def test_a_writer_gets_its_turn_among_constant_readers(db_path):
    """Clients that poll the MCP server keep the file open read-only nearly all
    the time: a writer of the same process, such as the background indexing
    job, must not wait for a gap that never comes."""
    done = threading.Event()
    opened = threading.Barrier(5)

    def poll():
        first = True
        while not done.is_set():
            con = connect_locked(db_path, timeout=10.0)
            try:
                if first:
                    opened.wait(timeout=10)
                    first = False
                time.sleep(0.05)
            finally:
                con.close()

    with ThreadPoolExecutor(4) as pool:
        readers = [pool.submit(poll) for _ in range(4)]
        try:
            opened.wait(timeout=10)
            settings = Settings(db_path=db_path, embeddings="hashing", lock_timeout=3.0)
            for _ in range(3):
                with VectorStore(settings=settings) as store:
                    assert store.count() == 3
        finally:
            done.set()
        for reader in readers:
            reader.result(timeout=15)


def test_a_reader_does_not_wait_for_a_writer_that_gave_up(db_path):
    held = connect_locked(db_path, timeout=5.0)
    try:
        settings = Settings(db_path=db_path, embeddings="hashing", lock_timeout=0.2)
        with pytest.raises(DatabaseLockedError):
            VectorStore(settings=settings).count()
        started = time.monotonic()
        connect_locked(db_path, timeout=5.0).close()
        assert time.monotonic() - started < 1.0
    finally:
        held.close()


def test_a_writer_that_waits_for_another_process_holds_no_reader_back(db_path):
    """Another process that reads refuses the writers of this one, and not its
    readers."""
    refused = threading.Event()

    def held_elsewhere():
        refused.set()
        raise duckdb.IOException(f'Could not set lock on file "{db_path}"')

    with ThreadPoolExecutor(1) as pool:
        writer = pool.submit(open_when_free, held_elsewhere, db_path, 1.5)
        assert refused.wait(timeout=5)
        time.sleep(0.1)
        connect_locked(db_path, timeout=5.0).close()
        assert not writer.done()
        with pytest.raises(DatabaseLockedError):
            writer.result(timeout=10)


def test_a_locked_connection_gives_up_after_the_timeout(db_path):
    writer = duckdb.connect(db_path)
    try:
        with pytest.raises(DatabaseLockedError):
            connect_locked(db_path, timeout=0.2)
    finally:
        writer.close()
