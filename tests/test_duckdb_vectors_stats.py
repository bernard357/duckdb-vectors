"""Tests for indexing-time attribute statistics and vocabulary (issue #129)."""

import json
from pathlib import Path

import pytest

from duckdb_vectors.attribute_stats import ATTRIBUTES_TABLE, VOCABULARY_TABLE
from duckdb_vectors.catalog import list_concepts
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore

PAGES = Path(__file__).parent.parent / "fixtures" / "typed-metadata" / "pages"


@pytest.fixture
def typed_settings(tmp_path) -> Settings:
    settings = Settings(db_path=str(tmp_path / "typed.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    try:
        index_folder(store, PAGES)
    finally:
        store.close()
    return settings


def _attributes(settings) -> dict:
    store = VectorStore(settings=settings)
    try:
        rows = store._con.execute(f"SELECT * FROM {ATTRIBUTES_TABLE}").fetchall()
    finally:
        store.close()
    return {row[0]: row for row in rows}


def test_attribute_stats_are_generated_at_index_time(typed_settings):
    attributes = _attributes(typed_settings)
    assert "$.audience" in attributes
    assert "$.topics[*]" in attributes
    assert "$.priority" in attributes
    audience = attributes["$.audience"]
    assert audience[2] == "string"
    assert audience[4] > 0
    assert json.loads(audience[9])[0]["value"] in {"staff", "public"}


def test_array_and_number_attributes_have_distinct_shapes(typed_settings):
    attributes = _attributes(typed_settings)
    topics = attributes["$.topics[*]"]
    assert topics[1] == "array"
    assert "all" in json.loads(topics[8])
    priority = attributes["$.priority"]
    assert priority[2] == "number"
    assert {"min", "median", "max"} <= set(json.loads(priority[10]))
    assert "gte" in json.loads(priority[8])


def test_example_filter_is_valid(typed_settings):
    attributes = _attributes(typed_settings)
    example = json.loads(attributes["$.audience"][12])
    assert example == {"audience": {"eq": "staff"}}


def test_delete_removes_derived_attribute_rows(typed_settings):
    store = VectorStore(settings=typed_settings)
    try:
        chunk_id = store._con.execute(
            "SELECT chunk_id FROM chunk_attributes "
            "WHERE path = '$.audience' AND value = 'staff' LIMIT 1"
        ).fetchone()[0]
        store.delete_vectors([chunk_id])
        remaining = store._con.execute(
            "SELECT count(*) FROM chunk_attributes WHERE chunk_id = ?", [chunk_id]
        ).fetchone()[0]
    finally:
        store.close()
    assert remaining == 0


def test_rebuild_writes_vocabulary_from_a_scheme(tmp_path):
    pytest.importorskip("rdflib")
    folder = Path(__file__).parent.parent / "fixtures" / "skos"
    scheme_path = next(folder.glob("*.ttl"))
    settings = Settings(
        db_path=str(tmp_path / "vocab.duckdb"),
        backend="hashing",
        skos_scheme=str(scheme_path),
    )
    store = VectorStore(settings=settings)
    try:
        index_folder(store, folder)
        rows = store._con.execute(f"SELECT * FROM {VOCABULARY_TABLE}").fetchall()
    finally:
        store.close()
    assert rows
    assert rows[0][1]
    assert json.loads(rows[0][6]) == []


@pytest.mark.requirement("170-mcp-data-surface", "FR-018")
def test_a_scheme_with_a_cycle_is_indexed_with_its_findings(tmp_path):
    pytest.importorskip("rdflib")
    lines = [
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .",
        "@prefix kb: <urn:local:cycle:> .",
        "kb:scheme a skos:ConceptScheme .",
    ]
    for name, parent in (("one", "two"), ("two", "one")):
        lines.append(
            f"kb:{name} a skos:Concept ; skos:inScheme kb:scheme ;\n"
            f'  skos:prefLabel "{name}"@en ; skos:broader kb:{parent} .'
        )
    scheme = tmp_path / "concepts.ttl"
    scheme.write_text("\n".join(lines) + "\n")
    (tmp_path / "a.md").write_text("# A\n\nText.\n")
    settings = Settings(
        db_path=str(tmp_path / "cycle.duckdb"),
        backend="hashing",
        skos_scheme=str(scheme),
    )
    with VectorStore(settings=settings) as store:
        index_folder(store, str(tmp_path))
        answer = list_concepts(store._con, depth=10)
    assert sorted(item["id"] for item in answer["concepts"]) == ["kb:one", "kb:two"]
    assert any("cycle" in item["message"] for item in answer["findings"]), answer
