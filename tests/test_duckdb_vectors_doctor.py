"""Tests for the ``doctor`` command: probes, table, JSON and exit codes."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from development.memory_testing import (
    memory_base,
    new_note,
    stored,
    write_note,
)
from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.notes import NoteLinks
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


# The memory of notes (#176)


def memory_checks(root: Path) -> dict[str, dict]:
    result = runner.invoke(app, ["--manifest", str(root), "doctor", "--output", "json"])
    assert result.exit_code == 0, result.output
    return {finding["check"]: finding for finding in findings(result.output)}


def test_doctor_says_nothing_of_a_memory_that_is_not_configured(tmp_path):
    write_manifest(tmp_path)
    assert not {"memory", "memory_history"} & set(memory_checks(tmp_path))


@pytest.mark.requirement("176-agentic-memory", "FR-024")
def test_doctor_warns_when_agents_write_without_version_control(tmp_path):
    memory_base(tmp_path)
    checks = memory_checks(tmp_path)
    assert checks["memory"]["status"] == "ok"
    assert checks["memory_history"]["status"] == "warn"
    assert "git init" in checks["memory_history"]["fix"]
    (tmp_path / ".git").mkdir()
    assert memory_checks(tmp_path)["memory_history"]["status"] == "ok"
    memory_base(tmp_path, write=False)
    assert "memory_history" not in memory_checks(tmp_path)


@pytest.mark.requirement("176-agentic-memory", "FR-032")
def test_doctor_names_the_notes_to_repair(tmp_path):
    memory = Path(memory_base(tmp_path).pages) / "memory"
    links = NoteLinks(supersedes=["old"], related=["lost"])
    write_note(memory, stored(new_note(), id="old"))
    write_note(memory, stored(new_note(links=links), id="new"))
    write_note(memory / "copy", stored(new_note(), id="old"))
    (memory / "README.md").write_text("# Memory\n")
    checks = memory_checks(tmp_path)
    detail = checks["memory"]["detail"]
    assert checks["memory"]["status"] == "warn"
    assert "memory/README.md is not a note" in detail
    assert "the id old is in memory/copy/old.md and memory/old.md" in detail
    assert "old is active, and new supersedes it" in detail
    assert "links to lost, not found" in detail


def test_notes_are_not_pages_to_annotate(tmp_path):
    manifest = memory_base(tmp_path)
    path = write_note(Path(manifest.pages) / "memory", stored(new_note()))
    before = path.read_bytes(), sidematter_path(path).read_bytes()
    assert memory_checks(tmp_path)["annotations"]["detail"].startswith("2 pages")
    options = ["--manifest", str(tmp_path), "annotate", "--model", "fake"]
    result = runner.invoke(app, options)
    assert result.exit_code == 0, result.output
    assert memory_checks(tmp_path)["annotations"]["status"] == "ok"
    assert (path.read_bytes(), sidematter_path(path).read_bytes()) == before
