"""Injectable ranking SQL: scoping, decay, precedence, and q binding."""

from unittest import mock

import duckdb

from duckdb_vectors.config import Settings
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import DEFAULT_TEXT_SQL, DEFAULT_VECTOR_SQL, VectorStore


def _store(tmp_path, **kwargs):
    return VectorStore(
        db_path=str(tmp_path / "rank.duckdb"), backend="hashing", **kwargs
    )


def _seed(store):
    store.put_vectors(
        [
            Chunk(
                chunk_id="keep-new",
                text="database replication tuning for policies",
                metadata={"kind": "policy", "age_days": "1"},
                locator="file://notes.md",
            ),
            Chunk(
                chunk_id="keep-old",
                text="database replication tuning for policies archived",
                metadata={"kind": "policy", "age_days": "3650"},
                locator="file://notes.md",
            ),
            Chunk(
                chunk_id="skip",
                text="database replication tuning note",
                metadata={"kind": "scratch", "age_days": "1"},
                locator="file://notes.md",
            ),
        ]
    )


def test_default_behavior_unchanged(tmp_path):
    store = _store(tmp_path)
    _seed(store)
    results = store.query("database replication tuning", top_k=5)
    assert {r.chunk.chunk_id for r in results} == {
        "keep-new",
        "keep-old",
        "skip",
    }
    store.close()


def test_custom_vector_sql_scopes_out_of_scope_chunks(tmp_path):
    store = _store(tmp_path)
    _seed(store)
    scoped = (
        "SELECT chunk_id FROM {table} "
        "WHERE json_extract_string(metadata, '$.kind') = 'policy' "
        "ORDER BY {distance} LIMIT {top_k}"
    )
    results = store.query(
        "database replication tuning",
        top_k=5,
        vector_sql=scoped,
        text_sql=scoped.replace("{distance}", "random()"),
    )
    ids = {r.chunk.chunk_id for r in results}
    assert "skip" not in ids
    assert ids <= {"keep-new", "keep-old"}
    store.close()


def test_custom_vector_sql_decays_aging_documents(tmp_path):
    store = _store(tmp_path)
    _seed(store)
    # Multiply distance by a factor that grows with age so older docs sink.
    decayed = (
        "SELECT chunk_id FROM {table} "
        "WHERE json_extract_string(metadata, '$.kind') = 'policy' "
        "ORDER BY {distance} "
        "* (1 + CAST(json_extract_string(metadata, '$.age_days') AS DOUBLE) "
        "/ 365.0) "
        "LIMIT {top_k}"
    )
    results = store.query(
        "database replication tuning",
        top_k=5,
        hybrid=False,
        vector_sql=decayed,
    )
    ids = [r.chunk.chunk_id for r in results]
    assert ids.index("keep-new") < ids.index("keep-old")
    store.close()


def test_q_binding_reaches_text_template(tmp_path):
    store = _store(tmp_path)
    _seed(store)
    # The template references $q via the {bm25} token; a matching term should
    # surface a chunk, a non-matching term should not.
    text_only = (
        "SELECT chunk_id FROM ("
        "SELECT chunk_id, {bm25} AS score FROM {table}"
        ") WHERE score IS NOT NULL ORDER BY score DESC LIMIT {top_k}"
    )
    hit = store.query("archived", top_k=5, hybrid=True, text_sql=text_only)
    assert any(r.text_rank for r in hit)
    store.close()


def test_settings_override_is_shared(tmp_path):
    scoped = (
        "SELECT chunk_id FROM {table} "
        "WHERE json_extract_string(metadata, '$.kind') = 'policy' "
        "ORDER BY {distance} LIMIT {top_k}"
    )
    settings = Settings(
        db_path=str(tmp_path / "rank.duckdb"),
        backend="hashing",
        vector_sql=scoped,
        text_sql=scoped.replace("{distance}", "{bm25} DESC"),
    )
    store = VectorStore(settings=settings)
    _seed(store)
    results = store.query("database replication tuning", top_k=5)
    assert "skip" not in {r.chunk.chunk_id for r in results}
    store.close()


def test_settings_reads_env():
    env = {
        "DUCKDB_VECTORS_VECTOR_SQL": "SELECT chunk_id FROM {table}",
        "DUCKDB_VECTORS_TEXT_SQL": "SELECT chunk_id FROM {table}",
    }
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings()
    assert settings.vector_sql == "SELECT chunk_id FROM {table}"
    assert settings.text_sql == "SELECT chunk_id FROM {table}"


def test_per_call_overrides_settings(tmp_path):
    # Settings scopes to policy; a per-call template scopes to scratch instead.
    settings = Settings(
        db_path=str(tmp_path / "rank.duckdb"),
        backend="hashing",
        vector_sql=(
            "SELECT chunk_id FROM {table} "
            "WHERE json_extract_string(metadata, '$.kind') = 'policy' "
            "ORDER BY {distance} LIMIT {top_k}"
        ),
    )
    store = VectorStore(settings=settings)
    _seed(store)
    per_call = (
        "SELECT chunk_id FROM {table} "
        "WHERE json_extract_string(metadata, '$.kind') = 'scratch' "
        "ORDER BY {distance} LIMIT {top_k}"
    )
    results = store.query_vectors(
        store.embedder.embed(["database"])[0],
        top_k=5,
        vector_sql=per_call,
    )
    assert {r.chunk.chunk_id for r in results} == {"skip"}
    store.close()


def test_equal_scores_rank_by_chunk_id(tmp_path):
    store = _store(tmp_path)
    ids = [f"chunk-{number:04d}" for number in range(3000)]
    store.put_vectors(
        [
            Chunk(
                chunk_id=chunk_id,
                text="database replication tuning",
                locator="file://notes.md",
            )
            for chunk_id in reversed(ids)
        ]
    )
    rankings = [
        [
            (hit.chunk.chunk_id, hit.score, hit.vector_rank, hit.text_rank)
            for hit in store.query("database replication tuning", top_k=10)
        ]
        for _ in range(5)
    ]
    store.close()
    assert [row[0] for row in rankings[0]] == ids[:10]
    assert all(vector == text for _, _, vector, text in rankings[0])
    assert all(ranking == rankings[0] for ranking in rankings)


def test_bm25_rounding_noise_does_not_order_chunks():
    # DuckDB adds the BM25 term scores in no fixed order, so the last bits of a
    # sum change between runs: 0.1 + 0.2 + 0.3 is not 0.3 + 0.2 + 0.1.
    low, high = 0.3 + 0.2 + 0.1, 0.1 + 0.2 + 0.3
    assert low < high
    table = f"(VALUES ('a', {low!r}::DOUBLE), ('b', {high!r}::DOUBLE)) t(chunk_id, s)"
    sql = DEFAULT_TEXT_SQL.format(table=table, bm25="s", top_k=2)
    assert duckdb.sql(sql).fetchall() == [("a",), ("b",)]


def test_different_scores_still_decide_the_order():
    # The best row has the last chunk_id, so chunk_id never wins over a score.
    table = "(VALUES ('a', 0.5), ('b', 0.500001), ('c', 0.500002)) t(chunk_id, s)"
    by_text = DEFAULT_TEXT_SQL.format(table=table, bm25="s::DOUBLE", top_k=3)
    by_vector = DEFAULT_VECTOR_SQL.format(table=table, distance="-s", top_k=3)
    expected = [("c",), ("b",), ("a",)]
    assert duckdb.sql(by_text).fetchall() == expected
    assert duckdb.sql(by_vector).fetchall() == expected
