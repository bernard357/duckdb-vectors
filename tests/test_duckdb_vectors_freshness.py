"""What changed in a folder since its last indexing (issue #190)."""

import os
import shutil

import pytest

from duckdb_vectors import Settings, VectorStore, index_folder
from duckdb_vectors.freshness import compare, read_record


@pytest.fixture
def folder(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    for name in ("a", "b", "c"):
        (pages / f"{name}.md").write_text(f"# {name}\n\ntext of {name}\n")
    return pages


@pytest.fixture
def store(tmp_path, folder):
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    with VectorStore(settings=settings) as held:
        index_folder(held, folder)
        yield held


def names(changes):
    return changes.added, changes.modified, changes.deleted, changes.relabelled


@pytest.mark.requirement("190-managed-documentation", "FR-002")
def test_an_unchanged_folder_has_no_change(store, folder):
    changes = compare(read_record(store), folder)
    assert changes.checked and not changes.any
    assert names(changes) == ([], [], [], [])


@pytest.mark.requirement("190-managed-documentation", "FR-002")
def test_added_modified_and_deleted_files_are_named(store, folder):
    (folder / "a.md").write_text("# a\n\nanother text\n")
    (folder / "b.md").unlink()
    shutil.copy("fixtures/office/sample.xlsx", folder / "sheet.xlsx")
    changes = compare(read_record(store), folder)
    assert names(changes) == (["sheet.xlsx"], ["a.md"], ["b.md"], [])
    assert changes.any
    index_folder(store, folder)
    assert not compare(read_record(store), folder).any


@pytest.mark.requirement("190-managed-documentation", "FR-002")
def test_a_file_put_back_or_only_touched_did_not_change(store, folder):
    page = folder / "a.md"
    text = page.read_text()
    page.write_text("something else")
    page.write_text(text)
    os.utime(folder / "b.md", (1, 1))
    assert not compare(read_record(store), folder).any


@pytest.mark.requirement("190-managed-documentation", "FR-002")
def test_a_renamed_page_is_added_and_deleted(store, folder):
    (folder / "a.md").rename(folder / "z.md")
    assert names(compare(read_record(store), folder)) == (["z.md"], [], ["a.md"], [])


@pytest.mark.requirement("190-managed-documentation", "FR-002")
def test_a_file_that_index_leaves_out_is_not_reported(store, folder):
    (folder / ".hidden.md").write_text("# no\n")
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "x.md").write_text("# no\n")
    (folder / "kept-out.md").write_text("# no\n")
    skip = [folder / "kept-out.md"]
    assert not compare(read_record(store), folder, exclude=skip).any


@pytest.mark.requirement("190-managed-documentation", "FR-003")
def test_labels_that_are_not_indexed_yet_are_reported(store, folder):
    side = folder / "a.md.sidematter.yaml"
    side.write_text("topics: [Fuel]\n")
    assert names(compare(read_record(store), folder)) == ([], [], [], ["a.md"])
    index_folder(store, folder)
    assert not compare(read_record(store), folder).any
    side.unlink()
    assert compare(read_record(store), folder).relabelled == ["a.md"]


def test_a_missing_folder_or_record_is_not_checked(store, folder, tmp_path):
    record = read_record(store)
    gone = compare(record, tmp_path / "elsewhere")
    assert not gone.checked and "elsewhere" in gone.reason
    unknown = compare(None, folder)
    assert not unknown.checked and "index" in unknown.reason


def test_an_unreadable_file_is_not_modified_at_each_run(store, folder):
    (folder / "bad.pdf").write_bytes(b"not a pdf")
    index_folder(store, folder)
    record = read_record(store)
    assert record.unread == ["bad.pdf"]
    changes = compare(record, folder)
    assert not changes.any
    assert changes.unreadable == ["bad.pdf"]


def test_the_date_moves_only_when_the_index_changes(store, folder):
    first = read_record(store).changed_at
    index_folder(store, folder)
    assert read_record(store).changed_at == first
    (folder / "a.md").write_text("# a\n\nnew\n")
    index_folder(store, folder)
    assert read_record(store).changed_at > first


def test_the_record_follows_one_file(store, folder):
    from duckdb_vectors.indexer import index_files

    (folder / "a.md").write_text("# a\n\nnew\n")
    index_files(store, folder, [folder / "a.md"])
    assert not compare(read_record(store), folder).any
