"""Tests for the ``doctor`` command: probes, table, JSON and exit codes."""

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore

runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})

MANIFEST = (
    "pages: pages\n"
    "database: vectors.duckdb\n"
    "work: .duckdb-vectors\n"
    "embeddings:\n"
    "  model: hashing\n"
)


def write_manifest(folder: Path, text: str = MANIFEST) -> Path:
    """Write ``.duckdb-vectors.yaml`` in ``folder`` and return the folder."""
    (folder / "pages").mkdir(exist_ok=True)
    (folder / ".duckdb-vectors.yaml").write_text(text, encoding="utf-8")
    return folder


def findings(output: str) -> list[dict]:
    """The findings of a ``--output json`` run."""
    return json.loads(output)


def test_doctor_reports_a_healthy_knowledge_base(kb, tmp_path):
    pages = tmp_path / "pages"
    shutil.copytree(kb, pages)
    write_manifest(tmp_path)
    indexed = runner.invoke(app, ["--manifest", str(tmp_path), "index"])
    assert indexed.exit_code == 0, indexed.output

    result = runner.invoke(
        app, ["--manifest", str(tmp_path), "doctor", "--output", "json"]
    )

    assert result.exit_code == 0, result.output
    statuses = [finding["status"] for finding in findings(result.output)]
    assert "fail" not in statuses


def test_doctor_prints_the_table_by_default(kb, tmp_path):
    pages = tmp_path / "pages"
    shutil.copytree(kb, pages)
    write_manifest(tmp_path)

    result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])

    assert result.exit_code == 0, result.output
    header = result.output.splitlines()[0]
    assert [column for column in ("check", "status", "detail", "fix")] == header.split()


def test_doctor_does_not_create_a_missing_database(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_manifest(tmp_path)

    result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])
    payload = runner.invoke(
        app, ["--manifest", str(tmp_path), "doctor", "--output", "json"]
    )

    assert result.exit_code == 0, result.output
    assert not (tmp_path / "vectors.duckdb").exists()
    database = next(
        finding
        for finding in findings(payload.output)
        if finding["check"] == "database"
    )
    assert database["status"] == "warn"


def test_doctor_warns_on_a_locked_database(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_manifest(tmp_path)
    store = VectorStore(
        settings=Settings(db_path=str(tmp_path / "vectors.duckdb"), backend="hashing")
    )
    try:
        store.count()
        result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])
    finally:
        store.close()

    assert result.exit_code == 0, result.output
    assert "locked" in result.output.lower()


def test_doctor_fails_on_an_embedder_dimension_mismatch(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_manifest(tmp_path)
    (tmp_path / "pages" / "intro.md").write_text("# Title\n\nSome text.\n")
    store = VectorStore(
        settings=Settings(db_path=str(tmp_path / "vectors.duckdb"), backend="hashing:8")
    )
    try:
        index_folder(store, tmp_path / "pages")
    finally:
        store.close()

    result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])

    assert result.exit_code == 1, result.output
    assert "dimension" in result.output.lower()


def test_doctor_fails_on_another_model_of_the_same_width(tmp_path, monkeypatch):
    from duckdb_vectors.provenance import EMBEDDING_MODEL_KEY, EmbeddingRecord

    monkeypatch.chdir(tmp_path)
    write_manifest(tmp_path)
    (tmp_path / "pages" / "intro.md").write_text("# Title\n\nSome text.\n")
    settings = Settings(db_path=str(tmp_path / "vectors.duckdb"), backend="hashing")
    with VectorStore(settings=settings) as store:
        index_folder(store, tmp_path / "pages")
        record = EmbeddingRecord(model="fastembed:other", dimensions=384)
        store.write_state(EMBEDDING_MODEL_KEY, record.model_dump_json())

    result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])

    assert result.exit_code == 1, result.output
    assert "local:other" in result.output


def test_doctor_fails_on_a_missing_model_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    models = tmp_path / "models"
    models.mkdir()
    write_manifest(
        tmp_path,
        "pages: pages\n"
        "database: vectors.duckdb\n"
        "work: .duckdb-vectors\n"
        "embeddings:\n"
        "  model: local:BAAI/bge-small-en-v1.5\n"
        f"  models_folder: {models}\n"
        "  offline: true\n",
    )

    result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])

    assert result.exit_code == 1, result.output
    assert "model" in result.output.lower()


def test_doctor_fails_on_an_unreadable_manifest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".duckdb-vectors.yaml").write_text("pages: [unclosed\n")

    result = runner.invoke(app, ["--manifest", str(tmp_path), "doctor"])

    assert result.exit_code == 1, result.output
    assert "manifest" in result.output.lower()


def test_doctor_json_findings_carry_the_contract(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_manifest(tmp_path)

    result = runner.invoke(
        app, ["--manifest", str(tmp_path), "doctor", "--output", "json"]
    )

    assert result.exit_code == 0, result.output
    payload = findings(result.output)
    assert payload
    for finding in payload:
        assert set(finding) == {"check", "status", "detail", "fix"}
        assert finding["status"] in {"ok", "warn", "fail"}
        assert finding["fix"] is None or isinstance(finding["fix"], str)
