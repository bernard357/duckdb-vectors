"""Steps of the network ingestion scenarios in ``features/`` (issue #151).

The scenarios count the walk operations (listing, directory scans, sniffs) and
the files in flight of the bounded pipeline, with the hashing embedder and a
temporary database: no network and no model download.
"""

import os
import threading
import time
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.indexing import RepositoryWalk, list_files
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
scenarios(str(FEATURES / "a-network-index-reads-each-file-once.feature"))


@pytest.fixture
def context(tmp_path):
    return {"folder": tmp_path, "calls": [], "sniffed": [], "scanned": []}


def _write_pages(folder: Path, count: int) -> None:
    for number in range(count):
        (folder / f"page-{number}.txt").write_text(
            f"# Page {number}\n\n" + ("word " * 60), encoding="utf-8"
        )


class _RecordingChunker(TextChunker):
    """TextChunker that records concurrency, hooks and threads."""

    def __init__(self, safe=True):
        super().__init__()
        self.parallel_safe = safe
        self.active = 0
        self.peak = 0
        self.hooks = []
        self.lock = threading.Lock()

    def _hook(self, name, path):
        self.hooks.append((name, threading.current_thread().name))

    def begin_file(self, path):
        self._hook("begin_file", path)

    def end_file(self, path):
        self._hook("end_file", path)

    def begin_folder(self, path):
        self._hook("begin_folder", path)

    def end_folder(self, path):
        self._hook("end_folder", path)

    def chunk_file(self, path):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(0.01)
            yield from super().chunk_file(path)
        finally:
            with self.lock:
                self.active -= 1


@given(parsers.parse("a folder of {count:d} text pages"))
def given_pages(context, monkeypatch, count):
    _write_pages(context["folder"], count)
    calls = context["calls"]
    original = FilesystemChunker.files

    def counting(self, folder, recursive=True):
        calls.append(1)
        return original(self, folder, recursive)

    monkeypatch.setattr(FilesystemChunker, "files", counting)
    sniffed = context["sniffed"]
    sniff = RepositoryWalk.content_reason

    def counting_sniff(self, path):
        sniffed.append(path)
        return sniff(self, path)

    monkeypatch.setattr(RepositoryWalk, "content_reason", counting_sniff)


@given("a folder of six text pages in three directories")
def given_pages_in_directories(context, monkeypatch):
    for name in ("one", "two", "three"):
        (context["folder"] / name).mkdir()
        (context["folder"] / name / "page.txt").write_text("text\n", encoding="utf-8")
    (context["folder"] / "root.txt").write_text("text\n", encoding="utf-8")
    scanned = context["scanned"]
    original = os.scandir

    def counting(path):
        scanned.append(Path(path))
        return original(path)

    monkeypatch.setattr(os, "scandir", counting)


@when("the folder is indexed")
def when_indexed(context):
    store = VectorStore(
        db_path=str(context["folder"].parent / "vectors.duckdb"), backend="hashing"
    )
    try:
        context["report"] = index_folder(store, context["folder"], recursive=True)
    finally:
        store.close()


@when("the folder listing is collected")
def when_listed(context):
    context["listing"] = list_files(context["folder"])


@when(parsers.parse("the folder is chunked with {workers:d} workers"))
def when_chunked(context, workers):
    chunker = _RecordingChunker()
    context["chunks"] = [
        (c.chunk_id, c.text)
        for c in chunker.chunk_folder(context["folder"], workers=workers)
    ]
    context["chunker"] = chunker


@when("the folder is chunked with 4 workers by an unsafe chunker")
def when_chunked_unsafe(context):
    chunker = _RecordingChunker(safe=False)
    list(chunker.chunk_folder(context["folder"], workers=4))
    context["chunker"] = chunker


@when("the folder is chunked with 1 worker and with 4 workers")
def when_chunked_twice(context):
    context["serial"] = [
        (c.chunk_id, c.text)
        for c in TextChunker().chunk_folder(context["folder"], workers=1)
    ]
    context["overlap"] = [
        (c.chunk_id, c.text)
        for c in TextChunker().chunk_folder(context["folder"], workers=4)
    ]


@then("the folder was listed once")
def then_listed_once(context):
    assert len(context["calls"]) == 1


@then("each directory was scanned once")
def then_directories_once(context):
    assert len(context["scanned"]) == len(set(context["scanned"]))
    assert set(context["scanned"]) == {
        context["folder"],
        context["folder"] / "one",
        context["folder"] / "two",
        context["folder"] / "three",
    }


@then("each candidate was sniffed once")
def then_sniffed_once(context):
    assert context["sniffed"]
    assert len(context["sniffed"]) == len(set(context["sniffed"]))


@then(parsers.parse("at most {workers:d} files were in flight"))
def then_at_most(context, workers):
    assert context["chunker"].peak <= workers


@then("several files were in flight")
def then_several(context):
    assert context["chunker"].peak > 1


@then("every hook ran on the main thread")
def then_hooks_main(context):
    main = threading.main_thread().name
    assert context["chunker"].hooks
    assert all(thread == main for _, thread in context["chunker"].hooks)


@then("only one file was in flight")
def then_one_in_flight(context):
    assert context["chunker"].peak == 1


@then("both runs produced the same chunks")
def then_same_chunks(context):
    assert context["overlap"] == context["serial"]
