"""Folder indexer: all-embed, zero-reembed, single-change, prune."""

import errno
import json
import os
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from development.memory_testing import (
    memory_base,
    new_note,
    stored,
    write_note,
)
from duckdb_vectors.chunkers.composite import CompositeChunker
from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.indexer import (
    EmptyFolderError,
    IndexJob,
    IndexProgress,
    index_files,
    index_folder,
    read_index_job,
    resolve_concepts,
    settle_index_job,
    write_index_job,
)
from duckdb_vectors.indexing import (
    MAX_REPORTED_SKIPS,
    RepositoryWalk,
    WalkRules,
    list_files,
)
from duckdb_vectors.locator import local_path
from duckdb_vectors.locks import file_lock
from duckdb_vectors.manifest import load_manifest
from duckdb_vectors.models import Chunk
from duckdb_vectors.notes import NoteLinks
from duckdb_vectors.store import VectorStore

FIXTURES = Path(__file__).parent / "fixtures"
TREE = FIXTURES / "chunker_tree"

DOC_A = "# Alpha\n\nAlpha body content here.\n\n## Sub\n\nSub body text.\n"
DOC_B = "# Beta\n\nBeta body content here.\n"


def _store(tmp_path):
    return VectorStore(db_path=str(tmp_path / "idx.duckdb"), backend="hashing")


def _add_text_page(writer: PdfWriter, words: str) -> None:
    """Append a page carrying ``words`` as a real embedded text layer."""
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject()
    font[NameObject("/Type")] = NameObject("/Font")
    font[NameObject("/Subtype")] = NameObject("/Type1")
    font[NameObject("/BaseFont")] = NameObject("/Helvetica")
    resources = DictionaryObject()
    fonts = DictionaryObject()
    fonts[NameObject("/F1")] = writer._add_object(font)
    resources[NameObject("/Font")] = fonts
    page[NameObject("/Resources")] = resources
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 24 Tf 72 700 Td ({words}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)


def _write_born_digital(path: Path, pages: list[str]) -> Path:
    writer = PdfWriter()
    for words in pages:
        _add_text_page(writer, words)
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


class _StubEngine:
    """Stand in for RapidOCR so born-digital tests never touch a model."""

    def __call__(self, image):  # pragma: no cover - born-digital never OCRs
        return SimpleNamespace(txts=None)


def test_first_run_embeds_all(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    (docs / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    report = index_folder(store, docs)
    assert report.files == 2
    assert report.chunks >= 3
    assert report.embedded == report.chunks
    assert report.reused == 0
    store.close()


def test_report_names_a_skipped_file_with_its_size_and_reason(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "small.md").write_text(DOC_B)
    big = docs / "big.md"
    big.write_text(DOC_A * 5)
    store = _store(tmp_path)
    report = index_folder(store, docs, rules=WalkRules(max_file_bytes=100))
    store.close()
    assert report.skipped == {"too_large": 1}
    assert len(report.skipped_files) == 1
    entry = report.skipped_files[0]
    assert entry.path == "big.md"
    assert entry.size == big.stat().st_size
    assert entry.reason == "too_large"


def test_a_multi_megabyte_markdown_document_indexes(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    closing = "The closing token is zebra quasar."
    page = docs / "book.md"
    page.write_text(
        "# Book\n\n" + ("A line of a long book.\n\n" * 150000) + closing + "\n"
    )
    assert page.stat().st_size > 1024 * 1024
    chunks = list(MarkdownChunker().chunk_file(page))
    assert closing in chunks[-1].text
    store = _store(tmp_path)
    report = index_folder(store, docs)
    store.close()
    assert report.files == 1
    assert report.skipped == {}
    assert report.chunks == len(chunks)


def test_a_multi_page_pdf_indexes_and_drops_its_running_lines(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    words = "alpha bravo charlie delta echo foxtrot golf hotel".split()
    pages = [
        f"Running header\nBody of page {n} talks about {words[n - 1]}.\nRunning footer"
        for n in range(1, 9)
    ]
    pdf = _write_born_digital(docs / "book.pdf", pages)
    chunks = list(PdfChunker().chunk_file(pdf))
    assert chunks
    assert all("Running header" not in chunk.text for chunk in chunks)
    assert all("Running footer" not in chunk.text for chunk in chunks)
    assert any("Body of page 5 talks about echo" in chunk.text for chunk in chunks)
    store = _store(tmp_path)
    report = index_folder(store, docs, chunker=PdfChunker())
    store.close()
    assert report.files == 1
    assert report.chunks == len(chunks)


def test_second_run_reuses_everything(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    store = _store(tmp_path)
    index_folder(store, docs)
    report = index_folder(store, docs)
    assert report.embedded == 0
    assert report.reused == report.chunks
    store.close()


def test_editing_one_file_reembeds_only_its_chunks(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    (docs / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    index_folder(store, docs)
    (docs / "b.md").write_text("# Beta\n\nCompletely new beta content.\n")
    report = index_folder(store, docs)
    assert report.embedded >= 1
    assert report.reused >= 1
    store.close()


def test_frontmatter_flows_through_query(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    shutil.copy(FIXTURES / "with_frontmatter.md", docs / "policy.md")
    store = _store(tmp_path)
    index_folder(store, docs)
    results = store.query("authenticate restricted documents", top_k=3)
    assert results
    hit = results[0]
    assert hit.chunk.metadata["kind"] == "policy"
    assert hit.chunk.metadata["owner"] == "alice"
    assert "section_path" in hit.chunk.metadata
    store.close()


@pytest.fixture
def indexed(tmp_path):
    """A store that holds one indexed document, and the folder it came from."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    store = _store(tmp_path)
    index_folder(store, docs)
    yield store, docs
    store.close()


def _contents(store) -> tuple:
    """What an index run may change: the chunks and the job record."""
    return store.list_vectors(), read_index_job(store)


def test_a_missing_folder_raises_and_leaves_the_index_untouched(indexed):
    """An unmounted drive must not read as a folder whose files were deleted."""
    store, docs = indexed
    before = _contents(store)
    docs.rename(docs.with_name("away"))
    with pytest.raises(FileNotFoundError, match="docs.*does not exist"):
        index_folder(store, docs)
    assert _contents(store) == before
    assert store.count() > 0


def test_a_file_given_as_the_folder_raises_and_leaves_the_index_untouched(indexed):
    store, docs = indexed
    before = _contents(store)
    with pytest.raises(NotADirectoryError, match="a.md.*is not a folder"):
        index_folder(store, docs / "a.md")
    assert _contents(store) == before


def test_a_folder_that_cannot_be_listed_raises_and_leaves_the_index_untouched(
    indexed, monkeypatch
):
    """A refused or stale mount exists, yet its files cannot be seen."""
    store, docs = indexed
    before = _contents(store)
    scandir = os.scandir

    def refuse(path="."):
        if Path(path) == docs:
            raise PermissionError(13, "Permission denied", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", refuse)
    with pytest.raises(PermissionError, match="docs.*cannot be read"):
        index_folder(store, docs)
    assert _contents(store) == before


def test_a_run_that_would_remove_every_document_is_refused(indexed):
    """An unmounted drive can leave its mount point as an empty folder."""
    store, docs = indexed
    before = store.list_vectors()
    (docs / "a.md").unlink()
    with pytest.raises(EmptyFolderError, match="docs.*holds 1 document;"):
        index_folder(store, docs)
    assert store.list_vectors() == before
    assert store.query("Alpha body")
    assert read_index_job(store).status == "failed"


def test_allow_empty_lets_the_last_document_go(indexed):
    store, docs = indexed
    (docs / "a.md").unlink()
    assert index_folder(store, docs, allow_empty=True).pruned > 0
    assert store.count() == 0


def test_an_empty_folder_is_accepted_when_no_file_is_indexed(tmp_path):
    """A new database, or one that only software fills, has nothing to lose."""
    docs = tmp_path / "docs"
    docs.mkdir()
    store = _store(tmp_path)
    store.add_texts(ids=["a"], texts=["kept"], locator="memory://a")
    assert index_folder(store, docs).pruned == 0
    assert store.count() == 1
    store.close()


def test_deleted_file_is_pruned(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    (docs / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    index_folder(store, docs)
    before = store.count()
    (docs / "b.md").unlink()
    report = index_folder(store, docs)
    assert report.pruned >= 1
    assert store.count() < before
    store.close()


def _refuse(monkeypatch, *paths: Path) -> None:
    """Make ``paths`` fail to list or to read, as on a drive that dropped."""

    def guard(path) -> None:
        if Path(path) in paths:
            raise OSError(errno.EIO, "Input/output error", str(path))

    def refuse(original):
        def call(path, *args, **kwargs):
            guard(path)
            return original(path, *args, **kwargs)

        return call

    monkeypatch.setattr(os, "scandir", refuse(os.scandir))
    for name in ("open", "read_text", "read_bytes"):
        monkeypatch.setattr(Path, name, refuse(getattr(Path, name)))


@pytest.fixture
def tree(tmp_path):
    """A store that indexed ``a.md``, ``gone.md`` and ``sub/deep/b.md``."""
    docs = tmp_path / "docs"
    (docs / "sub" / "deep").mkdir(parents=True)
    (docs / "a.md").write_text(DOC_A)
    (docs / "gone.md").write_text("# Gone\n\nSoon deleted.\n")
    (docs / "sub" / "deep" / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    index_folder(store, docs)
    yield store, docs
    store.close()


def _documents(store) -> set[str]:
    return {local_path(chunk.locator) for chunk in store.list_vectors()}


@pytest.mark.parametrize("folder", ["sub", "sub/deep"])
def test_a_sub_folder_that_cannot_be_listed_keeps_its_chunks(tree, monkeypatch, folder):
    store, docs = tree
    (docs / "gone.md").unlink()
    _refuse(monkeypatch, docs / folder)
    report = index_folder(store, docs)
    assert _documents(store) == {"a.md", "sub/deep/b.md"}
    assert report.pruned == 1
    assert report.skipped == {"unreadable": 1}
    assert [(item.path, item.reason) for item in report.skipped_files] == [
        (folder, "unreadable")
    ]


@pytest.mark.parametrize("workers", [1, 16])
def test_a_file_that_cannot_be_read_keeps_its_chunks(tree, monkeypatch, workers):
    store, docs = tree
    before = [c.chunk_id for c in store.list_vectors() if "a.md" in c.locator]
    (docs / "gone.md").unlink()
    _refuse(monkeypatch, docs / "a.md")
    report = index_folder(store, docs, workers=workers)
    assert _documents(store) == {"a.md", "sub/deep/b.md"}
    assert [c.chunk_id for c in store.list_vectors() if "a.md" in c.locator] == before
    assert report.pruned == 1
    assert [(item.path, item.reason) for item in report.skipped_files] == [
        ("a.md", "unreadable")
    ]


def test_a_drive_that_drops_during_the_run_keeps_the_index(tree, monkeypatch):
    """The folder is there when the run starts, then nothing can be listed."""
    store, docs = tree
    before = store.list_vectors()

    def dropped(*args, **kwargs):
        with monkeypatch.context() as patch:
            _refuse(patch, docs)
            return list_files(*args, **kwargs)

    monkeypatch.setattr("duckdb_vectors.chunkers.filesystem.list_files", dropped)
    report = index_folder(store, docs)
    assert store.list_vectors() == before
    assert report.pruned == 0
    assert [item.path for item in report.skipped_files] == ["."]


def test_every_file_unreadable_keeps_the_index_and_the_search(tree, monkeypatch):
    store, docs = tree
    before = _documents(store)
    _refuse(monkeypatch, *docs.rglob("*.md"))
    report = index_folder(store, docs)
    assert _documents(store) == before
    assert report.skipped == {"unreadable": 3}
    assert store.query("Beta body", top_k=1)


def test_a_file_deleted_after_a_failed_read_is_pruned_by_the_next_run(
    tree, monkeypatch
):
    store, docs = tree
    with monkeypatch.context() as patch:
        _refuse(patch, docs / "sub")
        index_folder(store, docs)
    (docs / "sub" / "deep" / "b.md").unlink()
    report = index_folder(store, docs)
    assert _documents(store) == {"a.md", "gone.md"}
    assert report.skipped == {}


@pytest.mark.parametrize("workers", [1, 16])
def test_a_corrupt_file_keeps_its_chunks_until_it_is_deleted(tmp_path, workers):
    docs = tmp_path / "docs"
    docs.mkdir()
    pdf = _write_born_digital(
        docs / "paper.pdf", [f"Body of page {n} talks about cedar." for n in (1, 2)]
    )
    store = _store(tmp_path)
    chunker = PdfChunker()
    chunker._engine = _StubEngine()
    index_folder(store, docs, chunker=chunker, workers=workers)
    before = store.list_vectors()
    pdf.write_bytes(b"%PDF-1.4 truncated")
    report = index_folder(store, docs, chunker=chunker, workers=workers)
    assert store.list_vectors() == before != []
    assert [item.path for item in report.skipped_files] == ["paper.pdf"]
    pdf.unlink()
    report = index_folder(store, docs, chunker=chunker, allow_empty=True)
    assert report.pruned == len(before)
    assert store.count() == 0
    store.close()


def test_an_excluded_file_is_pruned_even_in_an_unreadable_folder(tree, monkeypatch):
    store, docs = tree
    _refuse(monkeypatch, docs / "sub")
    index_folder(store, docs, exclude=[docs / "sub" / "deep"])
    assert _documents(store) == {"a.md", "gone.md"}


def test_an_ignored_folder_that_cannot_be_listed_is_not_reported(tree, monkeypatch):
    store, docs = tree
    (docs / "node_modules").mkdir()
    _refuse(monkeypatch, docs / "node_modules")
    assert index_folder(store, docs).skipped == {}


def test_an_unreadable_file_is_named_when_the_report_is_full(tree, monkeypatch):
    store, docs = tree
    for number in range(MAX_REPORTED_SKIPS + 5):
        (docs / f"b{number}.txt").write_bytes(b"\x00")
    _refuse(monkeypatch, docs / "sub", docs / "gone.md")
    report = index_folder(store, docs)
    assert len(report.skipped_files) == MAX_REPORTED_SKIPS
    unreadable = [i.path for i in report.skipped_files if i.reason == "unreadable"]
    assert unreadable == ["sub", "gone.md"]
    assert report.skipped == {"binary": MAX_REPORTED_SKIPS + 5, "unreadable": 2}


def test_kept_chunks_follow_a_change_of_embedding_model(tmp_path, monkeypatch):
    """No vector of the previous model may stay under the new model's record."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    (docs / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    index_folder(store, docs)
    before = {chunk.chunk_id: chunk.etag for chunk in store.list_vectors()}
    monkeypatch.setattr(
        type(store.embedder), "model_identifier", "hashing-next", raising=False
    )
    _refuse(monkeypatch, docs / "b.md")
    index_folder(store, docs)
    after = {chunk.chunk_id: chunk.etag for chunk in store.list_vectors()}
    assert after.keys() == before.keys()
    assert all(after[key] != before[key] for key in before)
    assert not store.changing_embedding_model()
    store.close()


def test_kept_chunks_stay_in_the_concept_graph(skos_kb, monkeypatch):
    from duckdb_vectors.annotation.skos import apply_subjects
    from duckdb_vectors.skos import load_scheme

    apply_subjects(skos_kb, load_scheme(skos_kb / ".skos.ttl"))
    store, _ = _skos_index(skos_kb)
    query = "SELECT * FROM chunk_subjects ORDER BY ALL"
    before = store._con.execute(query).fetchall()
    store.close()
    _refuse(monkeypatch, *skos_kb.rglob("*.md"))
    store, _ = _skos_index(skos_kb)
    assert store._con.execute(query).fetchall() == before != []
    store.close()


def _stored_rows(store):
    return store._con.execute(
        "SELECT chunk_id, locator, position, title FROM chunks ORDER BY chunk_id"
    ).fetchall()


def test_a_folder_run_keeps_a_memory_document(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\nSome text here.\n", encoding="utf-8")
    store = _store(tmp_path)
    store.add_texts(
        ids=["mem:0"], texts=["injected text"], locator="memory://skills/rotate"
    )
    index_folder(store, docs)

    kept = store._con.execute(
        "SELECT chunk_id FROM chunks WHERE locator = 'memory://skills/rotate'"
    ).fetchall()
    assert kept == [("mem:0",)]

    (docs / "a.md").unlink()
    index_folder(store, docs, allow_empty=True)
    rows = store._con.execute("SELECT chunk_id, locator FROM chunks").fetchall()
    assert rows == [("mem:0", "memory://skills/rotate")]
    store.close()


def test_the_document_locator_is_projected_beside_the_path(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\nSome text here.\n", encoding="utf-8")
    store = _store(tmp_path)
    index_folder(store, docs)
    (metadata,) = store._con.execute("SELECT metadata FROM chunks").fetchone()
    document = json.loads(metadata)["document"]
    assert document["locator"] == "file://a.md"
    assert document["path"] == "a"
    store.close()


def test_markdown_tree_indexing_is_stable(tmp_path):
    """Byte-identical regression guard: chunker-driven walk over a nested tree.

    Locks the concrete chunk ids and sources the folder walk produces, then
    exercises re-index reuse, single-file re-embed, and prune so the refactor
    cannot silently change indexing behavior. The text chunker claims
    ``sub/notes.txt``, so it is part of the walk too.
    """
    docs = tmp_path / "docs"
    shutil.copytree(TREE, docs)
    store = _store(tmp_path)

    report = index_folder(store, docs, recursive=True)
    assert report.files == 6
    rows = _stored_rows(store)
    ids = [row[0] for row in rows]
    sources = [row[1] for row in rows]
    assert ids == [
        "aaa.md:0",
        "sub/deeper/leaf.md:0",
        "sub/nested.md:0",
        "sub/notes.txt:0",
        "top.md:0",
        "zebra.md:0",
    ]
    assert sources == [
        "file://aaa.md",
        "file://sub/deeper/leaf.md",
        "file://sub/nested.md",
        "file://sub/notes.txt",
        "file://top.md",
        "file://zebra.md",
    ]
    assert all(row[2] == 0 for row in rows)
    assert report.chunks == 6
    assert report.embedded == report.chunks
    assert report.reused == 0

    rerun = index_folder(store, docs, recursive=True)
    assert rerun.files == 6
    assert rerun.chunks == 6
    assert rerun.embedded == 0
    assert rerun.reused == rerun.chunks
    assert _stored_rows(store) == rows

    (docs / "sub" / "nested.md").write_text(
        "# Nested\n\nCompletely new nested body content here.\n"
    )
    edited = index_folder(store, docs, recursive=True)
    assert edited.embedded >= 1
    assert edited.reused >= 1

    (docs / "sub" / "deeper" / "leaf.md").unlink()
    pruned = index_folder(store, docs, recursive=True)
    assert pruned.files == 5
    assert pruned.pruned >= 1
    remaining = {row[1] for row in _stored_rows(store)}
    assert "sub/deeper/leaf.md" not in remaining
    store.close()


def test_default_chunker_is_composite_over_mixed_folder(tmp_path, monkeypatch):
    """With no explicit ``chunker``, ``index_folder`` dispatches through the
    composite chunker, indexing both a ``.md`` and a ``.pdf`` file in one pass.

    The PDF members' OCR engine is stubbed so born-digital pages never download
    a model; the mixed folder carries one markdown file and one born-digital
    PDF.
    """
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    _write_born_digital(
        docs / "b.pdf",
        ["Alpha content for the first page", "Beta content for the second page"],
    )

    original = CompositeChunker.begin_indexing

    def _stub_begin(self) -> None:
        for member in self._chunkers:
            if isinstance(member, PdfChunker):
                member._engine = _StubEngine()
        original(self)

    monkeypatch.setattr(CompositeChunker, "begin_indexing", _stub_begin)

    store = _store(tmp_path)
    report = index_folder(store, docs, recursive=True)
    sources = {row[1] for row in _stored_rows(store)}
    assert "file://a.md" in sources
    assert "file://b.pdf" in sources
    assert report.files == 2
    store.close()


def _stamps(store):
    return store._con.execute(
        "SELECT chunk_id, stamped_at FROM chunks ORDER BY chunk_id"
    ).fetchall()


def test_unchanged_reindex_writes_nothing(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    (docs / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    first = index_folder(store, docs)
    assert first.written == first.chunks
    before = _stamps(store)
    second = index_folder(store, docs)
    assert second.written == 0
    assert second.pruned == 0
    assert second.embedded == 0
    assert _stamps(store) == before
    store.close()


def test_frontmatter_only_edit_rewrites_metadata_without_reembedding(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    body = "# Policy\n\nRestricted documents require authentication.\n"
    (docs / "policy.md").write_text("---\nkind: draft\n---\n" + body)
    store = _store(tmp_path)
    index_folder(store, docs)
    (docs / "policy.md").write_text("---\nkind: final\n---\n" + body)
    report = index_folder(store, docs)
    assert report.embedded == 0
    assert report.written >= 1
    hit = store.query("restricted documents authentication", top_k=1)[0]
    assert hit.chunk.metadata["kind"] == "final"
    store.close()


def _marker(store):
    row = store._con.execute(
        "SELECT value FROM index_state WHERE key = 'keyword_index'"
    ).fetchone()
    return row[0] if row else None


def test_index_folder_leaves_keyword_index_current(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(DOC_A)
    store = _store(tmp_path)
    index_folder(store, docs)
    assert _marker(store) == "current"

    calls = [0]
    original = VectorStore._rebuild_fts

    def counting(self):
        calls[0] += 1
        original(self)

    monkeypatch.setattr(VectorStore, "_rebuild_fts", counting)
    report = index_folder(store, docs)
    assert report.written == 0
    assert calls[0] == 0
    assert _marker(store) == "current"
    store.close()
    assert calls[0] == 0


def test_indexing_again_replaces_a_keyword_index_without_digits(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Codes\n\nThe gateway answers E404.\n")
    store = _store(tmp_path)
    index_folder(store, docs)
    store._con.execute(
        "PRAGMA create_fts_index('chunks', 'chunk_id', 'text', 'title', "
        "stemmer = 'none', stopwords = 'none', overwrite = 1)"
    )
    assert store._text_ranking("E500", 5, None, None)
    report = index_folder(store, docs)
    assert report.written == 0
    assert store._text_ranking("E404", 5, None, None)
    assert store._text_ranking("E500", 5, None, None) == []
    store.close()


DATED = "---\nstarted: 2026-05-30\n---\n# Run\n\nDecommissioning run text.\n"


def test_dated_frontmatter_indexes_and_reindex_is_write_free(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "plain.md").write_text(DOC_B)
    (docs / "run.md").write_text(DATED)
    store = _store(tmp_path)
    first = index_folder(store, docs)
    assert first.written == first.chunks
    before = _stamps(store)
    second = index_folder(store, docs)
    assert second.written == 0
    assert _stamps(store) == before
    store.close()


def test_edit_of_dated_page_rewrites_only_its_chunks(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "plain.md").write_text(DOC_B)
    (docs / "run.md").write_text(DATED)
    store = _store(tmp_path)
    index_folder(store, docs)
    before = dict(_stamps(store))
    (docs / "run.md").write_text(DATED + "\nOne more line.\n")
    report = index_folder(store, docs)
    after = dict(_stamps(store))
    assert report.written >= 1
    for chunk_id, stamp in before.items():
        if chunk_id.startswith("plain.md"):
            assert after[chunk_id] == stamp
    store.close()


def test_dated_page_is_found_by_its_date_text(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "plain.md").write_text(DOC_B)
    (docs / "run.md").write_text(DATED)
    store = _store(tmp_path)
    index_folder(store, docs)
    hits = store.query("decommissioning run", top_k=5, filter={"started": "2026-05-30"})
    assert hits
    assert all(local_path(hit.chunk.locator).endswith("run.md") for hit in hits)
    store.close()


SECTIONED_PAGE = """---
title: Guide
sections:
  guide/setup:
    context: {setup}
  guide/usage:
    context: How to call the Cedar API once it is set up.
---
# Guide

## Setup

Install the package and set the key.

## Usage

Call the endpoint with the key.
"""


def _tagged_store(tmp_path):
    from duckdb_vectors.config import Settings

    settings = Settings(
        db_path=str(tmp_path / "idx.duckdb"),
        backend="hashing",
        prefix_fields=["context: $.context"],
    )
    return VectorStore(settings=settings)


def test_editing_one_section_context_reembeds_only_that_section(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    page = docs / "guide.md"
    page.write_text(SECTIONED_PAGE.format(setup="How to install Cedar."))
    (docs / "other.md").write_text(DOC_B)
    store = _tagged_store(tmp_path)
    first = index_folder(store, docs)
    assert first.embedded == first.chunks
    page.write_text(SECTIONED_PAGE.format(setup="How to install Cedar on Linux."))
    second = index_folder(store, docs)
    # Only the setup section's chunk carries the edited context.
    assert second.embedded == 1
    assert second.written == 1
    assert second.reused == second.chunks - 1
    hit = store._con.execute(
        "SELECT json_extract_string(metadata, '$.context') FROM chunks "
        "WHERE json_extract_string(metadata, '$.section_path') = 'guide/setup'"
    ).fetchone()
    assert hit == ("How to install Cedar on Linux.",)
    store.close()


def test_section_context_edit_without_tags_rewrites_metadata_only(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    page = docs / "guide.md"
    page.write_text(SECTIONED_PAGE.format(setup="How to install Cedar."))
    store = _store(tmp_path)
    index_folder(store, docs)
    page.write_text(SECTIONED_PAGE.format(setup="How to install Cedar on Linux."))
    report = index_folder(store, docs)
    assert report.embedded == 0
    assert report.written == 1
    store.close()


def _rows(store):
    columns = [
        row[0]
        for row in store._con.execute("DESCRIBE chunks").fetchall()
        if row[0] != "stamped_at"
    ]
    return store._con.execute(
        f"SELECT {', '.join(columns)} FROM chunks ORDER BY chunk_id"
    ).fetchall()


def test_empty_sections_map_indexes_like_a_page_without_it(tmp_path):
    """The ``sections`` key adds nothing when it holds nothing.

    Checked once against the code before ``sections`` existed (commit 3ebf8a3):
    the rows of ``fixtures/tagged``, ``tests/fixtures/chunker_tree`` and
    ``documentation`` were identical, vectors included.
    """
    body = "---\ntitle: Guide\n{extra}---\n# Guide\n\n## Setup\n\nInstall it.\n"
    rows = []
    for name, extra in (("plain", ""), ("empty", "sections: {}\n")):
        docs = tmp_path / name / "docs"
        docs.mkdir(parents=True)
        (docs / "guide.md").write_text(body.format(extra=extra))
        shutil.copy(FIXTURES / "with_frontmatter.md", docs / "policy.md")
        store = VectorStore(
            db_path=str(tmp_path / name / "i.duckdb"), backend="hashing"
        )
        index_folder(store, docs)
        rows.append(_rows(store))
        store.close()
    assert rows[0] == rows[1]


def _chunk_rows(store):
    return store._con.execute(
        "SELECT chunk_id, etag, text, metadata FROM chunks ORDER BY chunk_id"
    ).fetchall()


def test_an_index_without_sidematter_files_stores_the_same_metadata(tmp_path):
    from duckdb_vectors.chunkers.markdown import MarkdownChunker

    docs = tmp_path / "docs"
    docs.mkdir()
    text = SECTIONED_PAGE.format(setup="How to install Cedar.")
    (docs / "guide.md").write_text(text)
    store = _tagged_store(tmp_path)
    index_folder(store, docs)
    expected = {c.chunk_id: c.metadata for c in MarkdownChunker().chunk_folder(docs)}
    stored = {row[0]: json.loads(row[3]) for row in _chunk_rows(store)}
    assert stored == expected
    store.close()


def test_editing_a_sidematter_reembeds_only_the_chunks_whose_tags_changed(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text(PLAIN_PAGE)
    side = docs / "guide.md.sidematter.yaml"
    side.write_text("sections:\n  guide/setup:\n    context: Install Cedar.\n")
    (docs / "other.md").write_text(DOC_B)
    store = _tagged_store(tmp_path)
    first = index_folder(store, docs)
    assert first.embedded == first.chunks
    side.write_text("sections:\n  guide/setup:\n    context: Install Cedar on Linux.\n")
    second = index_folder(store, docs)
    assert second.embedded == 1 and second.written == 1
    assert second.reused == second.chunks - 1
    third = index_folder(store, docs)
    assert third.embedded == 0 and third.written == 0
    side.unlink()
    removed = index_folder(store, docs)
    assert removed.embedded == 1
    store.close()


PLAIN_PAGE = "# Guide\n\n## Setup\n\nInstall the package.\n\n## Usage\n\nCall it.\n"


def _skos_index(folder, manifest=".duckdb-vectors.yaml"):
    from duckdb_vectors.config import Settings

    store = VectorStore(settings=Settings(manifest=folder / manifest))
    return store, index_folder(store, folder, recursive=True)


def test_an_unknown_subject_is_kept_and_reported_once_per_document(skos_kb, caplog):
    from duckdb_vectors.skos import load_scheme

    chunks = [
        Chunk(
            chunk_id=f"a.md:{n}",
            text="text",
            locator="file://a.md",
            position=n,
            metadata={"skos": {"subject": ["kb:duckdb", "kb:nowhere"]}},
        )
        for n in range(2)
    ]
    resolve_concepts(chunks, load_scheme(skos_kb / ".skos.ttl"))
    assert chunks[0].metadata["skos"]["subject"] == ["kb:duckdb", "kb:nowhere"]
    assert [record.getMessage() for record in caplog.records] == [
        "file://a.md: subjects not in the SKOS scheme: kb:nowhere"
    ]


def test_graph_tables_are_written_once_then_dropped_without_a_scheme(skos_kb):
    from duckdb_vectors.annotation.skos import apply_subjects
    from duckdb_vectors.skos import load_scheme

    apply_subjects(skos_kb, load_scheme(skos_kb / ".skos.ttl"))
    store, _ = _skos_index(skos_kb)
    try:
        stored = store._state("graph")
        assert stored and store.graph_namespace() == "urn:local:fixture:"
        assert store.refresh_graph(None) is True
        assert store.graph_namespace() is None
        tables = {row[0] for row in store._con.execute("SHOW TABLES").fetchall()}
        assert not tables & {"concepts", "concept_edges", "chunk_subjects"}
        assert store.refresh_graph(None) is False
    finally:
        store.close()
    store, report = _skos_index(skos_kb)
    try:
        assert report.written == 0 and store._state("graph") == stored
    finally:
        store.close()


def test_pdf_chunks_union_document_and_page_subjects(skos_kb):
    from duckdb_vectors.annotation.skos import apply_subjects
    from duckdb_vectors.chunkers.sidematter import read_sidematter
    from duckdb_vectors.skos import load_scheme

    pdf = skos_kb / "devops.pdf"
    shutil.copy(
        Path(__file__).parent.parent
        / "fixtures"
        / "pdf"
        / "20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf",
        pdf,
    )
    (skos_kb / "devops.pdf.sidematter.yaml").write_text(
        "skos:\n  subject: [kb:practice]\n"
    )
    apply_subjects(skos_kb, load_scheme(skos_kb / ".skos.ttl"))
    assert read_sidematter(pdf)["skos"] == {"subject": ["kb:practice"]}
    chunks = list(PdfChunker().chunk_file(pdf))
    first = next(chunk for chunk in chunks if chunk.metadata["page"] == 1)
    assert first.metadata["skos"]["subject"] == ["kb:practice", "kb:devops"]


def _three_docs(tmp_path) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
    (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
    (docs / "c.md").write_text("# Gamma\n\nA lazy dog sleeps all day.\n")
    return docs


def test_progress_is_reported_after_each_batch(tmp_path):
    docs = _three_docs(tmp_path)
    seen: list[IndexProgress] = []
    store = _store(tmp_path)
    try:
        report = index_folder(store, docs, batch_size=1, progress=seen.append)
    finally:
        store.close()
    assert [item.files_done for item in seen] == [0, 1, 2, 3]
    assert {item.files_total for item in seen} == {3}
    assert seen[-1].chunks == report.chunks
    assert seen[-1].embedded == report.embedded
    assert seen[-1].reused == report.reused == 0


def test_a_finished_batch_is_searchable_before_the_run_ends(tmp_path):
    docs = _three_docs(tmp_path)
    db = str(tmp_path / "idx.duckdb")
    counts: list[int] = []

    def look(_: IndexProgress) -> None:
        reader = VectorStore(db_path=db, backend="hashing")
        try:
            counts.append(reader.count())
        finally:
            reader.close()

    store = VectorStore(db_path=db, backend="hashing")
    try:
        index_folder(store, docs, batch_size=1, progress=look)
    finally:
        store.close()
    assert counts[0] == 0
    assert counts[1] > 0
    assert counts == sorted(counts)
    assert counts[0] < counts[-1]


def test_batched_indexing_prunes_and_reuses_like_one_batch(tmp_path):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)
    try:
        first = index_folder(store, docs, batch_size=1)
        (docs / "c.md").unlink()
        second = index_folder(store, docs, batch_size=1)
        assert second.embedded == 0
        assert second.written == 0
        assert second.pruned == first.chunks - second.chunks > 0
        assert {local_path(chunk.locator) for chunk in store.list_vectors()} == {
            "a.md",
            "b.md",
        }
    finally:
        store.close()


def test_a_run_persists_its_job_record(tmp_path):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)
    try:
        report = index_folder(store, docs)
        job = read_index_job(store)
    finally:
        store.close()
    assert job is not None
    assert job.version == 1
    assert job.status == "succeeded"
    assert job.folder == str(docs)
    assert job.files_done == job.files_total == report.files
    assert (job.chunks, job.embedded, job.reused) == (
        report.chunks,
        report.embedded,
        report.reused,
    )
    assert job.error is None


def test_a_cancelled_run_keeps_the_written_batches(tmp_path):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)
    try:
        index_folder(store, docs)
        before = store.count()
        (docs / "d.md").write_text("# Delta\n\nZebra crossing.\n")
        seen = []

        def stop(progress):
            seen.append(progress)
            return False

        report = index_folder(store, docs, progress=stop, batch_size=1)
        job = read_index_job(store)
        assert job.status == "cancelled"
        assert report.files == 0
        assert store.count() == before
    finally:
        store.close()
    assert len(seen) == 1


def test_a_stale_running_record_is_settled_to_interrupted(tmp_path):
    store = _store(tmp_path)
    try:
        write_index_job(
            store,
            IndexJob(run_id="gone", folder="old", started_at="x", updated_at="x"),
        )
        job = settle_index_job(store)
        assert job.status == "interrupted"
        assert read_index_job(store).status == "interrupted"
    finally:
        store.close()


def test_a_failed_run_is_recorded(tmp_path):
    class Exploding:
        def chunk_folder(self, folder, recursive=True):
            raise RuntimeError("boom")

        def begin_indexing(self):
            pass

        def end_indexing(self):
            pass

    store = _store(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="boom"):
            index_folder(store, tmp_path, chunker=Exploding())
        job = read_index_job(store)
    finally:
        store.close()
    assert job.status == "failed"
    assert "RuntimeError: boom" in job.error


def test_a_corrupt_job_record_is_reported_as_interrupted(tmp_path):
    store = _store(tmp_path)
    try:
        store.write_state("index_job", "{not json")
        job = read_index_job(store)
        settled = settle_index_job(store)
    finally:
        store.close()
    assert job.status == "interrupted"
    assert "unreadable index job record" in job.error
    assert settled.status == "interrupted"


def test_an_active_run_is_not_settled(tmp_path):
    docs = _three_docs(tmp_path)
    db = str(tmp_path / "idx.duckdb")
    store = VectorStore(db_path=db, backend="hashing")
    seen = []

    def inspect(progress):
        reader = VectorStore(db_path=db, backend="hashing")
        try:
            seen.append(settle_index_job(reader).status)
        finally:
            reader.close()
        return False

    try:
        index_folder(store, docs, progress=inspect, batch_size=1)
    finally:
        store.close()
    assert seen == ["running"]


def test_a_keyboard_interrupt_is_recorded_as_cancelled(tmp_path, monkeypatch):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("duckdb_vectors.indexer._write_batch", interrupt)
    try:
        with pytest.raises(KeyboardInterrupt):
            index_folder(store, docs, batch_size=1)
        job = read_index_job(store)
    finally:
        store.close()
    assert job.status == "cancelled"
    assert job.error == "cancelled"


class _SlowReader(FilesystemChunker):
    """Reads ``c.md`` slowly in a read-ahead worker, and notes at the end of
    the run whether that worker was still reading."""

    parallel_safe = True

    def __init__(self):
        self.reading = threading.Event()
        self.ended = threading.Event()
        self.done = threading.Event()
        self.busy_at_end = None

    def handles(self, path):
        return path.suffix == ".md"

    def chunk_file(self, path):
        if path.name == "c.md":
            self.reading.set()
            self.ended.wait(0.5)
            self.done.set()
        yield Chunk(chunk_id="", text=path.name, position=0)

    def end_indexing(self):
        self.busy_at_end = not self.done.is_set()
        self.ended.set()
        if self.busy_at_end:
            raise RuntimeError("connection is busy with another call")


def test_an_interrupted_run_waits_for_its_readers(tmp_path, monkeypatch):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)
    chunker = _SlowReader()

    def interrupt(*args, **kwargs):
        assert chunker.reading.wait(10)
        raise KeyboardInterrupt

    monkeypatch.setattr("duckdb_vectors.indexer._write_batch", interrupt)
    try:
        with pytest.raises(KeyboardInterrupt):
            index_folder(store, docs, chunker=chunker, batch_size=1)
        job = read_index_job(store)
    finally:
        store.close()
    assert chunker.busy_at_end is False
    assert job.status == "cancelled"


def test_a_run_stopped_by_progress_waits_for_its_readers(tmp_path):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)
    chunker = _SlowReader()

    def stop(progress):
        return progress.files_done == 0 or not chunker.reading.wait(10)

    try:
        index_folder(store, docs, chunker=chunker, progress=stop, batch_size=1)
        job = read_index_job(store)
    finally:
        store.close()
    assert chunker.busy_at_end is False
    assert job.status == "cancelled"


def test_a_rerun_after_cancellation_completes(tmp_path):
    docs = _three_docs(tmp_path)
    store = _store(tmp_path)
    try:
        index_folder(store, docs)
        (docs / "d.md").write_text("# Delta\n\nZebra crossing.\n")
        index_folder(store, docs, progress=lambda progress: False, batch_size=1)
        report = index_folder(store, docs, batch_size=1)
        job = read_index_job(store)
        sources = {local_path(chunk.locator) for chunk in store.list_vectors()}
    finally:
        store.close()
    assert job.status == "succeeded"
    assert report.embedded >= 1
    assert report.reused >= 3
    assert sources == {"a.md", "b.md", "c.md", "d.md"}


def test_an_unknown_job_version_is_reported_as_interrupted(tmp_path):
    store = _store(tmp_path)
    try:
        store.write_state("index_job", json.dumps({"version": 99, "status": "running"}))
        job = read_index_job(store)
    finally:
        store.close()
    assert job.status == "interrupted"
    assert job.version == 99
    assert "unsupported index job version: 99" in job.error


def test_index_walks_the_folder_once(tmp_path, monkeypatch):
    calls = []
    original = FilesystemChunker.files

    def counting(self, folder, recursive=True):
        calls.append((Path(folder), recursive))
        return original(self, folder, recursive)

    monkeypatch.setattr(FilesystemChunker, "files", counting)
    store = _store(tmp_path)
    try:
        index_folder(store, TREE, recursive=True)
    finally:
        store.close()
    assert len(calls) == 1


def test_index_sniffs_each_candidate_once(tmp_path, monkeypatch):
    sniffed = []
    original = RepositoryWalk.content_reason

    def counting(self, path):
        sniffed.append(path)
        return original(self, path)

    monkeypatch.setattr(RepositoryWalk, "content_reason", counting)
    store = _store(tmp_path)
    try:
        index_folder(store, TREE, recursive=True)
    finally:
        store.close()
    assert sniffed
    assert len(sniffed) == len(set(sniffed))


def test_workers_must_be_positive(tmp_path):
    store = _store(tmp_path)
    try:
        with pytest.raises(ValueError):
            index_folder(store, TREE, workers=0)
    finally:
        store.close()


def test_worker_count_does_not_change_the_index(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    for number in range(6):
        (folder / f"page-{number}.txt").write_text(
            f"# Page {number}\n\n" + ("word " * 120), encoding="utf-8"
        )
    results = {}
    for workers in (1, 16):
        work = tmp_path / f"w{workers}"
        work.mkdir()
        store = VectorStore(db_path=str(work / "idx.duckdb"), backend="hashing")
        try:
            index_folder(store, folder, chunker=TextChunker(), workers=workers)
            results[workers] = store._con.execute(
                "SELECT chunk_id, etag, locator, position, title, metadata "
                "FROM chunks ORDER BY chunk_id"
            ).fetchall()
        finally:
            store.close()
    assert results[1] == results[16]


def test_settling_reads_the_record_once(tmp_path):
    """A running job rewrites its record: a second read must not look like a change."""
    from duckdb_vectors import indexer

    job = indexer.IndexJob(status="running", run_id="live")

    class Store:
        read_only = False
        reads = 0

        def read_state(self, key):
            self.reads += 1
            return job.model_copy(update={"chunks": self.reads}).model_dump_json()

        def write_state(self, key, value):
            raise AssertionError("the record of a running job was overwritten")

    indexer._ACTIVE_RUNS.add("live")
    try:
        store = Store()
        assert settle_index_job(store).status == "running"
        assert store.reads == 1
    finally:
        indexer._ACTIVE_RUNS.discard("live")


def test_the_record_starts_with_the_time_of_the_chunks(tmp_path, monkeypatch):
    """A slow listing of the folder must not put the start after the chunks."""
    from duckdb_vectors.chunkers.filesystem import FilesystemChunker
    from duckdb_vectors.indexer import read_index_job

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("# A\n\ntext\n")
    listed = FilesystemChunker.files

    def slowly(self, *arguments, **options):
        time.sleep(1.1)
        return listed(self, *arguments, **options)

    monkeypatch.setattr(FilesystemChunker, "files", slowly)
    with VectorStore(db_path=str(tmp_path / "s.duckdb"), backend="hashing") as store:
        index_folder(store, tmp_path / "docs")
        started = datetime.fromisoformat(read_index_job(store).started_at)
        (stamp,) = store._con.execute("SELECT max(stamped_at) FROM chunks").fetchone()
    assert started.replace(tzinfo=None) <= stamp


# Notes of the memory (#176)


def _memory(tmp_path, **options):
    manifest = memory_base(tmp_path, **options)
    return VectorStore(manifest=manifest), Path(manifest.pages)


@pytest.mark.requirement("176-agentic-memory", "FR-001", "FR-021", "FR-026", "FR-032")
def test_notes_written_by_hand_are_found_by_their_attributes(tmp_path, caplog):
    store, pages = _memory(tmp_path)
    write_note(pages / "memory", stored(new_note(keywords=["zorglub", "b", "c"])))
    (pages / "memory" / "README.md").write_text("# Memory\n\nHow we use it.\n")
    with store:
        report = index_folder(store, pages)
        assert report.chunks == 3
        assert report.skipped == {"invalid_note": 1}
        assert [(f.path, f.reason) for f in report.skipped_files] == [
            ("memory/README.md", "invalid_note")
        ]
        assert "memory/README.md" in caplog.text.replace("\\", "/")
        assert "memory.id" in caplog.text
        best = store.query("zorglub")[0].chunk
        assert best.locator == "file://memory/20261227-refund-delay.md"
        again = index_folder(store, pages)
        assert (again.embedded, again.written, again.pruned) == (0, 0, 0)


@pytest.mark.requirement("176-agentic-memory", "FR-032")
def test_a_note_that_becomes_invalid_leaves_the_search(tmp_path):
    store, pages = _memory(tmp_path)
    path = write_note(pages / "memory", stored(new_note()))
    with store:
        index_folder(store, pages)
        path.write_text("Only text.\n")
        report = index_folder(store, pages)
        assert (report.pruned, report.skipped) == (1, {"invalid_note": 1})


@pytest.mark.requirement("176-agentic-memory", "FR-027")
def test_notes_are_filtered_and_their_links_are_not_followed(tmp_path):
    store, pages = _memory(tmp_path)
    old = stored(new_note(kind="episodic", tags=["old"]), id="old", status="superseded")
    links = NoteLinks(supersedes=["old"])
    new = stored(
        new_note(text="Refunds take 14 days.", links=links, observed="2026-12-20"),
        id="new",
    )
    write_note(pages / "memory", old)
    write_note(pages / "memory", new)
    with store:
        index_folder(store, pages)

        def found(filter: dict) -> set[str]:
            hits = store.query("refunds", filter=filter)
            return {hit.chunk.metadata["memory"]["id"] for hit in hits}

        assert found({"memory.kind": "semantic"}) == {"new"}
        assert found({"memory.tags": "old"}) == {"old"}
        assert found({"memory.status": "active"}) == {"new"}
        assert found({"memory.created": {"gte": "2026-12-27"}}) == {"new", "old"}
        assert found({"memory.created": {"lt": "2026-12-27"}}) == set()
        assert found({"memory.observed": {"gte": "2026-12-01"}}) == {"new"}
        assert found({"memory.links.supersedes": "old"}) == {"new"}


def _rows(store):
    return store._con.execute(
        "SELECT chunk_id, text, title, locator, position, metadata, etag, tags, "
        "note_tags FROM chunks ORDER BY chunk_id"
    ).fetchall()


@pytest.mark.requirement("176-agentic-memory", "FR-025")
def test_some_files_are_indexed_as_a_full_run_does(tmp_path):
    store, pages = _memory(tmp_path)
    path = write_note(pages / "memory", stored(new_note()))
    with store:
        index_folder(store, pages)
        expected = _rows(store)
    (tmp_path / "vectors.duckdb").unlink()
    with VectorStore(manifest=tmp_path) as store:
        index_files(store, pages, [pages / "backup.md", pages / "policy.md"])
        report = index_files(store, pages, [path])
        assert (report.files, report.chunks, report.written) == (1, 1, 1)
        assert _rows(store) == expected
        assert store.query("consumer")[0].chunk.locator.endswith("refund-delay.md")


@pytest.mark.requirement("176-agentic-memory", "FR-021")
def test_a_lost_database_gives_the_same_notes_and_answers(tmp_path):
    store, pages = _memory(tmp_path)
    words = ["apple", "bridge", "copper", "desert", "engine", "forest", "garden"]
    for number in range(20):
        word, other = words[number % 7], words[number // 7]
        links = NoteLinks(related=[f"note-{number - 1}"] if number else [])
        note = new_note(
            text=f"The {word} of the {other}, number {number}.",
            keywords=[word, other, f"k{number}"],
            links=links,
        )
        saved = stored(note, id=f"note-{number}", revision=number + 1)
        write_note(pages / "memory" / "2026", saved)
    questions = [f"{word} k{n}" for n, word in enumerate([*words, *words, *words[:6]])]

    def answers(store):
        return [
            [(hit.chunk.chunk_id, hit.score) for hit in store.query(question, top_k=5)]
            for question in questions
        ]

    with store:
        index_folder(store, pages)
        rows, before = _rows(store), answers(store)
    (tmp_path / "vectors.duckdb").unlink()
    with VectorStore(manifest=tmp_path) as store:
        index_folder(store, pages)
        assert len(questions) == 20
        assert _rows(store) == rows
        assert answers(store) == before


def _during(pages, change):
    """A ``progress`` that calls ``change`` once, after the first batch."""
    calls = []

    def progress(status):
        if status.files_done and not calls:
            calls.append(1)
            change()

    return progress


@pytest.mark.requirement("176-agentic-memory", "FR-030")
def test_a_note_written_during_a_run_stays_in_the_search(tmp_path):
    store, pages = _memory(tmp_path)

    def write():
        path = write_note(pages / "memory", stored(new_note()))
        with VectorStore(manifest=tmp_path) as other:
            index_files(other, pages, [path])

    with store:
        report = index_folder(
            store, pages, batch_size=1, progress=_during(pages, write)
        )
        assert (report.files, report.chunks, report.pruned) == (3, 3, 0)
        assert store.query("consumer")[0].chunk.metadata["memory"]["revision"] == 1


@pytest.mark.requirement("176-agentic-memory", "FR-030")
@pytest.mark.parametrize("cancel", [False, True])
def test_a_correction_is_not_covered_by_an_older_state(tmp_path, cancel):
    store, pages = _memory(tmp_path)
    memory = pages / "a-memory"
    (tmp_path / ".duckdb-vectors.yaml").write_text(
        "pages: pages\nembeddings: hashing\nmemory: {folder: a-memory}\n"
    )
    store = VectorStore(manifest=tmp_path)
    write_note(memory, stored(new_note()))
    calls = []

    def progress(status):
        # The run holds the first state, and has not written it yet.
        if not calls:
            calls.append(1)
            return None
        if len(calls) == 1:
            calls.append(2)
            path = write_note(memory, stored(new_note(tags=["new"]), revision=2))
            with VectorStore(manifest=tmp_path) as other:
                index_files(other, pages, [path])
            store._con.execute("UPDATE chunks SET metadata = '{}'")
            return not cancel
        return None

    with store:
        index_folder(store, pages, batch_size=1, progress=progress)
        found = store.get_vectors(["a-memory/20261227-refund-delay.md:0"])[0]
        assert found.metadata["memory"]["tags"] == ["new"]


@pytest.mark.requirement("176-agentic-memory", "FR-030", "FR-032")
def test_the_last_look_sees_what_people_do(tmp_path, caplog):
    store, pages = _memory(tmp_path)
    memory = pages / "memory"
    notes = [stored(new_note(), id=name) for name in ("gone", "broken", "same")]
    paths = [write_note(memory, note) for note in notes]
    (pages / ".gitignore").write_text("draft-*\n")

    def change():
        paths[0].unlink()
        paths[1].write_text("Only text.\n")
        write_note(memory, stored(new_note(), id="draft-1"))

    with store:
        index_folder(store, pages)
        store.close()
        (pages / "policy.md").write_text("# Policy\n\nAnother one.\n")
        report = index_folder(
            store, pages, batch_size=1, progress=_during(pages, change)
        )
        assert report.skipped == {"invalid_note": 1, "hidden": 1}
        ids = [row[0] for row in _rows(store)]
        assert ids == ["backup.md:0", "memory/same.md:0", "policy.md:0"]


@pytest.mark.requirement("176-agentic-memory", "FR-030")
def test_a_run_that_cannot_have_the_lock_removes_no_note(tmp_path, caplog):
    store, pages = _memory(tmp_path)
    path = write_note(pages / "memory", stored(new_note()))
    with store:
        index_folder(store, pages)
        path.unlink()
        store.settings.lock_timeout = 0.1
        with file_lock(store.settings.work / "memory.lock", 1):
            assert index_folder(store, pages).pruned == 0
        assert "a last time" in caplog.text
        assert index_folder(store, pages).pruned == 1


# Files and folders whose name starts with a dot (#187)


@pytest.mark.requirement("141-repository-as-corpus", "FR-011", "FR-016")
def test_the_passages_of_dot_files_leave_the_index(tmp_path):
    docs = tmp_path / "docs"
    (docs / ".obsidian").mkdir(parents=True)
    (docs / "a.md").write_text(DOC_A)
    (docs / ".obsidian" / "b.md").write_text(DOC_B)
    store = _store(tmp_path)
    # As a former release did: the dot folder is indexed.
    before = index_folder(store, docs, rules=WalkRules(include=(".obsidian/",)))
    assert before.files == 2
    report = index_folder(store, docs, rules=WalkRules())
    store.close()
    assert (report.files, report.pruned) == (1, 1)
    assert report.skipped == {"hidden": 1}
    assert report.skipped_files == []


def test_a_memory_folder_with_a_dot_name_is_indexed(tmp_path):
    memory_base(tmp_path)
    (tmp_path / ".duckdb-vectors.yaml").write_text(
        "pages: pages\nembeddings: hashing\nmemory: {folder: .notes, write: true}\n"
    )
    manifest = load_manifest(tmp_path)
    write_note(tmp_path / "pages" / ".notes", stored(new_note()))
    with VectorStore(manifest=manifest) as store:
        report = index_folder(store, tmp_path / "pages", rules=manifest.walk_rules())
    assert (report.files, report.skipped) == (3, {})


@pytest.mark.requirement("189-explore-corpus", "FR-010")
def test_an_index_removes_what_the_former_command_cluster_wrote(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "own.md").write_text("---\ncluster: manual\n---\n# Own\n\nIts text.\n")
    (pages / "given.md").write_text("# Given\n\nAnother text.\n")
    with _store(tmp_path) as store:
        index_folder(store, pages)
        store.merge_metadata(
            {
                chunk.chunk_id: {"cluster": "c-1", "cluster_label": "a, b"}
                for chunk in store.list_vectors()
                if chunk.locator == "file://given.md"
            }
        )
        record = {"assignments": {"file://given.md": "c-1", "file://own.md": "c-2"}}
        store.write_state("clusters", json.dumps(record))
        index_folder(store, pages)
        held = {
            local_path(chunk.locator): chunk.metadata.get("cluster")
            for chunk in store.list_vectors()
        }
        assert held == {"own.md": "manual", "given.md": None}
        assert store.read_state("clusters") is None
        paths = store._con.execute(
            "SELECT DISTINCT path FROM chunk_attributes WHERE path LIKE '$.cluster%'"
        ).fetchall()
        assert paths == [("$.cluster",)]
