"""Editing the YAML files of people without damaging them."""

import os
import stat
import sys

import pytest
import yaml

from duckdb_vectors.edits import LabelError, flow, replace_file, set_block

LABELS = {"topics": ["Security"]}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "# a comment only\n",
        "crc: abc\n",
        "crc: abc",
        "crc: abc\r\nowner: Ada\r\n",
        "# first\ncrc: abc  # why\n\n# last\n",
        "sections:\n  a/b:\n    context: |\n      Two\n      lines\n",
        "sections:\n  a: {topics: [X]}\n",
    ],
)
def test_a_block_is_added_then_removed(text):
    added = set_block(text, "assigned", LABELS)
    assert added.startswith(text)
    assert yaml.safe_load(added)["assigned"] == LABELS
    assert ("\r\n" in text) == ("\r\n" in added)
    assert set_block(added, "assigned", {}).strip() == text.strip()


def test_only_the_block_changes():
    text = (
        "# top\ncrc: abc\nassigned:\n  topics:\n  - Old\n\n# about the sections\n"
        "sections:  # kept\n  a: {topics: [X]}\n"
    )
    edited = set_block(text, "assigned", LABELS)
    before, after = text.split("  topics:\n  - Old\n")
    assert edited.startswith(before)
    assert edited.endswith(after)
    assert set_block(text, "assigned", {}) == text.replace(
        "assigned:\n  topics:\n  - Old\n", ""
    )


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("a: [1\n", "does not parse"),
        ("- a\n- b\n", "not a mapping"),
        ("just text\n", "not a mapping"),
        ("{crc: abc}\n", "layout"),
        ("crc: abc\n...\n", "layout"),
    ],
)
def test_a_text_that_cannot_be_edited_safely_is_refused(text, reason):
    with pytest.raises(LabelError, match=reason):
        set_block(text, "assigned", LABELS)


@pytest.mark.parametrize(
    "value",
    ["plain", "a: b", "# x", "yes", "12", "it's", 'say "x"', "été", "a, b", "-"],
)
def test_a_text_on_one_line_reads_back(value):
    assert yaml.safe_load(f"[{flow(value)}]") == [value]
    assert yaml.safe_load(flow({"id": "a", "aliases": [value]}))["aliases"] == [value]


@pytest.mark.requirement("170-knowledge-loop", "FR-023")
def test_a_failure_leaves_the_file_and_no_draft(tmp_path, monkeypatch):
    path = tmp_path / "a.yaml"
    path.write_text("old")

    def fails(*_arguments):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fails)
    with pytest.raises(OSError, match="disk full"):
        replace_file(path, "new")
    assert path.read_text() == "old"
    assert [item.name for item in tmp_path.iterdir()] == ["a.yaml"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes and links")
def test_the_mode_and_the_link_of_a_file_are_kept(tmp_path):
    path, link = tmp_path / "a.yaml", tmp_path / "link.yaml"
    path.write_text("old")
    path.chmod(0o640)
    link.symlink_to(path)
    replace_file(link, "new")
    assert link.is_symlink()
    assert path.read_text() == "new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
