"""VectorStore CRUD, read-only guard, vector search, and hybrid fusion."""

import datetime
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import duckdb
import pytest

from development.memory_testing import memory_base, new_note, stored, write_note
from duckdb_vectors import store as store_module
from duckdb_vectors.config import DEFAULT_BACKEND, Settings
from duckdb_vectors.drafts import cluster_documents
from duckdb_vectors.filters import FilterError
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.models import Chunk
from duckdb_vectors.notes import read_note
from duckdb_vectors.store import (
    DatabaseLockedError,
    VectorStore,
    _is_lock_conflict,
)


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test.duckdb")


def _store(db_path):
    return VectorStore(db_path=db_path, backend="hashing")


def test_a_chunk_with_an_invalid_locator_is_rejected(db_path):
    store = _store(db_path)
    with pytest.raises(ValueError, match="invalid locator"):
        store.put_vectors([Chunk(chunk_id="a:0", text="x", locator="../escape.md")])
    store.close()


def test_a_legacy_source_column_migrates_to_locators(tmp_path):
    from duckdb_vectors.embedders.registry import resolve_embedder
    from duckdb_vectors.manifest import Manifest

    path = str(tmp_path / "legacy.duckdb")
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "kept.md").write_text("# Kept\n\ntext\n", encoding="utf-8")
    embedder = resolve_embedder("hashing")
    legacy = duckdb.connect(path)
    legacy.execute(
        f"""
        CREATE TABLE chunks (
            chunk_id TEXT NOT NULL, text TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{{}}',
            etag TEXT NOT NULL DEFAULT '', stamped_at TIMESTAMP,
            embedding FLOAT[{embedder.dimensions}], tags TEXT NOT NULL DEFAULT ''
        )
        """
    )
    legacy.execute(
        "INSERT INTO chunks (chunk_id, text, source, position) VALUES "
        "('kept.md:0', 'kept words', 'kept.md', 0), "
        "('gone.md:0', 'gone words', 'gone.md', 0), "
        "('anon:0', 'anon words', '', 0)"
    )
    legacy.close()
    store = VectorStore(
        db_path=path,
        backend="hashing",
        manifest=Manifest(pages=str(pages)),
    )
    rows = store._con.execute(
        "SELECT chunk_id, locator FROM chunks ORDER BY chunk_id"
    ).fetchall()
    assert rows == [
        ("anon:0", "memory://legacy/anon:0"),
        ("gone.md:0", "memory://legacy/gone.md"),
        ("kept.md:0", "file://kept.md"),
    ]
    assert store.count() == 3
    document = store.get_document("kept.md")
    assert document.locator == "file://kept.md"
    assert document.text.startswith("     1  # Kept")
    store.close()


def test_put_get_list_delete_roundtrip(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "b", "c"],
        texts=["alpha text", "beta text", "gamma text"],
        metadatas=[{"k": "1"}, {"k": "2"}, {"k": "3"}],
        source="doc.md",
    )
    assert store.count() == 3

    fetched = store.get_vectors(["b"])
    assert len(fetched) == 1
    assert fetched[0].text == "beta text"
    assert fetched[0].metadata == {"k": "2"}

    listed = store.list_vectors()
    assert {chunk.chunk_id for chunk in listed} == {"a", "b", "c"}

    removed = store.delete_vectors(["a"])
    assert removed == 1
    assert store.count() == 2
    store.close()


def test_a_missing_folder_of_the_database_is_created(tmp_path):
    # The Claude Desktop bundle (#115) points at a folder of the user profile
    # that does not exist on first start.
    db_path = tmp_path / "not" / "yet" / "there.duckdb"
    store = _store(str(db_path))
    store.add_texts(ids=["a"], texts=["alpha text"], source="doc.md")
    store.close()
    assert db_path.is_file()


def test_upsert_replaces_by_id(db_path):
    store = _store(db_path)
    store.add_texts(ids=["a"], texts=["first version"], source="doc.md")
    store.add_texts(ids=["a"], texts=["second version"], source="doc.md")
    assert store.count() == 1
    assert store.get_vectors(["a"])[0].text == "second version"
    store.close()


def test_reopened_store_reads_and_accepts_writes(db_path):
    writer = _store(db_path)
    writer.add_texts(ids=["a"], texts=["seed"], source="doc.md")
    writer.close()

    # Reopening the same file reads the seeded data and, in the single
    # writable mode, accepts further writes.
    reopened = _store(db_path)
    assert reopened.count() == 1
    reopened.add_texts(ids=["b"], texts=["added later"], source="doc.md")
    assert reopened.count() == 2
    assert reopened.delete_vectors(["a"]) == 1
    assert reopened.count() == 1
    reopened.close()


def test_vector_search_orders_by_similarity(db_path):
    store = _store(db_path)
    store.put_vectors(
        [
            Chunk(
                chunk_id="fox",
                text="the quick brown fox jumps",
                locator="file://notes.md",
            ),
            Chunk(
                chunk_id="dog",
                text="a lazy dog sleeps all day",
                locator="file://notes.md",
            ),
            Chunk(
                chunk_id="db",
                text="duckdb analytical database engine",
                locator="file://notes.md",
            ),
        ]
    )
    results = store.query("quick brown fox", top_k=3, hybrid=False)
    assert results[0].chunk.chunk_id == "fox"
    store.close()


def test_metadata_filter(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "b"],
        texts=["shared words here", "shared words here too"],
        metadatas=[{"kind": "keep"}, {"kind": "skip"}],
        source="doc.md",
    )
    results = store.query("shared words", top_k=5, filter={"kind": "keep"})
    assert {r.chunk.chunk_id for r in results} == {"a"}
    store.close()


@pytest.fixture
def listed_store(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "b"],
        texts=["shared words here", "shared words here too"],
        metadatas=[
            {"topics": ["sql", "duckdb"], "skos": {"broader": ["database"]}},
            {"topics": ["python"], "skos": {"broader": ["language"]}},
        ],
        source="doc.md",
    )
    yield store
    store.close()


@pytest.mark.parametrize("hybrid", [True, False])
@pytest.mark.parametrize(
    "filters",
    [
        {"topics": {"in": ["sql"]}},
        {"topics[*]": {"in": ["sql"]}},
        {"topics": {"all": ["sql", "duckdb"]}},
        {"topics": "sql"},
        {"skos.broader": {"in": ["database"]}},
        {"skos.broader[*]": {"in": ["database"]}},
    ],
)
def test_a_filter_matches_a_list_attribute(listed_store, filters, hybrid):
    results = listed_store.query("shared words", filter=filters, hybrid=hybrid)
    assert [hit.chunk.chunk_id for hit in results] == ["a"]


def test_query_vectors_filters_on_a_list_attribute(listed_store):
    embedding = listed_store.embedder.embed(["shared words"])[0]
    results = listed_store.query_vectors(embedding, filter={"topics": "sql"})
    assert [hit.chunk.chunk_id for hit in results] == ["a"]


def test_an_unknown_attribute_matches_nothing_in_the_sdk(listed_store):
    assert listed_store.query("shared words", filter={"audiance": "staff"}) == []
    absent = listed_store.query("shared words", filter={"draft": {"exists": False}})
    assert {hit.chunk.chunk_id for hit in absent} == {"a", "b"}


def test_a_chunk_without_a_locator_is_rejected(db_path):
    store = _store(db_path)
    with pytest.raises(ValueError, match="'a' has no locator"):
        store.add_texts(ids=["a"], texts=["alpha"])
    assert store.count() == 0
    store.close()


def test_add_texts_reads_the_source_from_the_metadata(db_path):
    store = _store(db_path)
    store.add_texts(ids=["a"], texts=["alpha"], metadatas=[{"source": "doc.md"}])
    assert local_path(store.get_vectors(["a"])[0].locator) == "doc.md"
    store.close()


def test_a_legacy_row_without_a_locator_still_reads(db_path):
    store = _store(db_path)
    vector = store.embedder.embed(["legacy"])[0]
    store._con.execute(
        "INSERT INTO chunks (chunk_id, text, stamped_at, embedding) "
        f"VALUES (?, ?, ?, ?::FLOAT[{store.dimensions}])",
        ["legacy", "legacy text", datetime.datetime.now(datetime.UTC), vector],
    )
    assert store.get_vectors(["legacy"])[0].locator == ""
    assert store.locator_slugs() == {"": "chunk"}
    store.close()


def test_hybrid_fusion_beats_single_signal(db_path):
    store = _store(db_path)
    store.put_vectors(
        [
            Chunk(
                chunk_id="both",
                text="postgresql database replication tuning guide",
                locator="file://notes.md",
            ),
            Chunk(
                chunk_id="lexical",
                text="database database database trivia list",
                locator="file://notes.md",
            ),
            Chunk(
                chunk_id="other",
                text="unrelated cooking recipe for pancakes",
                locator="file://notes.md",
            ),
        ]
    )
    results = store.query("database replication tuning", top_k=3)
    assert results[0].chunk.chunk_id == "both"
    top = results[0]
    assert top.vector_rank is not None or top.text_rank is not None
    store.close()


def test_default_backend_is_fastembed_potion_multilingual():
    assert DEFAULT_BACKEND == "local:minishlab/potion-multilingual-128M"
    assert Settings().backend == "local:minishlab/potion-multilingual-128M"


def test_cli_app_imports_without_extras():
    from duckdb_vectors.cli import app

    assert app is not None


# Locking. DuckDB shares one database instance per file inside a process, so
# writers conflict only between separate processes: these tests hold or contend
# for the file from child interpreters. Inside a process, a read-only connection
# and a writable one refuse each other, which the store waits out as well.

_HOLD_LOCK = """
import sys, time, duckdb
con = duckdb.connect(sys.argv[1])
print("ready", flush=True)
time.sleep(float(sys.argv[2]))
con.close()
"""

_QUERY_LOOP = """
import sys
from duckdb_vectors.store import VectorStore
ok = 0
for _ in range(int(sys.argv[2])):
    store = VectorStore(db_path=sys.argv[1], backend="hashing")
    try:
        store.query("analytical database", top_k=1)
        ok += 1
    finally:
        store.close()
print(ok)
"""


def _hold_lock(db_path, seconds):
    """Start a child process holding the database file; return once it has it."""
    child = subprocess.Popen(
        [sys.executable, "-c", _HOLD_LOCK, db_path, str(seconds)],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "ready"
    return child


def _seed(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["db"], texts=["duckdb analytical database engine"], source="doc.md"
    )
    store.close()


def test_store_connects_lazily(db_path):
    store = _store(db_path)
    assert store._connection is None
    assert not os.path.exists(db_path)
    assert store.count() == 0
    assert os.path.exists(db_path)
    store.close()
    assert store._connection is None


@pytest.mark.slow
def test_open_waits_for_a_lock_held_by_another_process(db_path):
    _seed(db_path)
    child = _hold_lock(db_path, 1.0)
    try:
        started = time.monotonic()
        store = _store(db_path)
        assert store.count() == 1
        store.close()
        assert time.monotonic() - started >= 0.5
    finally:
        child.wait(timeout=10)


@pytest.mark.slow
def test_open_gives_up_after_the_lock_timeout(db_path):
    _seed(db_path)
    child = _hold_lock(db_path, 5.0)
    try:
        store = VectorStore(
            settings=Settings(db_path=db_path, backend="hashing", lock_timeout=0.3)
        )
        started = time.monotonic()
        with pytest.raises(DatabaseLockedError, match="locked by another process"):
            store.count()
        assert time.monotonic() - started < 3.0
    finally:
        child.kill()
        child.wait(timeout=10)


def test_other_io_errors_are_not_retried(tmp_path):
    junk = tmp_path / "x.duckdb"
    junk.write_text("not a database")
    store = VectorStore(
        settings=Settings(db_path=str(junk), backend="hashing", lock_timeout=10.0)
    )
    started = time.monotonic()
    with pytest.raises(duckdb.IOException, match="not a valid DuckDB database"):
        store.count()
    assert time.monotonic() - started < 2.0


# What DuckDB says when another process holds the file: its own words on Linux
# and macOS, and on Windows its own prefix followed by the words of the system,
# in the language of the system.
_POSIX_LOCK = 'IO Error: Could not set lock on file "x.duckdb": Conflicting lock'
_WINDOWS_LOCK = (
    'IO Error: Cannot open file "x.duckdb": The process cannot access the file '
    "because it is being used by another process."
)
_FRENCH_WINDOWS_LOCK = (
    'IO Error: Cannot open file "x.duckdb": Le processus ne peut pas accéder au '
    "fichier car ce fichier est utilisé par un autre processus."
)
_MISSING = 'IO Error: Cannot open file "x.duckdb": No such file or directory'


@pytest.mark.parametrize(
    ("message", "windows", "exists", "expected"),
    [
        (_POSIX_LOCK, False, True, True),
        (_POSIX_LOCK, True, True, True),
        (_WINDOWS_LOCK, True, True, True),
        (_FRENCH_WINDOWS_LOCK, True, True, True),
        (_WINDOWS_LOCK, True, False, False),
        (_MISSING, False, True, False),
        (_WINDOWS_LOCK, False, True, False),
    ],
    ids=[
        "posix",
        "posix-text-on-windows",
        "windows",
        "windows-in-french",
        "windows-file-missing",
        "posix-other-error",
        "windows-text-elsewhere",
    ],
)
def test_a_lock_is_recognised_on_every_system(
    tmp_path, message, windows, exists, expected
):
    path = tmp_path / "x.duckdb"
    if exists:
        path.write_bytes(b"")
    assert _is_lock_conflict(message, str(path), windows=windows) is expected


def test_open_waits_for_a_lock_reported_the_windows_way(db_path, monkeypatch):
    _seed(db_path)
    connect = duckdb.connect
    refusals = []

    def held_twice(path, *args, **kwargs):
        if len(refusals) < 2:
            refusals.append(path)
            raise duckdb.IOException(_FRENCH_WINDOWS_LOCK)
        return connect(path, *args, **kwargs)

    monkeypatch.setattr(store_module, "_WINDOWS", True)
    monkeypatch.setattr(store_module.duckdb, "connect", held_twice)
    store = _store(db_path)
    assert store.count() == 1
    store.close()
    assert len(refusals) == 2


@pytest.mark.parametrize("read_only", [False, True], ids=["writer", "reader"])
def test_open_waits_while_this_process_creates_the_file(tmp_path, read_only):
    """A new file is attached for a moment, to give it its storage version: an
    MCP tool that opens it at that time has to wait, not to fail."""
    path = str(tmp_path / "new.duckdb")
    creator = duckdb.connect()
    creator.execute(f"ATTACH '{path}' AS created")
    timer = threading.Timer(0.3, creator.close)
    timer.start()
    try:
        store_module.open_when_free(
            lambda: duckdb.connect(path, read_only=read_only), path, 10
        ).close()
    finally:
        timer.join()


def test_open_waits_for_a_reader_of_the_same_process(db_path):
    """A read-only connection in this process, such as the sql tool of the MCP
    server, makes DuckDB refuse a writable one until it closes."""
    _seed(db_path)
    reader = duckdb.connect(db_path, read_only=True)
    timer = threading.Timer(0.3, reader.close)
    timer.start()
    try:
        store = _store(db_path)
        assert store.count() == 1
        store.close()
    finally:
        timer.join()


def test_the_timeout_quotes_what_duckdb_said(db_path, monkeypatch):
    _seed(db_path)

    def always_held(path, *args, **kwargs):
        raise duckdb.IOException(_FRENCH_WINDOWS_LOCK)

    monkeypatch.setattr(store_module, "_WINDOWS", True)
    monkeypatch.setattr(store_module.duckdb, "connect", always_held)
    store = VectorStore(
        settings=Settings(db_path=db_path, backend="hashing", lock_timeout=0.2)
    )
    with pytest.raises(DatabaseLockedError, match="Le processus ne peut pas"):
        store.count()


@pytest.mark.slow
def test_two_processes_query_one_file_concurrently(db_path):
    _seed(db_path)
    rounds = "15"
    children = [
        subprocess.Popen(
            [sys.executable, "-c", _QUERY_LOOP, db_path, rounds],
            stdout=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    outputs = [child.communicate(timeout=120)[0].strip() for child in children]
    assert [child.returncode for child in children] == [0, 0]
    assert outputs == [rounds, rounds]


# Lazy keyword indexing: writes mark the full-text index stale in the file, and
# every keyword search checks that marker and rebuilds first when needed.


def _count_rebuilds(monkeypatch, delay: float = 0.0) -> list[int]:
    """Count full-text rebuilds across every store in this process."""
    calls = [0]
    original = VectorStore._rebuild_fts

    def counting(self):
        calls[0] += 1
        if delay:
            time.sleep(delay)
        original(self)

    monkeypatch.setattr(VectorStore, "_rebuild_fts", counting)
    return calls


def _leave_stale(db_path, ids, texts):
    """Write rows and release the file without rebuilding, like a crash."""
    store = _store(db_path)
    store.add_texts(ids=ids, texts=texts, source="doc.md")
    store._keyword_dirty = False  # skip close()'s rebuild
    store.close()


def _text_rank(store, query, chunk_id):
    for result in store.query(query, top_k=10):
        if result.chunk.chunk_id == chunk_id:
            return result.text_rank
    return None


def test_many_small_writes_cost_one_rebuild(db_path, monkeypatch):
    rebuilds = _count_rebuilds(monkeypatch)
    store = _store(db_path)
    tokens = ["kappa", "lambda", "sigma", "theta", "upsilon"]
    for batch, token in enumerate(tokens):
        store.add_texts(ids=[f"c{batch}"], texts=[f"{token} words"], source="doc.md")
    assert rebuilds[0] == 0
    assert _text_rank(store, "upsilon", "c4") == 1
    assert rebuilds[0] == 1
    store.close()
    assert rebuilds[0] == 1  # nothing written since the search rebuilt


def test_close_rebuilds_after_writes(db_path, monkeypatch):
    rebuilds = _count_rebuilds(monkeypatch)
    store = _store(db_path)
    store.add_texts(ids=["a"], texts=["alpha"], source="doc.md")
    store.close()
    assert rebuilds[0] == 1
    reader = _store(db_path)
    assert _text_rank(reader, "alpha", "a") == 1
    reader.close()
    assert rebuilds[0] == 1  # the reader found the index current


def test_token_written_after_last_rebuild_is_found(db_path):
    store = _store(db_path)
    store.add_texts(ids=["a"], texts=["alpha words"], source="doc.md")
    store.query("alpha", top_k=1)  # builds the index
    store.add_texts(ids=["b"], texts=["zyxqk words"], source="doc.md")
    assert _text_rank(store, "zyxqk", "b") == 1
    store.close()


def test_in_place_update_is_detected_with_unchanged_count(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "b"], texts=["alpha words", "beta words"], source="doc.md"
    )
    store.query("alpha", top_k=1)
    store.add_texts(ids=["a"], texts=["omega words"], source="doc.md")
    assert store.count() == 2
    assert _text_rank(store, "omega", "a") == 1
    assert _text_rank(store, "alpha", "a") is None
    store.close()


def test_crashed_writer_leaves_a_file_the_next_search_repairs(db_path):
    _seed(db_path)
    writer = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os, sys\n"
            "from duckdb_vectors.store import VectorStore\n"
            "s = VectorStore(db_path=sys.argv[1], backend='hashing')\n"
            "s.add_texts(ids=['late'], texts=['qwzrt crashtoken'], source='doc.md')\n"
            "os._exit(0)\n",
            db_path,
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert writer.returncode == 0, writer.stderr
    reader = _store(db_path)
    assert _text_rank(reader, "qwzrt", "late") == 1
    reader.close()


def test_deleted_chunks_stop_matching(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "b"], texts=["alpha words", "gamma words"], source="doc.md"
    )
    store.query("gamma", top_k=1)
    store.delete_vectors(["b"])
    assert _text_rank(store, "gamma", "b") is None
    store.close()


def test_database_without_marker_counts_as_current(db_path, monkeypatch):
    store = _store(db_path)
    store.add_texts(ids=["a"], texts=["alpha words"], source="doc.md")
    store.close()  # rebuilt and current
    legacy = duckdb.connect(db_path)
    legacy.execute("DROP TABLE index_state")
    legacy.close()
    rebuilds = _count_rebuilds(monkeypatch)
    reader = _store(db_path)
    assert _text_rank(reader, "alpha", "a") == 1
    reader.close()
    assert rebuilds[0] == 0


def test_rows_without_full_text_index_get_one(db_path):
    store = _store(db_path)
    store.add_texts(ids=["a"], texts=["alpha words"], source="doc.md")
    store.close()
    bare = duckdb.connect(db_path)
    bare.execute("INSTALL fts")
    bare.execute("LOAD fts")
    bare.execute("PRAGMA drop_fts_index('chunks')")
    bare.execute("DROP TABLE index_state")
    bare.close()
    reader = _store(db_path)
    assert _text_rank(reader, "alpha", "a") == 1
    reader.close()


def _matches(store, query):
    """The chunks that the keyword search finds, best first."""
    return store._text_ranking(query, 10, None, None)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("E404", ["code"]),
        ("e500", ["other"]),
        ("404", ["number"]),  # a whole token, not a part of E404
        ("ISO-9001", ["iso", "bare-iso"]),  # cut at the hyphen: iso, 9001
        ("9001", ["iso"]),
        ("v2.0.0", ["release", "older-release"]),  # v2, 0, 0
        ("été", ["accents"]),
        ("ETE", ["accents"]),
        ("поиск", ["cyrillic"]),
        ("数据库", ["chinese"]),
        ("البيانات", ["arabic"]),
        ("snake_case", ["identifier"]),
        ("?!", []),
    ],
)
def test_the_keyword_search_matches_whole_tokens_with_digits(db_path, query, expected):
    texts = {
        "code": "code E404 gateway",
        "other": "code E500 gateway",
        "number": "error 404, page missing",
        "iso": "certified ISO-9001",
        "bare-iso": "an ISO image",
        "release": "release v2.0.0",
        "older-release": "release v1.0.0",
        "accents": "l'été à Zürich",
        "cyrillic": "быстрый поиск",
        "chinese": "数据库 搜索",
        "arabic": "قاعدة البيانات",
        "identifier": "call snake_case now",
    }
    store = _store(db_path)
    store.add_texts(ids=list(texts), texts=list(texts.values()), source="doc.md")
    assert _matches(store, query) == expected
    store.close()


def _build_with_former_tokens(db_path):
    """Give a database the keyword index of an older release, without digits."""
    with duckdb.connect(db_path) as con:
        con.execute("LOAD fts")
        con.execute(
            "PRAGMA create_fts_index('chunks', 'chunk_id', 'text', 'title', "
            "stemmer = 'none', stopwords = 'none', overwrite = 1)"
        )


def test_a_search_keeps_the_former_tokens_and_a_write_replaces_them(
    db_path, monkeypatch
):
    store = _store(db_path)
    assert not store._keyword_tokens_changed()  # nothing is indexed
    store.add_texts(ids=["a", "b"], texts=["code E404", "code E500"], source="doc.md")
    store.close()
    _build_with_former_tokens(db_path)
    rebuilds = _count_rebuilds(monkeypatch)
    store = _store(db_path)
    # The query is cut as the index was: the answer is weaker, never empty.
    assert _matches(store, "E404") == ["a", "b"]
    assert store._keyword_tokens_changed()
    assert rebuilds[0] == 0
    store.add_texts(ids=["c"], texts=["code E503"], source="doc.md")
    assert _matches(store, "E404") == ["a"]
    assert not store._keyword_tokens_changed()
    store.close()


def test_vector_only_queries_never_rebuild(db_path, monkeypatch):
    _leave_stale(db_path, ["a"], ["alpha words"])
    rebuilds = _count_rebuilds(monkeypatch)
    store = _store(db_path)
    assert store.query("alpha", top_k=1, hybrid=False)
    assert rebuilds[0] == 0
    store.close()


def test_two_threads_rebuild_a_stale_index_once(db_path, monkeypatch):
    import threading

    _leave_stale(db_path, ["a", "b"], ["alpha words", "beta words"])
    rebuilds = _count_rebuilds(monkeypatch, delay=0.3)
    found = []

    def search():
        store = _store(db_path)
        try:
            found.append(_text_rank(store, "alpha", "a"))
        finally:
            store.close()

    threads = [threading.Thread(target=search) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert found == [1, 1]
    assert rebuilds[0] == 1


# Set-based writes: one DELETE and one INSERT per sub-batch, in a transaction.


def _rows(store):
    return store._con.execute(
        "SELECT chunk_id, text, locator, position, title, metadata FROM chunks "
        "ORDER BY chunk_id"
    ).fetchall()


def test_batch_upsert_replaces_and_adds(db_path):
    store = _store(db_path)
    store.add_texts(ids=["a", "b"], texts=["alpha", "beta"], source="doc.md")
    store.add_texts(ids=["b", "c"], texts=["beta two", "gamma"], source="doc.md")
    assert [(r[0], r[1]) for r in _rows(store)] == [
        ("a", "alpha"),
        ("b", "beta two"),
        ("c", "gamma"),
    ]
    store.close()


def test_repeated_id_in_one_batch_keeps_last(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "a", "b"], texts=["first", "last", "beta"], source="doc.md"
    )
    assert store.count() == 2
    assert store.get_vectors(["a"])[0].text == "last"
    store.close()


def test_batch_larger_than_sub_batch_is_written(db_path, monkeypatch):
    import duckdb_vectors.store as store_module

    monkeypatch.setattr(store_module, "_WRITE_BATCH", 3)
    store = _store(db_path)
    ids = [f"c{i}" for i in range(8)]
    store.add_texts(ids=ids, texts=[f"text {i}" for i in range(8)], source="doc.md")
    assert store.count() == 8
    store.close()


def test_failed_batch_leaves_no_partial_rows(db_path):
    store = _store(db_path)
    store.add_texts(ids=["keep"], texts=["kept"], source="doc.md")
    good = store.embedder.embed(["x"])[0]
    rows = [
        (Chunk(chunk_id="new1", text="one", locator="file://doc.md"), "e1", good),
        (Chunk(chunk_id="keep", text="replaced", locator="file://doc.md"), "e2", good),
        (
            Chunk(chunk_id="bad", text="bad", locator="file://doc.md"),
            "e3",
            good[:-1],
        ),  # wrong width
    ]
    with pytest.raises(duckdb.Error):
        import datetime

        store._write_rows(rows, datetime.datetime.now(datetime.UTC))
    assert [(r[0], r[1]) for r in _rows(store)] == [("keep", "kept")]
    store.close()


def test_metadata_titles_and_positions_round_trip(db_path):
    store = _store(db_path)
    chunk = Chunk(
        chunk_id="doc.md:2",
        text="body text",
        locator="file://doc.md",
        position=2,
        title="Heading",
        metadata={"kind": "policy", "tags": ["a", "b"]},
    )
    store.put_vectors([chunk])
    stored = store.get_vectors(["doc.md:2"])[0]
    assert (stored.locator, stored.position, stored.title, stored.metadata) == (
        "file://doc.md",
        2,
        "Heading",
        {"kind": "policy", "tags": ["a", "b"]},
    )
    store.close()


def test_add_texts_normalizes_date_metadata(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a", "b"],
        texts=["decommissioning run", "unrelated page"],
        metadatas=[{"started": datetime.date(2026, 5, 30)}, {}],
        source="doc.md",
    )
    hits = store.query("decommissioning", top_k=5, filter={"started": "2026-05-30"})
    assert [hit.chunk.chunk_id for hit in hits] == ["a"]
    assert hits[0].chunk.metadata["started"] == "2026-05-30"
    store.close()


def test_query_returns_settings_top_k_by_default_and_honours_an_override(tmp_path):
    store = VectorStore(db_path=str(tmp_path / "k.duckdb"), backend="hashing")
    texts = [f"shared words number{i}" for i in range(25)]
    store.add_texts(ids=[f"c{i}" for i in range(25)], texts=texts, source="doc.md")
    assert len(store.query("shared words")) == 20
    assert len(store.query("shared words", top_k=3)) == 3
    store.close()


def test_top_k_setting_changes_the_default(tmp_path):
    settings = Settings(db_path=str(tmp_path / "k.duckdb"), backend="hashing", top_k=2)
    store = VectorStore(settings=settings)
    store.add_texts(ids=["a", "b", "c"], texts=["x y", "x z", "x w"], source="doc.md")
    assert len(store.query("x")) == 2
    embedding = store.embedder.embed(["x"])[0]
    assert len(store.query_vectors(embedding)) == 2
    store.close()


def test_searches_run_while_another_thread_writes_and_rebuilds(db_path):
    """Threads of one process share DuckDB: a search never fails mid-write.

    The background indexer of the MCP server writes batches and rebuilds the
    keyword index while searches run in other threads, each on its own store.
    """
    import threading

    seed = _store(db_path)
    seed.add_texts(ids=["seed"], texts=["duckdb analytical database"], source="doc.md")
    seed.close()
    errors: list[BaseException] = []
    done = threading.Event()

    def write() -> None:
        try:
            for batch in range(15):
                writer = _store(db_path)
                writer.add_texts(
                    ids=[f"w{batch}-{n}" for n in range(20)],
                    texts=[f"batch {batch} passage {n} database" for n in range(20)],
                    source="doc.md",
                )
                writer.close()  # rebuilds the keyword index
        except BaseException as error:  # noqa: BLE001 - reported below
            errors.append(error)
        finally:
            done.set()

    def search() -> None:
        try:
            while not done.is_set():
                reader = _store(db_path)
                try:
                    assert reader.query("database", top_k=5)
                finally:
                    reader.close()
        except BaseException as error:  # noqa: BLE001 - reported below
            errors.append(error)

    threads = [threading.Thread(target=write)] + [
        threading.Thread(target=search) for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not errors, errors
    final = _store(db_path)
    try:
        assert final.count() == 1 + 15 * 20
        assert final.query("passage", top_k=1)[0].text_rank is not None
    finally:
        final.close()


def _metadata_type(db_path):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'chunks' AND column_name = 'metadata'"
        ).fetchone()[0]
    finally:
        con.close()


def test_metadata_is_stored_as_json(db_path):
    store = _store(db_path)
    store.add_texts(
        ids=["a"],
        texts=["alpha text"],
        metadatas=[{"topics": ["x"]}],
        source="doc.md",
    )
    assert store.get_vectors(["a"])[0].metadata == {"topics": ["x"]}
    store.close()
    assert _metadata_type(db_path) == "JSON"


def test_a_text_metadata_column_is_converted_to_json(db_path):
    # Databases written before the JSON type kept metadata as TEXT, with two
    # indexes on the table that DuckDB will not let an ALTER through.
    con = duckdb.connect(db_path)
    con.execute(
        """
        CREATE TABLE chunks (
            chunk_id TEXT NOT NULL, text TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
            etag TEXT NOT NULL DEFAULT '', stamped_at TIMESTAMP,
            embedding FLOAT[384], tags TEXT NOT NULL DEFAULT ''
        )
        """
    )
    con.execute("CREATE INDEX idx_chunks_chunk_id ON chunks (chunk_id)")
    con.execute("CREATE INDEX idx_chunks_etag ON chunks (etag)")
    con.execute(
        "INSERT INTO chunks (chunk_id, text, metadata) VALUES "
        "('a', 'alpha', '{\"topics\": [\"x\"]}'), ('b', 'beta', '')"
    )
    con.close()
    store = _store(db_path)
    assert store.get_vectors(["a"])[0].metadata == {"topics": ["x"]}
    assert store.get_vectors(["b"])[0].metadata == {}
    store.close()
    assert _metadata_type(db_path) == "JSON"
    con = duckdb.connect(db_path, read_only=True)
    indexes = {
        row[0]
        for row in con.execute(
            "SELECT index_name FROM duckdb_indexes() WHERE table_name = 'chunks'"
        ).fetchall()
    }
    con.close()
    assert {"idx_chunks_chunk_id", "idx_chunks_etag"} <= indexes


def test_schema_creation_retries_a_write_write_conflict(db_path, monkeypatch):
    store = VectorStore(db_path=db_path, backend="hashing")
    original = store._ensure_schema_once
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise duckdb.TransactionException(
                "TransactionContext Error: Catalog write-write conflict"
            )
        return original()

    monkeypatch.setattr(store, "_ensure_schema_once", flaky)
    try:
        assert store.count() == 0
    finally:
        store.close()
    assert len(calls) == 2


# Threads and async code: threads may share a store, or open one each.


def _passages(db_path, number=40):
    """A file of ``number`` passages, and the expected hits of each question."""
    with _store(db_path) as store:
        store.add_texts(
            ids=[f"c{n}" for n in range(number)],
            texts=[f"unique{n} passage about storage" for n in range(number)],
            source="doc.md",
        )
        return {n: _hit_ids(store, n) for n in range(number)}


def _hit_ids(store, number):
    return [hit.chunk.chunk_id for hit in store.query(f"unique{number}", top_k=5)]


def test_threads_with_a_store_each_find_what_one_thread_finds(db_path):
    """The rule the production page states, over one shared embedder."""
    from concurrent.futures import ThreadPoolExecutor

    expected = _passages(db_path)
    embedder = _store(db_path).embedder

    def search(number):
        with VectorStore(db_path=db_path, embedder=embedder) as store:
            return _hit_ids(store, number)

    with ThreadPoolExecutor(8) as pool:
        found = dict(zip(expected, pool.map(search, expected), strict=True))
    assert found == expected


def _search_from_threads(store, expected):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(8) as pool:
        found = pool.map(lambda number: _hit_ids(store, number), expected)
        return dict(zip(expected, found, strict=True))


def test_threads_may_share_a_store(db_path):
    """Each thread reads its own rows, also when a thread opens the file."""
    expected = _passages(db_path)
    for _ in range(5):
        with _store(db_path) as store:
            assert _search_from_threads(store, expected) == expected


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a file mode that the process obeys",
)
def test_threads_may_share_a_store_on_a_read_only_file(db_path):
    expected = _passages(db_path)
    os.chmod(db_path, 0o444)
    with _store(db_path) as store:
        assert store.read_only
        assert _search_from_threads(store, expected) == expected


def test_a_thread_follows_a_store_that_reopens(db_path):
    from concurrent.futures import ThreadPoolExecutor

    expected = _passages(db_path)
    store = _store(db_path)
    with ThreadPoolExecutor(1) as pool:
        for _ in range(2):
            assert store.count() == len(expected)
            assert pool.submit(_hit_ids, store, 3).result() == expected[3]
            store.close()


def test_async_code_searches_in_worker_threads(db_path):
    """``query`` blocks: ``asyncio.to_thread`` with a store per call works."""
    import asyncio

    expected = _passages(db_path)
    embedder = _store(db_path).embedder

    def search(number):
        with VectorStore(db_path=db_path, embedder=embedder) as store:
            return _hit_ids(store, number)

    async def search_all():
        return await asyncio.gather(
            *(asyncio.to_thread(search, number) for number in expected)
        )

    assert dict(zip(expected, asyncio.run(search_all()), strict=True)) == expected


def test_two_connections_read_a_read_only_file_together(db_path):
    """A file nobody can write is shared, not held by one process at a time."""
    import os
    import subprocess
    import sys

    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("the permission bits do not bind this user")
    _passages(db_path, 3)
    os.chmod(db_path, 0o444)
    script = (
        "import sys\n"
        "from duckdb_vectors.store import VectorStore\n"
        "store = VectorStore(db_path=sys.argv[1], backend='hashing')\n"
        "print(store.count(), store.read_only)\n"
    )
    with _store(db_path) as store:
        assert store.count() == 3  # held open while the other process reads
        other = subprocess.run(
            [sys.executable, "-c", script, db_path],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    assert other.stdout.split() == ["3", "True"]


# A failed keyword ranking is an error, never a poorer answer.


class _KeywordSearchFails:
    """A connection that refuses the keyword ranking, and runs the rest."""

    def __init__(self, connection, error):
        self._real = connection
        self._error = error

    def execute(self, sql, *args):
        if "match_bm25" in sql:
            raise self._error
        return self._real.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.mark.parametrize(
    "error",
    [
        duckdb.ResourceInUseException("connection is busy with another call"),
        duckdb.OutOfMemoryException("out of memory"),
        duckdb.CatalogException("match_bm25 does not exist"),
    ],
    ids=lambda error: type(error).__name__,
)
def test_a_failed_keyword_ranking_is_raised(db_path, error):
    _passages(db_path, 3)
    with _store(db_path) as store:
        assert store.query("passage", top_k=2)[0].text_rank
        store._connection = _KeywordSearchFails(store._connection, error)
        with pytest.raises(type(error)):
            store.query("passage", top_k=2)
        assert store.query("passage", top_k=2, hybrid=False)


def test_a_mistake_in_custom_text_sql_is_raised(db_path):
    _passages(db_path, 3)
    with _store(db_path) as store:
        with pytest.raises(duckdb.BinderException):
            store.query("passage", text_sql="SELECT no_such_column FROM {table}")


def test_an_empty_store_answers_with_no_hit(db_path):
    with _store(db_path) as store:
        assert store.query("passage") == []


def test_custom_text_sql_cannot_rank_by_distance(db_path):
    _passages(db_path, 3)
    sql = "SELECT chunk_id FROM {table} ORDER BY {distance} LIMIT {top_k}"
    with _store(db_path) as store:
        with pytest.raises(ValueError, match="only vector_sql"):
            store.query("passage", vector_sql=sql, text_sql=sql)


@pytest.mark.parametrize("zone", ["UTC", "Asia/Tokyo", "America/New_York"])
def test_stamps_are_stored_in_utc_whatever_the_zone(tmp_path, zone):
    import datetime

    stamp = datetime.datetime(2026, 12, 22, 21, 46, 47, tzinfo=datetime.UTC)
    chunk = Chunk(chunk_id="a", text="alpha", locator="file://a.md")
    with VectorStore(db_path=str(tmp_path / "z.duckdb"), backend="hashing") as store:
        store._con.execute(f"SET TimeZone = '{zone}'")
        vector = store.embedder.embed(["alpha"])[0]
        store._write_rows([(chunk, "etag", vector)], stamp)
        row = store._con.execute("SELECT stamped_at FROM chunks").fetchone()
    assert row == (stamp.replace(tzinfo=None),)


def test_graph_prefixes_follow_the_graph(tmp_path):
    rows = {
        "concepts": [("urn:kb:a", "a", "", "")],
        "concept_edges": [],
        "chunk_subjects": [],
    }
    with VectorStore(db_path=str(tmp_path / "g.duckdb"), backend="hashing") as store:
        # An earlier release wrote the graph without its prefixes.
        assert store.refresh_graph(rows, "urn:kb:") is True
        assert store.refresh_graph(rows, "urn:kb:", {"kb": "urn:kb:"}) is True
        assert json.loads(store.read_state("graph_prefixes")) == {"kb": "urn:kb:"}
        assert store.refresh_graph(rows, "urn:kb:", {"kb": "urn:kb:"}) is False
        assert store.refresh_graph(rows, "urn:kb:", {"x": "urn:kb:"}) is True
        assert json.loads(store.read_state("graph_prefixes")) == {"x": "urn:kb:"}
        assert store.refresh_graph(None) is True
        assert store.read_state("graph_prefixes") is None


# The answers on documents before a memory of notes existed (#176). The file was
# written by the release before it: a difference is a change for every user.
DOCUMENT_ANSWERS = Path(__file__).parent / "fixtures" / "document_answers.json"
DOCUMENT_FIELDS = ["product: $.product.name", "audience: $.audience[*]"]


def _document_answers(store: VectorStore, questions: list[str]) -> dict[str, list]:
    return {
        question: [
            [hit.chunk.chunk_id, round(hit.score, 10), hit.vector_rank, hit.text_rank]
            for hit in store.query(question, top_k=10)
        ]
        for question in questions
    }


@pytest.mark.requirement("176-agentic-memory", "FR-028")
@pytest.mark.parametrize("bm25", [False, True])
def test_the_answers_on_documents_do_not_change(tmp_path, tagged_folder, bm25):
    expected = json.loads(DOCUMENT_ANSWERS.read_text("utf-8"))[f"bm25={bm25}"]
    settings = Settings(
        db_path=str(tmp_path / "documents.duckdb"),
        backend="hashing",
        prefix_fields=DOCUMENT_FIELDS,
        bm25=bm25,
    )
    with VectorStore(settings=settings) as store:
        index_folder(store, tagged_folder)
        assert len(expected) == 20
        assert _document_answers(store, list(expected)) == expected


# Notes of the memory (#176)


def _memory_store(root: Path, **options) -> VectorStore:
    settings = Settings(
        db_path=str(root / "notes.duckdb"),
        backend="hashing",
        manifest=memory_base(root),
        **options,
    )
    return VectorStore(settings=settings)


def _note_chunk(**changes) -> Chunk:
    note = stored(new_note(**changes))
    path = write_note(Path(tempfile.mkdtemp()), note)
    return Chunk(
        chunk_id=f"memory/{note.id}.md:0",
        text=note.text,
        title=note.title,
        locator=f"file://memory/{note.id}.md",
        metadata=read_note(path).metadata,
    )


@pytest.mark.requirement("176-agentic-memory", "FR-028")
@pytest.mark.parametrize("bm25", [False, True])
def test_a_memory_without_notes_does_not_change_the_answers(
    tmp_path, tagged_folder, bm25
):
    expected = json.loads(DOCUMENT_ANSWERS.read_text("utf-8"))[f"bm25={bm25}"]
    with _memory_store(tmp_path, prefix_fields=DOCUMENT_FIELDS, bm25=bm25) as store:
        index_folder(store, tagged_folder)
        assert _document_answers(store, list(expected)) == expected


@pytest.mark.requirement("176-agentic-memory", "FR-026")
def test_the_attributes_of_a_note_are_in_the_keyword_search(tmp_path):
    changes = {"keywords": ["zorglub", "b", "c"], "context": "About quuxly things."}
    with _memory_store(tmp_path) as store:
        store.put_vectors([_note_chunk(tags=["blorpish"], **changes)])
        for word in ("zorglub", "quuxly", "blorpish"):
            assert len(store._text_ranking(word, 5, None, None)) == 1
    # A process without the manifest builds the index again, and keeps them.
    with _store(str(tmp_path / "notes.duckdb")) as other:
        other.add_texts(["x"], ["other text"], locator="memory://x")
        assert len(other._text_ranking("zorglub", 5, None, None)) == 1


@pytest.mark.requirement("176-agentic-memory", "FR-026", "FR-028")
def test_the_attributes_of_a_note_come_before_its_embedded_text(tmp_path):
    lines = (
        "context: Delay of refunds, from the policy of 2026.\n"
        "keywords: refund, delay, consumer\n"
        "tags: billing\n\nRefunds take 30 days for consumers."
    )
    page = Chunk(chunk_id="a", text="Text", metadata={"memory": {"size": "16 GB"}})
    note = _note_chunk()
    with _memory_store(tmp_path) as store:
        assert store.embedded_texts([page, note]) == ["Text", lines]
    # A field of the manifest is not repeated.
    fields = ["labels: $.memory.tags[*]"]
    with _memory_store(tmp_path / "b", prefix_fields=fields) as store:
        head = "labels: billing\ncontext: Delay of refunds, from the policy of 2026.\n"
        assert store.embedded_texts([note])[0].startswith(head + "keywords: ")
        assert store.embedded_texts([note])[0].count("billing") == 1


@pytest.mark.requirement("176-agentic-memory", "FR-026", "FR-028")
def test_an_older_database_gets_the_column_and_embeds_nothing_again(
    tmp_path, tagged_folder
):
    path = str(tmp_path / "notes.duckdb")
    with _store(path) as store:
        index_folder(store, tagged_folder)
        store._con.execute("DROP INDEX idx_chunks_chunk_id")
        store._con.execute("DROP INDEX idx_chunks_etag")
        store._con.execute("ALTER TABLE chunks DROP COLUMN note_tags")
        store._con.execute("CREATE INDEX idx_chunks_chunk_id ON chunks (chunk_id)")
        store._con.execute("CREATE INDEX idx_chunks_etag ON chunks (etag)")
    with _memory_store(tmp_path) as store:
        report = index_folder(store, tagged_folder)
        assert (report.embedded, report.written) == (0, 0)
        store.put_vectors([_note_chunk(tags=["blorpish"])])
        assert len(store._text_ranking("blorpish", 5, None, None)) == 1


@pytest.mark.skipif(os.name == "nt", reason="the permission bits do not bind")
def test_a_read_only_database_without_the_column_is_searched(tmp_path, tagged_folder):
    path = tmp_path / "old.duckdb"
    with _store(str(path)) as store:
        index_folder(store, tagged_folder)
        store._con.execute("DROP INDEX idx_chunks_chunk_id")
        store._con.execute("DROP INDEX idx_chunks_etag")
        store._con.execute("ALTER TABLE chunks DROP COLUMN note_tags")
    path.chmod(0o444)
    with _store(str(path)) as store:
        assert store.query("refund", top_k=3)
        assert store.read_only


def test_the_projection_records_the_fields_of_notes(tmp_path):
    with _memory_store(tmp_path) as store:
        store.put_vectors([_note_chunk()])
        projection = json.loads(store.read_state("projection"))
    assert projection["fields"] == []
    assert [field["label"] for field in projection["note_fields"]] == [
        "context",
        "keywords",
        "tags",
    ]


@pytest.mark.requirement("176-agentic-memory", "FR-028")
def test_without_a_memory_a_page_like_a_note_is_a_page(tmp_path):
    note = _note_chunk()
    with VectorStore(db_path=str(tmp_path / "a.duckdb"), backend="hashing") as store:
        assert store.embedded_texts([note]) == [note.text]
        store.put_vectors([note])
        assert store._con.execute("SELECT note_tags FROM chunks").fetchall() == [("",)]
        assert store._keyword_fields() == ["text", "title"]


@pytest.mark.requirement("176-memory-tools", "FR-006")
def test_a_query_can_leave_out_the_notes_that_were_replaced(tmp_path):
    chunks = [
        _note_chunk(),
        _note_chunk(title="Second"),
        Chunk(
            chunk_id="own.md:0",
            text="Refunds take 30 days for a person.",
            locator="file://own.md",
            metadata={"memory": {"status": "retired"}},
        ),
    ]
    for chunk, name, status in zip(
        chunks, ("active", "gone"), ("active", "superseded"), strict=False
    ):
        chunk.chunk_id = name
        chunk.locator = f"file://memory/{name}.md"
        chunk.metadata["memory"] |= {"id": name, "status": status}
    with _memory_store(tmp_path) as store:
        store.put_vectors(chunks)

        def found(**options) -> set[str]:
            return {
                hit.chunk.chunk_id
                for hit in store.query("refunds take days", **options)
            }

        assert found() == {"active", "gone", "own.md:0"}
        assert found(current_notes=True) == {"active", "own.md:0"}
        notes = {"memory.id": {"exists": True}}
        assert found(current_notes=True, filter=notes) == {"active"}
        # Each ranking leaves them out, and not only their fusion.
        assert found(current_notes=True, top_k=2) == {"active", "own.md:0"}
        # The condition of a ranking of the owner is their own: the answer obeys.
        sql = "SELECT chunk_id FROM {table} ORDER BY {distance} LIMIT {top_k}"
        assert found(current_notes=True, vector_sql=sql) == {"active", "own.md:0"}


@pytest.mark.requirement("176-memory-tools", "FR-006")
def test_without_a_memory_no_page_is_a_replaced_note(db_path):
    metadata = {"memory": {"id": "a", "status": "retired"}}
    with _store(db_path) as store:
        store.add_texts(["a"], ["text"], [metadata], locator="file://memory/a.md")
        assert len(store.query("text", current_notes=True)) == 1


# A group of a saved draft in a filter (issue #181), as the MCP tools take it.


@pytest.fixture
def grouped_store(db_path):
    words = {"engine": "turbine thrust nozzle", "wing": "airfoil flap spar"}
    names = [f"{family}-{number}" for family in words for number in range(4)]
    with _store(db_path) as store:
        store.add_texts(
            [f"{name}.md:0" for name in names],
            [f"{words[name.split('-')[0]]} {name}" for name in names],
            metadatas=[
                {
                    "locator": f"file://{name}.md",
                    "cluster_group": "own",
                    "title": "attribute",
                }
                for name in names
            ],
        )
        yield store


def _families(results) -> set[str]:
    return {result.chunk.text.split()[0] for result in results}


@pytest.mark.parametrize("hybrid", [True, False])
def test_query_reads_the_groups_of_the_saved_drafts(grouped_store, hybrid):
    cluster_documents(grouped_store, groups=2)
    found = [
        _families(grouped_store.query("turbine airfoil", filter=chosen, hybrid=hybrid))
        for chosen in (
            {"cluster_group": {"eq": "categories/1"}},
            {"cluster_group": "categories/2"},
        )
    ]
    assert sorted(found, key=sorted) == [{"airfoil"}, {"turbine"}]


def test_query_vectors_filters_on_a_group(grouped_store):
    cluster_documents(grouped_store, groups=2)
    [embedding] = grouped_store.embedder.embed(["turbine"])
    chosen = {"cluster_group": {"eq": "categories/1"}}
    assert len(grouped_store.query_vectors(embedding, filter=chosen)) == 4


def test_a_group_that_does_not_exist_is_refused(grouped_store):
    chosen = {"cluster_group": {"eq": "categories/9"}}
    with pytest.raises(FilterError, match="there is no group yet"):
        grouped_store.query("turbine", filter=chosen)
    cluster_documents(grouped_store, groups=2)
    with pytest.raises(FilterError, match="unknown group 'categories/9'"):
        grouped_store.query("turbine", filter=chosen)


def test_an_attribute_named_as_a_group_is_written_with_its_path(grouped_store):
    assert len(grouped_store.query("turbine", filter={"$.cluster_group": "own"})) == 8
    assert len(grouped_store.query("turbine", filter={"title": "attribute"})) == 8
