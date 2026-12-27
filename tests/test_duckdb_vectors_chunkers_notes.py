"""The note chunker: one note gives one chunk."""

import logging

import pytest

from development.memory_testing import new_note, stored, write_note
from duckdb_vectors.chunkers.composite import with_notes
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.notes import NoteChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.notes import note_from_metadata, read_note


@pytest.mark.requirement("176-agentic-memory", "FR-001")
def test_a_note_with_headings_is_one_chunk(tmp_path):
    text = "# One\n\nFirst.\n\n## Two\n\nSecond, `code`."
    path = write_note(tmp_path / "memory", stored(new_note(text=text)))
    chunks = list(NoteChunker(tmp_path / "memory").chunk_folder(tmp_path))
    assert [(c.chunk_id, c.text, c.title) for c in chunks] == [
        ("memory/20261227-refund-delay.md:0", text, "Refund delay")
    ]
    locator = "file://memory/20261227-refund-delay.md"
    found = note_from_metadata(text, "Refund delay", chunks[0].metadata, locator)
    assert found == read_note(path, locator).note
    assert chunks[0].metadata["document"]["title"] == "Refund delay"


def test_it_claims_the_markdown_files_of_the_memory_only(tmp_path):
    chunker = NoteChunker(tmp_path / "memory")
    assert chunker.handles(tmp_path / "memory" / "2026" / "a.md")
    assert not chunker.handles(tmp_path / "memory" / "2026" / "a.pdf")
    assert not chunker.handles(tmp_path / "memory" / "a.md.sidematter.yaml")
    assert not chunker.handles(tmp_path / "memories" / "a.md")
    assert not chunker.handles(tmp_path / "a.md")


@pytest.mark.requirement("176-agentic-memory", "FR-032")
def test_one_id_in_two_files_is_told(tmp_path, caplog):
    note = stored(new_note())
    write_note(tmp_path / "a", note)
    write_note(tmp_path / "b", note)
    with caplog.at_level(logging.WARNING):
        chunks = list(NoteChunker(tmp_path).chunk_folder(tmp_path))
    assert len(chunks) == 2
    message = next(r.getMessage() for r in caplog.records if note.id in r.getMessage())
    assert f"a/{note.id}.md" in message.replace("\\", "/")
    assert f"b/{note.id}.md" in message.replace("\\", "/")


@pytest.mark.parametrize("chunker", [resolve_chunker("composite"), MarkdownChunker()])
def test_any_chunker_can_be_given_the_notes(tmp_path, chunker):
    write_note(tmp_path / "memory", stored(new_note(text="# A\n\nx\n\n# B\n\ny")))
    (tmp_path / "page.md").write_text("# A\n\nText one.\n\n# B\n\nText two.\n")
    chunks = list(with_notes(chunker, tmp_path / "memory").chunk_folder(tmp_path))
    assert [chunk.chunk_id for chunk in chunks] == [
        "memory/20261227-refund-delay.md:0",
        "page.md:0",
        "page.md:1",
    ]
