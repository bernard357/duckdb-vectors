"""Tests of document clustering: ``src/duckdb_vectors/clustering.py``."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.clustering import (
    NOISE,
    ClusteringError,
    invalidate,
    run,
    state_of,
)
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.store import VectorStore

FIXTURE = Path(__file__).parent.parent / "fixtures" / "clusters" / "pages"

GROUPS = {
    "a1": "alpha beta gamma",
    "a2": "alpha beta gamma delta",
    "a3": "alpha beta gamma epsilon",
    "b1": "zeta eta theta",
    "b2": "zeta eta theta iota",
    "b3": "zeta eta theta kappa",
}


@pytest.fixture
def store(tmp_path):
    """A hashing-embedder store, empty unless a test adds documents."""
    settings = Settings(db_path=str(tmp_path / "clusters.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    yield store
    store.close()


def add(store, documents: dict[str, str], metadata: dict[str, dict] | None = None):
    """Add one single-chunk document per entry, with ``source`` in metadata."""
    extra = metadata or {}
    store.add_texts(
        [f"{source}#0" for source in documents],
        list(documents.values()),
        metadatas=[
            {"locator": f"file://{source}", **extra.get(source, {})}
            for source in documents
        ],
    )


def stored(store, source: str) -> tuple:
    return store._con.execute(
        "SELECT json_extract_string(metadata, '$.cluster'), "
        "json_extract_string(metadata, '$.cluster_label') "
        "FROM chunks WHERE locator = ?",
        [f"file://{source}"],
    ).fetchone()


def test_similar_documents_form_one_group_each(store):
    add(store, GROUPS)
    report = run(store)
    assert sorted(group.documents for group in report.clusters) == [3, 3]
    assert report.noise_documents == 0
    assert {group.label for group in report.clusters} == {
        "alpha, beta, gamma",
        "eta, theta, zeta",
    }
    assert all(group.id.startswith("c-") for group in report.clusters)
    assert all(local_path(group.medoid) in GROUPS for group in report.clusters)


def test_versions_of_one_document_form_one_group(store):
    add(
        store,
        {
            "release-notes-v1.md": "release notes version stable one",
            "release-notes-v2.md": "release notes version stable two",
            "release-notes-v3.md": "release notes version stable three",
        },
    )
    report = run(store)
    assert len(report.clusters) == 1
    assert report.clusters[0].documents == 3
    assert store._con.execute(
        "SELECT count(*) FROM chunks WHERE "
        "json_extract_string(metadata, '$.cluster') = ?",
        [report.clusters[0].id],
    ).fetchone() == (3,)


def test_a_second_run_is_identical(store):
    add(store, GROUPS)
    first = run(store)
    before = store._con.execute(
        "SELECT chunk_id, metadata FROM chunks ORDER BY chunk_id"
    ).fetchall()
    second = run(store)
    after = store._con.execute(
        "SELECT chunk_id, metadata FROM chunks ORDER BY chunk_id"
    ).fetchall()
    assert first.clusters == second.clusters
    assert first.skipped == second.skipped == []
    assert before == after


def test_a_small_group_is_noise(store):
    add(store, {**GROUPS, "x1": "omega"})
    report = run(store)
    assert report.noise_documents == 1
    assert report.noise_chunks == 1
    assert stored(store, "x1") == (NOISE, None)


def test_empty_index(store):
    report = run(store)
    assert report.documents == 0
    assert report.chunks == 0
    assert report.clusters == []
    assert report.written is False


def test_one_document_is_noise(store):
    add(store, {"only": "alpha beta"})
    report = run(store)
    assert report.documents == 1
    assert report.noise_documents == 1
    assert report.clusters == []


def test_identical_documents_form_one_group(store):
    add(store, {f"d{index}": "alpha beta gamma" for index in range(5)})
    report = run(store)
    assert len(report.clusters) == 1
    assert report.clusters[0].documents == 5


def test_a_high_threshold_merges_everything(store):
    add(store, GROUPS)
    report = run(store, threshold=2.0, min_size=1)
    assert len(report.clusters) == 1
    assert report.clusters[0].documents == len(GROUPS)


def test_threshold_one_joins_orthogonal_documents(store):
    add(store, {"a": "alpha beta", "b": "gamma delta"})
    report = run(store, threshold=1.0, min_size=2)
    assert len(report.clusters) == 1
    assert report.clusters[0].documents == 2


def test_threshold_zero_keeps_only_identical_directions(store):
    add(
        store,
        {
            "a1": "alpha beta gamma",
            "a2": "alpha beta gamma",
            "b1": "delta epsilon zeta",
        },
    )
    report = run(store, threshold=0.0, min_size=2)
    assert len(report.clusters) == 1
    assert report.clusters[0].documents == 2
    assert report.noise_documents == 1


def test_invalid_options(store):
    with pytest.raises(ClusteringError):
        run(store, threshold=2.5)
    with pytest.raises(ClusteringError):
        run(store, min_size=0)


def test_a_dry_run_writes_nothing(store):
    add(store, GROUPS)
    report = run(store, dry_run=True)
    assert report.clusters
    assert report.written is False
    assert stored(store, "a1") == (None, None)


def test_a_manual_cluster_is_skipped_unless_forced(store):
    add(
        store,
        {**GROUPS, "m1": "manual document"},
        metadata={"m1": {"cluster": "manual"}},
    )
    report = run(store)
    assert [local_path(value) for value in report.skipped] == ["m1"]
    assert stored(store, "m1") == ("manual", None)
    forced = run(store, force=True)
    assert forced.skipped == []
    assert stored(store, "m1")[0] != "manual"


@pytest.mark.requirement("170-knowledge-loop", "FR-028")
def test_attributes_reach_the_filters_and_the_view(store):
    add(store, GROUPS)
    report = run(store)
    group = report.clusters[0]
    hits = store.query("alpha", filter={"cluster": group.id}, hybrid=False)
    assert {local_path(result.chunk.locator) for result in hits} == {
        source for source in GROUPS if stored(store, source)[0] == group.id
    }
    rows = store._con.execute(
        "SELECT cluster, label, documents, chunks FROM kb_clusters"
    ).fetchall()
    assert sum(row[2] for row in rows) == len(GROUPS)
    assert {row[0] for row in rows} == {group.id for group in report.clusters}


def test_the_fixture_groups_versions_and_leaves_the_orphan(store):
    index_folder(store, FIXTURE)
    report = run(store)
    cluster = stored(store, "release-notes-v1.md")[0]
    assert cluster != NOISE
    members = {
        row[0]
        for row in store._con.execute(
            "SELECT DISTINCT locator FROM chunks "
            "WHERE json_extract_string(metadata, '$.cluster') = ?",
            [cluster],
        ).fetchall()
    }
    assert {
        "release-notes-v1.md",
        "release-notes-v2.md",
        "release-notes-v3.md",
    } <= {local_path(value) for value in members}
    assert stored(store, "orphan.md") == (NOISE, None)
    assert "pinned.md" in {local_path(value) for value in report.skipped}
    assert stored(store, "pinned.md") == ("manual", None)
    assert report.documents == 11


def test_the_state_record_round_trips(store):
    add(store, GROUPS)
    report = run(store)
    state = state_of(store)
    assert state.version == 1
    assert state.state == "current"
    assert state.invalidated_at is None
    assert state.parameters.threshold == 0.25
    assert state.parameters.min_size == 3
    assert state.parameters.documents == len(GROUPS)
    assert state.medoids == {group.id: group.medoid for group in report.clusters}
    assert set(state.assignments.values()) == {group.id for group in report.clusters}


def test_a_second_run_replaces_the_parameters(store):
    add(store, GROUPS)
    run(store, threshold=0.25, min_size=3)
    run(store, threshold=0.2, min_size=2)
    state = state_of(store)
    assert state.parameters.threshold == 0.2
    assert state.parameters.min_size == 2


def test_a_legacy_record_reads_as_unknown(store):
    store.write_state(
        "clusters",
        json.dumps(
            {
                "generated_at": "2026-01-01T00:00:00Z",
                "threshold": 0.2,
                "min_size": 2,
                "assignments": {"file://a1": "c-old"},
            }
        ),
    )
    state = state_of(store)
    assert state.state == "unknown"
    assert state.version == 0
    assert state.parameters.threshold == 0.2
    assert state.assignments == {"file://a1": "c-old"}


def test_an_index_invalidates_the_derived_clusters(store):
    index_folder(store, FIXTURE)
    run(store, min_size=2)
    report = index_folder(store, FIXTURE)
    assert report.pinned_clusters == ["manual"]
    state = state_of(store)
    assert state.state == "invalidated"
    assert state.invalidated_at
    assert state.parameters is not None
    values = store._con.execute(
        "SELECT DISTINCT json_extract_string(metadata, '$.cluster') "
        "FROM chunks WHERE json_extract_string(metadata, '$.cluster') IS NOT NULL"
    ).fetchall()
    assert values == [("manual",)]
    attributes = store._con.execute(
        "SELECT DISTINCT path FROM chunk_attributes "
        "WHERE path LIKE '$.cluster%' ORDER BY path"
    ).fetchall()
    assert attributes == [("$.cluster",)]
    stats = store._con.execute(
        "SELECT path FROM kb_attribute_stats WHERE path LIKE '$.cluster%' ORDER BY path"
    ).fetchall()
    assert stats == [("$.cluster",)]


def test_invalidate_is_idempotent(store):
    add(store, GROUPS)
    run(store)
    assert invalidate(store) == []
    first = state_of(store)
    rows = store._con.execute(
        "SELECT chunk_id, metadata FROM chunks ORDER BY chunk_id"
    ).fetchall()
    assert invalidate(store) == []
    second = state_of(store)
    assert second.invalidated_at == first.invalidated_at
    assert (
        store._con.execute(
            "SELECT chunk_id, metadata FROM chunks ORDER BY chunk_id"
        ).fetchall()
        == rows
    )


def test_status_reports_the_clusters_block(tmp_path):
    settings = Settings(db_path=str(tmp_path / "status.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    add(store, GROUPS)
    run(store)
    store.close()
    result = CliRunner().invoke(
        app,
        [
            "status",
            "--database",
            settings.db_path,
            "--embeddings",
            "hashing",
            "--output",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output
    block = json.loads(result.output)["database"]["clusters"]
    assert block["state"] == "current"
    assert block["parameters"]["threshold"] == 0.25
    assert block["groups"]
    assert block["groups"][0]["pinned"] is False


@pytest.mark.requirement("170-knowledge-loop", "FR-028")
def test_the_cli_prints_the_report(tmp_path):
    settings = Settings(db_path=str(tmp_path / "cli.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    add(store, GROUPS)
    store.close()
    result = CliRunner().invoke(
        app,
        [
            "cluster",
            "--database",
            settings.db_path,
            "--embeddings",
            "hashing",
            "--output",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["documents"] == len(GROUPS)
    assert report["written"] is True
    assert report["clusters"]
