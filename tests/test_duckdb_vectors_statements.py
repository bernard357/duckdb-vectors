"""SQL statements: the reference set, the .sql folder and read-only runs."""

import duckdb
import pytest

from duckdb_vectors.config import Settings
from duckdb_vectors.models import Chunk
from duckdb_vectors.statements import (
    available,
    checks,
    connect,
    copy_references,
    is_name,
    reference_folder,
    run,
)
from duckdb_vectors.store import VectorStore


def _chunk(chunk_id: str, text: str, **metadata) -> Chunk:
    source = chunk_id.split(":")[0]
    return Chunk(
        chunk_id=chunk_id,
        text=text,
        source=source,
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
