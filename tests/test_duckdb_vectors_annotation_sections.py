"""Breadcrumbs and notes: derived per section, written to the sidematter."""

import shutil
from pathlib import Path

import pytest

from duckdb_vectors.annotation.sections import (
    apply_attributes,
    merge_attributes,
    page_attributes,
    section_attributes,
    stale_attributes,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.config import Settings
from duckdb_vectors.store import VectorStore

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "fixtures" / "markdown" / "breadcrumbs-notes.md"
OWNED = Path(__file__).parent / "fixtures" / "sidematter" / "breadcrumbs-notes.md"
TOP = "breadcrumbs-and-notes"
INSTALL = f"{TOP}/install-the-zephyrine-agentscope"
PORTS = f"{INSTALL}/prerequisites/network-ports"
FIREWALL = f"{PORTS}/firewall-rules"
OPERATE = f"{TOP}/operate"
RETRIES = f"{OPERATE}/retries"


def attributes(max_depth: int) -> dict[str, dict[str, str]]:
    chunker = MarkdownChunker(max_depth=max_depth)
    try:
        return section_attributes(PAGE.read_text(encoding="utf-8"), chunker)
    finally:
        chunker.end_indexing()


@pytest.mark.parametrize(
    ("depth", "deepest", "lines"),
    [(2, OPERATE, 2), (4, PORTS, 4), (5, FIREWALL, 5)],
)
def test_breadcrumbs_stop_at_the_section_boundary(depth, deepest, lines):
    found = attributes(depth)
    assert deepest in found
    assert len(found[deepest]["breadcrumbs"].split("\n")) == lines
    assert all(len(path.split("/")) <= depth for path in found)


def test_breadcrumbs_list_the_titles_top_down_without_note_calls():
    found = attributes(4)
    assert found[PORTS]["breadcrumbs"] == (
        "Breadcrumbs and notes\nInstall the zephyrine agent\nPrerequisites\n"
        "Network ports"
    )


def test_deep_headings_are_folded_into_their_parent():
    found = attributes(2)
    assert RETRIES not in found
    assert "notequasar" in found[OPERATE]["notes"]


def test_notes_attach_to_the_calling_section_heading_first_and_nested():
    found = attributes(4)
    assert found[INSTALL]["notes"].split("\n") == [
        "[^scope]: notescope the agent runs on Linux hosts only.",
        "[^outer]: noteouter see the port table[^inner] before installing.",
        "[^inner]: noteinner ports 8080 and 8443 must be open.",
    ]
    assert found[RETRIES]["notes"].startswith("[^retry]: notequasar")


def test_uncalled_undefined_and_code_notes_add_nothing():
    notes = "\n".join(entry.get("notes", "") for entry in attributes(5).values())
    assert "noteuncalled" not in notes
    assert "notecode" not in notes
    assert "ghost" not in notes
    assert "notes" not in attributes(5)[f"{TOP}/reference"]


def test_every_window_of_a_section_shares_its_attributes(tmp_path):
    shutil.copy(PAGE, tmp_path / PAGE.name)
    apply_attributes(tmp_path, {"max_depth": 4})
    chunker = MarkdownChunker(target_words=30, overlap_words=5, max_depth=4)
    chunks = list(chunker.chunk_folder(tmp_path))
    windows = [c for c in chunks if c.metadata["section_path"] == RETRIES]
    assert len(windows) > 1
    assert {w.metadata["breadcrumbs"] for w in windows} == {
        "Breadcrumbs and notes\nOperate\nRetries"
    }
    assert len({w.metadata["notes"] for w in windows}) == 1


def test_uncalled_definitions_stay_in_the_body(tmp_path):
    chunks = MarkdownChunker().chunk(PAGE.read_text(encoding="utf-8"), "page.md")
    texts = "\n".join(chunk.text for chunk in chunks)
    assert "[^orphan]: noteuncalled" in texts
    assert "[^retry]: notequasar" in texts


def test_a_front_matter_value_is_not_written_and_wins(tmp_path):
    for path in OWNED.parent.glob(f"{OWNED.name}*"):
        shutil.copy(path, tmp_path / path.name)
    page = tmp_path / OWNED.name
    assert apply_attributes(tmp_path) == 1
    sections = read_sidematter(page)["sections"]
    assert "breadcrumbs" not in sections.get("owned-breadcrumbs/setup", {})
    assert sections["owned-breadcrumbs/setup"]["notes"].startswith("[^setup]:")
    retries = sections["owned-breadcrumbs/retries"]
    assert retries["breadcrumbs"] == "Owned breadcrumbs\nRetries"
    assert retries["retrieval"]["context"] == "How retries work in this guide."
    chunks = list(MarkdownChunker().chunk_folder(tmp_path))
    setup = next(
        c for c in chunks if c.metadata["section_path"] == "owned-breadcrumbs/setup"
    )
    assert setup.metadata["breadcrumbs"] == "Installation guide"


def test_a_second_run_changes_nothing_and_check_follows_the_depth(tmp_path):
    shutil.copy(PAGE, tmp_path / PAGE.name)
    assert stale_attributes(tmp_path) == [PAGE.name]
    assert apply_attributes(tmp_path) == 1
    assert apply_attributes(tmp_path) == 0
    assert stale_attributes(tmp_path) == []
    assert stale_attributes(tmp_path, {"max_depth": 5}) == [PAGE.name]


def test_merge_keeps_other_keys_and_drops_stale_attributes():
    existing = {
        "a": {"breadcrumbs": "old", "retrieval": {"context": "kept"}},
        "gone": {"notes": "old"},
    }
    merged = merge_attributes(existing, {"b": {"breadcrumbs": "B"}})
    assert merged == {
        "a": {"retrieval": {"context": "kept"}},
        "b": {"breadcrumbs": "B"},
    }


def test_page_attributes_leave_out_what_the_front_matter_owns():
    chunker = MarkdownChunker()
    try:
        owned = page_attributes(OWNED.read_text(encoding="utf-8"), chunker)
    finally:
        chunker.end_indexing()
    assert set(owned["owned-breadcrumbs/setup"]) == {"notes"}


def test_projected_breadcrumbs_and_notes_reach_the_embedded_text(tmp_path):
    shutil.copy(PAGE, tmp_path / PAGE.name)
    apply_attributes(tmp_path, {"max_depth": 4})
    store = VectorStore(
        settings=Settings(
            db_path=str(tmp_path / "db.duckdb"),
            backend="hashing",
            prefix_fields=["breadcrumbs: $.breadcrumbs"],
            suffix_fields=["notes: $.notes"],
        )
    )
    try:
        chunks = [
            c
            for c in MarkdownChunker(max_depth=4).chunk_folder(tmp_path)
            if c.metadata["section_path"] == INSTALL
        ]
        text = store.embedded_texts(chunks)[0]
    finally:
        store.close()
    assert text.startswith(
        "breadcrumbs: Breadcrumbs and notes\n  Install the zephyrine agent\n\n"
    )
    assert "\n\nnotes: [^scope]: notescope" in text
    assert text.endswith("  [^inner]: noteinner ports 8080 and 8443 must be open.")


def test_the_sidematter_writes_one_line_per_breadcrumb_and_note(tmp_path):
    shutil.copy(PAGE, tmp_path / PAGE.name)
    apply_attributes(tmp_path, {"max_depth": 4})
    text = (tmp_path / f"{PAGE.name}.sidematter.yaml").read_text(encoding="utf-8")
    assert "    breadcrumbs: |-\n      Breadcrumbs and notes\n" in text
    assert "      [^inner]: noteinner ports 8080 and 8443 must be open.\n" in text
