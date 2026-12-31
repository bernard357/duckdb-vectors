"""The script of the skill transcode-to-markdown (issue #190).

The converters need the network and LibreOffice, so a function replaces them.
"""

import importlib.util
import json
from pathlib import Path

import pytest

from duckdb_vectors import Settings, VectorStore, index_folder

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "skills/transcode-to-markdown/scripts/transcode.py"
)
_spec = importlib.util.spec_from_file_location("transcode_skill", SCRIPT)
skill = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(skill)


def reader(source):
    return f"# {source.stem}\n\n{source.read_text('utf-8')}\n"


@pytest.fixture
def places(tmp_path):
    sources, pages = tmp_path / "sources", tmp_path / "pages"
    (sources / "old").mkdir(parents=True)
    (sources / "old" / "été.doc").write_text("first text", "utf-8")
    (sources / "notes.rtf").write_text("some notes", "utf-8")
    (sources / "native.docx").write_text("read by duckdb-vectors", "utf-8")
    (sources / "~$notes.rtf").write_text("a lock", "utf-8")
    return sources, pages


def run(places, **options):
    report = skill.transcode(*places, reader=reader, **options)
    return {name: found for name, found in report.items() if found}


@pytest.mark.requirement("190-managed-documentation", "FR-009")
def test_a_page_says_where_it_comes_from_and_does_not_embed_it(places, tmp_path):
    run(places)
    text = (places[1] / "old" / "été.doc.md").read_text("utf-8")
    _, origin, _ = skill.split_page(text)
    assert origin["path"] == "../sources/old/été.doc"
    assert origin["sha256"] == skill.digest(b"first text")
    settings = Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    with VectorStore(settings=settings) as store:
        index_folder(store, places[1])
        chunks = {chunk.locator: chunk for chunk in store.list_vectors()}
    (found,) = (chunk for name, chunk in chunks.items() if "old" in name)
    assert found.text == "first text"
    assert found.metadata["origin"]["path"] == origin["path"]


@pytest.mark.requirement("190-managed-documentation", "FR-010")
def test_only_the_originals_that_changed_are_transcoded_again(places):
    sources, pages = places
    assert run(places)["written"] == ["notes.rtf.md", "old/été.doc.md"]
    before = (pages / "notes.rtf.md").stat().st_mtime_ns
    (sources / "old" / "été.doc").write_text("second text", "utf-8")
    report = run(places)
    assert report["written"] == ["old/été.doc.md"]
    assert report["unchanged"] == ["notes.rtf.md"]
    assert (pages / "notes.rtf.md").stat().st_mtime_ns == before
    assert "second text" in (pages / "old" / "été.doc.md").read_text("utf-8")


@pytest.mark.requirement("190-managed-documentation", "FR-010")
def test_a_corrected_page_and_an_orphan_are_reported_and_stay(places):
    sources, pages = places
    run(places)
    page = pages / "notes.rtf.md"
    page.write_text(
        page.read_text("utf-8").replace("some notes", "better notes"), "utf-8"
    )
    (sources / "notes.rtf").write_text("changed notes", "utf-8")
    (sources / "old" / "été.doc").unlink()
    report = run(places)
    assert report["corrected"] == ["notes.rtf.md"]
    assert report["gone"] == ["old/été.doc.md"]
    assert "written" not in report
    assert "better notes" in page.read_text("utf-8")
    assert (pages / "old" / "été.doc.md").exists()


def test_a_page_of_another_hand_is_never_replaced(places):
    pages = places[1]
    pages.mkdir()
    (pages / "notes.rtf.md").write_text("# Mine\n", "utf-8")
    assert run(places)["corrected"] == ["notes.rtf.md"]
    assert (pages / "notes.rtf.md").read_text("utf-8") == "# Mine\n"


def test_tags_added_to_the_header_stay(places):
    sources, pages = places
    run(places)
    page = pages / "notes.rtf.md"
    page.write_text(
        page.read_text("utf-8").replace("---\n", "---\nowner: finance\n", 1), "utf-8"
    )
    (sources / "notes.rtf").write_text("changed notes", "utf-8")
    assert run(places)["written"] == ["notes.rtf.md"]
    text = page.read_text("utf-8")
    assert "owner: finance" in text and "changed notes" in text
    assert text.count("origin:") == 1


@pytest.mark.requirement("190-managed-documentation", "FR-011")
def test_the_originals_stay_outside_and_native_files_are_left(places):
    sources, _ = places
    assert run(places)["native"] == ["native.docx"]
    assert "native.docx.md" in run(places, include=["docx"])["written"]
    for wrong in (sources, sources / "pages", sources.parent):
        with pytest.raises(ValueError, match="outside"):
            skill.transcode(sources, wrong, reader=reader)


def test_a_dry_run_and_a_failure_write_nothing(places, capsys):
    assert run(places, dry_run=True)["written"]
    assert not places[1].exists()

    def broken(source):
        raise RuntimeError("cannot read it")

    report = skill.transcode(*places, reader=broken)
    assert [item["file"] for item in report["failed"]] == ["notes.rtf", "old/été.doc"]
    assert not places[1].exists()
    assert skill.main([*map(str, places), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["native"] == ["native.docx"]
