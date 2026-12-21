"""duckdb-vectors sql: run SQL, named statements and quality gates."""

import csv
import io
import json

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

runner = CliRunner()


@pytest.fixture
def kb(tmp_path, monkeypatch):
    """A folder with a manifest, its pages and an indexed database."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DUCKDB_VECTORS_MANIFEST", raising=False)
    monkeypatch.delenv("DUCKDB_VECTORS_DATABASE", raising=False)
    pages = tmp_path / "pages"
    pages.mkdir()
    (tmp_path / ".duckdb-vectors.yaml").write_text(
        "version: 1\npages: pages\ndatabase: kb.duckdb\nembeddings:\n"
        "  model: hashing\n",
        encoding="utf-8",
    )
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), embeddings="hashing")
    with VectorStore(settings=settings) as store:
        store.put_vectors(
            [
                Chunk(
                    chunk_id="a.md:0",
                    text="Roll back a release with one command.",
                    locator="file://a.md",
                    metadata={"document": {"title": "A"}, "topics": ["ops"]},
                ),
                Chunk(
                    chunk_id="b.md:0",
                    text="Tag the trunk before a release.",
                    locator="file://b.md",
                    metadata={"document": {"title": "B"}, "topics": ["ops"]},
                ),
            ]
        )
    return tmp_path


def run(*args):
    return runner.invoke(app, ["sql", *args])


def test_a_query_string_prints_a_table(kb):
    result = run("SELECT locator, chunks FROM kb_documents ORDER BY locator")
    assert result.exit_code == 0, result.output
    assert "| locator | chunks |" in result.stdout
    assert "| file://a.md | 1 |" in result.stdout


def test_json_and_csv_formats(kb):
    query = "SELECT topic, count(*) AS n FROM kb_topics GROUP BY topic"
    as_json = run(query, "--format", "json")
    assert json.loads(as_json.stdout) == [{"topic": "ops", "n": 2}]
    as_csv = run(query, "--format", "csv")
    rows = list(csv.reader(io.StringIO(as_csv.stdout)))
    assert rows == [["topic", "n"], ["ops", "2"]]


def test_a_reference_statement_runs_by_name(kb):
    result = run("documents", "--format", "json")
    assert result.exit_code == 0, result.output
    assert {row["locator"] for row in json.loads(result.stdout)} == {
        "file://a.md",
        "file://b.md",
    }


def test_a_local_statement_wins_over_the_reference(kb):
    folder = kb / "pages" / ".sql"
    folder.mkdir()
    (folder / "documents.sql").write_text("-- Mine.\nSELECT 42 AS answer;\n")
    result = run("documents", "--format", "json")
    assert json.loads(result.stdout) == [{"answer": 42}]


def test_an_unknown_name_lists_what_exists(kb):
    result = run("nothing-here")
    assert result.exit_code == 2
    assert "check-empty-chunks" in result.output


def test_a_sql_error_exits_2(kb):
    result = run("SELECT * FROM no_such_table")
    assert result.exit_code == 2
    assert "no_such_table" in result.output


def test_list_shows_origin_and_description(kb):
    result = run("--list", "--format", "json")
    listed = {item["name"]: item for item in json.loads(result.stdout)}
    assert listed["documents"]["origin"] == "reference"
    assert listed["check-empty-chunks"]["check"] is True
    assert listed["documents"]["description"]


def test_check_passes_and_fails_by_exit_code(kb):
    folder = kb / "pages" / ".sql"
    folder.mkdir()
    (folder / "check-pass.sql").write_text("-- Never.\nSELECT 1 WHERE false;\n")
    assert run("--check").exit_code == 0
    (folder / "check-fail.sql").write_text(
        "-- Every document.\nSELECT locator FROM kb_documents;\n"
    )
    result = run("--check", "--format", "json")
    assert result.exit_code == 1
    report = {item["name"]: item for item in json.loads(result.stdout)}
    assert report["check-pass"]["passed"] is True
    assert report["check-fail"]["findings"] == 2
    assert "FAIL check-fail" in result.stderr


def test_check_runs_the_reference_gates_without_a_folder(kb):
    result = run("--check", "--format", "json")
    names = {item["name"] for item in json.loads(result.stdout)}
    assert "check-empty-chunks" in names
    # Both chunks carry the only topic.
    assert result.exit_code == 1


def test_check_of_one_named_statement(kb):
    result = run("check-empty-chunks", "--check")
    assert result.exit_code == 0, result.output


def test_init_copies_the_references_into_the_pages(kb):
    result = run("--init")
    assert result.exit_code == 0, result.output
    assert (kb / "pages" / ".sql" / "check-empty-chunks.sql").is_file()


def test_the_database_is_never_changed(kb):
    result = run("DELETE FROM chunks")
    assert result.exit_code == 2
    counted = run("SELECT count(*) AS n FROM chunks", "--format", "json")
    counted = json.loads(counted.stdout)
    assert counted == [{"n": 2}]


def test_a_missing_database_exits_2(kb):
    result = run("SELECT 1", "--database", str(kb / "missing.duckdb"))
    assert result.exit_code == 2
    assert "no such database" in result.output
