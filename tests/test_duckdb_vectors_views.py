"""The kb_* views: the SQL surface of a knowledge base."""

import duckdb
import pytest

from duckdb_vectors.config import Settings
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore
from duckdb_vectors.views import VIEWS, has_views, install_views

CHUNKS = [
    Chunk(
        chunk_id="guide.md:0",
        text="Roll back a release with one command.",
        locator="file://guide.md",
        position=0,
        title="Rollback",
        metadata={
            "section_path": "Guide > Rollback",
            "document": {"title": "Guide", "path": "guide.md"},
            "topics": ["releases", "operations"],
            "skos": {"subject": ["ex:Rollback"], "labels": ["rollback"]},
            "breadcrumbs": "Guide > Rollback",
        },
    ),
    Chunk(
        chunk_id="guide.md:1",
        text="Tag the trunk.",
        locator="file://guide.md",
        position=1,
        title="Tagging",
        metadata={
            "document": {"title": "Guide", "path": "guide.md"},
            "topics": "releases",
        },
    ),
    Chunk(
        chunk_id="faq.md:0",
        text="",
        locator="file://faq.md",
        position=0,
        metadata={"document": {"title": "", "path": "faq.md"}},
    ),
]


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "kb.duckdb")
    settings = Settings(
        db_path=path,
        embeddings="hashing",
        prefix_fields=["breadcrumbs: $.breadcrumbs"],
        suffix_fields=["topics: $.topics[*]"],
        bm25=True,
    )
    with VectorStore(settings=settings) as store:
        store.put_vectors(CHUNKS)
    return path


@pytest.fixture
def con(db_path):
    connection = duckdb.connect(db_path, read_only=True)
    yield connection
    connection.close()


def test_a_store_writes_every_view_into_the_file(con):
    assert has_views(con)


def test_kb_chunks_reads_the_section_the_title_and_the_size(con):
    rows = con.execute(
        "SELECT chunk_id, section_path, document_title, words FROM kb_chunks "
        "ORDER BY chunk_id"
    ).fetchall()
    assert rows == [
        ("faq.md:0", None, "", 0),
        ("guide.md:0", "Guide > Rollback", "Guide", 7),
        ("guide.md:1", None, "Guide", 3),
    ]


def test_kb_documents_has_one_row_per_source(con):
    rows = con.execute(
        "SELECT locator, chunks, words FROM kb_documents ORDER BY locator"
    ).fetchall()
    assert rows == [("file://faq.md", 1, 0), ("file://guide.md", 2, 10)]


@pytest.mark.parametrize("view", ["kb_chunks", "kb_documents"])
def test_source_stays_as_a_deprecated_column_with_the_bare_path(con, view):
    rows = con.execute(
        f"SELECT DISTINCT locator, source FROM {view} ORDER BY locator"
    ).fetchall()
    assert rows == [("file://faq.md", "faq.md"), ("file://guide.md", "guide.md")]
    # Last, so that SELECT * keeps the position of every other column.
    columns = [row[0] for row in con.execute(f"DESCRIBE {view}").fetchall()]
    assert columns[-1] == "source"


@pytest.mark.parametrize(
    "locator",
    ["file://a/b.md", "memory://legacy/x", "bare.md", ""],
)
def test_source_strips_the_scheme_as_the_locator_module_does(tmp_path, locator):
    from duckdb_vectors.locator import local_path

    con = duckdb.connect()
    con.execute("CREATE TABLE index_state (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "CREATE TABLE chunks AS SELECT 'a' AS chunk_id, 'x' AS text, "
        "? AS locator, 0 AS position, '' AS title, '{}' AS metadata, "
        "'' AS tags, NULL::TIMESTAMP AS stamped_at",
        [locator],
    )
    install_views(con)
    assert con.execute("SELECT source FROM kb_chunks").fetchone() == (
        local_path(locator),
    )


def test_kb_annotations_writes_array_paths_like_a_projection(con):
    rows = con.execute(
        "SELECT path, value FROM kb_annotations WHERE chunk_id = 'guide.md:0' "
        "AND path LIKE '$.topics%' ORDER BY value"
    ).fetchall()
    assert rows == [("$.topics[*]", "operations"), ("$.topics[*]", "releases")]


def test_kb_topics_takes_a_list_or_one_value(con):
    rows = con.execute("SELECT chunk_id, topic FROM kb_topics ORDER BY 1, 2").fetchall()
    assert rows == [
        ("guide.md:0", "operations"),
        ("guide.md:0", "releases"),
        ("guide.md:1", "releases"),
    ]


def test_kb_subjects_lists_the_concepts_of_each_chunk(con):
    rows = con.execute("SELECT chunk_id, subject FROM kb_subjects").fetchall()
    assert rows == [("guide.md:0", "ex:Rollback")]


def test_kb_projection_records_the_fields_the_index_was_built_with(con):
    rows = con.execute(
        "SELECT placement, label, path, bm25 FROM kb_projection ORDER BY placement"
    ).fetchall()
    assert rows == [
        ("prefix", "breadcrumbs", "$.breadcrumbs", True),
        ("suffix", "topics", "$.topics[*]", True),
    ]


def test_an_older_file_gets_temporary_views_when_read_only(tmp_path):
    path = str(tmp_path / "old.duckdb")
    con = duckdb.connect(path)
    con.execute(
        "CREATE TABLE chunks (chunk_id TEXT, text TEXT, locator TEXT, "
        "position INTEGER, title TEXT, metadata TEXT, etag TEXT, "
        "stamped_at TIMESTAMP, tags TEXT)"
    )
    con.execute("CREATE TABLE index_state (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO chunks VALUES ('a', 'one two', 'file://a.md', 0, '', "
        "'{\"topics\": [\"x\"]}', '', NULL, '')"
    )
    con.close()
    reader = duckdb.connect(path, read_only=True)
    assert not has_views(reader)
    install_views(reader, temporary=True)
    assert reader.execute("SELECT topic FROM kb_topics").fetchall() == [("x",)]
    assert reader.execute("SELECT count(*) FROM kb_projection").fetchone() == (0,)
    reader.close()


@pytest.mark.requirement("170-mcp-data-surface", "FR-028")
def test_every_view_is_documented():
    from pathlib import Path

    page = (
        Path(__file__).resolve().parent.parent / "documentation" / "sql-reference.md"
    ).read_text(encoding="utf-8")
    for name in VIEWS:
        assert f"`{name}`" in page, name


@pytest.mark.requirement("189-explore-corpus", "FR-010")
def test_the_view_of_the_former_clusters_is_removed(tmp_path):
    path = str(tmp_path / "old.duckdb")
    with VectorStore(db_path=path, backend="hashing") as store:
        store.add_texts(["a.md:0"], ["text"], metadatas=[{"locator": "file://a.md"}])
    with duckdb.connect(path) as con:
        con.execute("CREATE VIEW kb_clusters AS SELECT 1 AS cluster")
        con.execute("UPDATE index_state SET value = '4' WHERE key = 'views'")
    with VectorStore(db_path=path, backend="hashing") as store:
        names = store._con.execute("SELECT view_name FROM duckdb_views()").fetchall()
        assert ("kb_clusters",) not in names
        assert has_views(store._con)
