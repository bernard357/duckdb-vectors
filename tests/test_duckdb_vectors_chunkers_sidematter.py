"""The labels that agents assign, merged into the chunks of every format."""

import shutil
from pathlib import Path

import pytest
import yaml

from duckdb_vectors.annotation.annotate import annotate_derived, stale_derived
from duckdb_vectors.annotation.move_tags import migrate
from duckdb_vectors.annotation.topics import validate_topics
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.sidematter import (
    Assigned,
    read_sidematter,
    sidematter_path,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
PAGE = """\
---
topics: [Written]
---
# Guide

Opening words.

## Engine

About the engine.

## Wing

About the wing.
"""
ASSIGNED = {
    "topics": ["Security", "Written"],
    "sections": {
        "guide/engine": {"topics": ["Power"], "skos": {"subject": ["kb:engine"]}}
    },
}


def chunks_of(folder, **options):
    return list(resolve_chunker("composite").chunk_folder(folder, **options))


@pytest.mark.requirement("170-knowledge-loop", "FR-013", "FR-014")
@pytest.mark.parametrize("workers", [1, 4])
def test_assigned_labels_add_to_those_of_the_page(tmp_path, workers):
    page = tmp_path / "guide.md"
    page.write_text(PAGE)
    sidematter_path(page).write_text(yaml.safe_dump({"assigned": ASSIGNED}))
    by_title = {
        chunk.title: chunk.metadata for chunk in chunks_of(tmp_path, workers=workers)
    }
    assert by_title["Guide"]["topics"] == ["Written", "Security"]
    assert by_title["Engine"]["topics"] == ["Written", "Security", "Power"]
    assert by_title["Engine"]["skos"] == {"subject": ["kb:engine"]}
    assert "skos" not in by_title["Wing"]
    assert all("assigned" not in metadata for metadata in by_title.values())


def test_a_section_key_matches_whatever_its_punctuation():
    assigned = Assigned({"sections": {"a-b/c": {"topics": ["X"]}}})
    assert assigned.add_to({"section_path": "ab/c"})["topics"] == ["X"]


@pytest.mark.requirement("170-knowledge-loop", "FR-014")
def test_labels_of_a_pdf_page():
    assigned = Assigned({"topics": ["All"], "pages": {2: {"topics": ["Second"]}}})
    assert assigned.add_to({"page": 1})["topics"] == ["All"]
    assert assigned.add_to({"page": 2})["topics"] == ["All", "Second"]


def test_a_format_without_front_matter_gets_them(tmp_path):
    source = next(FIXTURES.rglob("*.docx"))
    page = tmp_path / source.name
    shutil.copyfile(source, page)
    sidematter_path(page).write_text(yaml.safe_dump({"assigned": {"topics": ["X"]}}))
    chunks = chunks_of(tmp_path)
    assert chunks
    assert all(chunk.metadata["topics"] == ["X"] for chunk in chunks)
    assert all("assigned" not in chunk.metadata for chunk in chunks)


def test_a_key_of_the_owner_with_the_same_name_is_metadata(tmp_path):
    page = tmp_path / "guide.md"
    page.write_text("---\nassigned: Ada\n---\n# Guide\n\nText.\n")
    assert chunks_of(tmp_path)[0].metadata["assigned"] == "Ada"


@pytest.mark.parametrize(
    "value", ["text", ["a"], {"topics": 3, "sections": [1], "pages": "x"}]
)
def test_a_malformed_value_changes_nothing(value):
    assert Assigned(value).add_to({"section_path": "a", "page": 1}) == {
        "section_path": "a",
        "page": 1,
    }


@pytest.mark.requirement("170-knowledge-loop", "FR-013")
def test_annotate_and_move_tags_leave_assigned_labels_alone(tmp_path):
    topics = validate_topics(
        {"version": 1, "topics": [{"id": "engine", "label": "Engine"}]}
    )
    page = tmp_path / "guide.md"
    page.write_text(PAGE.replace("topics: [Written]", "owner: Ada"))
    side = sidematter_path(page)
    side.write_text(yaml.safe_dump({"assigned": ASSIGNED}))
    for _ in range(3):
        annotate_derived(tmp_path, tmp_path / "work", topics=topics)
    written = yaml.safe_load(side.read_text())
    assert written["assigned"] == ASSIGNED
    assert written["sections"]["guide/engine"]["topics"] == ["Engine"]
    assert stale_derived(tmp_path, topics=topics) == []
    migrate(tmp_path)
    migrate(tmp_path, reverse=True)
    assert yaml.safe_load(side.read_text())["assigned"] == ASSIGNED


def test_an_impossible_date_is_ignored_with_a_warning(tmp_path, caplog):
    page = tmp_path / "a.md"
    sidematter_path(page).write_text("owner: ann\ndate: 2026-13-45\n")
    assert read_sidematter(page) == {}
    assert "a.md.sidematter.yaml: sidematter does not parse" in caplog.text
