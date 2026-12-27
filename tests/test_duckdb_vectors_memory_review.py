"""The rules that compare notes and tags, on values given by the tests."""

import math

import numpy as np
import pytest

from development.memory_testing import new_note, stored, write_note
from duckdb_vectors.memory_review import (
    ReviewItem,
    close_tags,
    contradiction_items,
    duplicate_pairs,
    file_items,
    link_items,
    probable_duplicate,
    read_files,
    shared_out,
    source_items,
    sources_of,
    tag_items,
    unit,
)
from duckdb_vectors.notes import NoteLinks


def at(*degrees: float) -> np.ndarray:
    """Unit vectors at these angles: their similarity is the cosine between them."""
    turns = [math.radians(value) for value in degrees]
    return np.array([[math.cos(turn), math.sin(turn)] for turn in turns])


@pytest.mark.requirement("176-memory-tools", "FR-009")
def test_two_notes_alone_are_compared_with_the_limit_only():
    assert probable_duplicate(at(0, 59), 0, 1)
    assert not probable_duplicate(at(0, 61), 0, 1)


@pytest.mark.requirement("176-memory-tools", "FR-009")
def test_a_duplicate_is_the_nearest_of_the_other_by_far():
    # cos 40 = 0.77. The third one is at 0.73 of the second: too near.
    assert not probable_duplicate(at(0, 40, 83), 0, 1)
    # Here it is at 0.64.
    assert probable_duplicate(at(0, 40, 90), 0, 1)
    # Whatever the order of the two notes.
    assert probable_duplicate(at(0, 40, 90), 1, 0)
    # The nearest of one note only is not enough.
    assert not probable_duplicate(at(0, 40, 60), 0, 1)


@pytest.mark.requirement("176-memory-tools", "FR-009")
def test_very_similar_notes_are_duplicates_whatever_their_neighbours():
    copies = at(0, 10, 20)
    pairs = [(0, 1), (1, 2), (0, 2)]
    assert all(probable_duplicate(copies, *pair) for pair in pairs)
    # Three wordings of one idea hide each other under 0.9.
    assert not any(probable_duplicate(at(0, 30, 60), *pair) for pair in pairs)


def test_vectors_are_compared_without_their_length():
    vectors = unit([[3.0, 0.0], [0.0, 0.5], [0.0, 0.0]])
    assert vectors.tolist() == [[1.0, 0.0], [0.0, 1.0], [0.0, 0.0]]


@pytest.mark.requirement("176-memory-tools", "FR-010")
@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("celebration", "celebrations"),
        ("well-being", "wellbeing"),
        ("lgbtq+", "lgbtq"),
        ("city-trip", "cities-trips"),
        ("movie", "movies"),
        ("\u00e9t\u00e9", "\u00e9t\u00e9s"),
        ("node.js", "nodejs"),
    ],
)
def test_tags_are_close_without_their_plural_and_signs(one, other):
    assert close_tags(one, [other, one, "unrelated"]) == [other]
    assert close_tags(other, [one]) == [one]


@pytest.mark.requirement("176-memory-tools", "FR-010")
@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("career", "care"),
        ("education", "dedication"),
        ("status", "statu"),
        ("c++", "c#"),
        ("c++", "c"),
        ("v1.2", "v12"),
        ("q1-2", "q12"),
        ("clas", "class"),
    ],
)
def test_other_tags_are_not_close(one, other):
    assert close_tags(one, [other]) == []


# The checks of the review


def kept(note_id: str, **changes):
    """A note of the memory; ``status`` is that of its files."""
    status = changes.pop("status", "active")
    sources = changes.pop("sources", [])
    return stored(new_note(**changes), id=note_id, status=status, sources=sources)


@pytest.mark.requirement("176-memory-tools", "FR-016")
@pytest.mark.parametrize("seed", range(5))
def test_the_pairs_of_the_review_follow_the_rule_of_two_notes(seed):
    random = np.random.default_rng(seed)
    base = random.normal(size=(60, 6))
    vectors = unit(np.vstack([base, base[:20] + random.normal(size=(20, 6)) * 0.3]))
    found = duplicate_pairs(vectors, block=7)
    expected = {
        (one, other)
        for one in range(len(vectors))
        for other in range(one + 1, len(vectors))
        if probable_duplicate(vectors, one, other)
    }
    assert {(one, other) for one, other, _ in found} == expected
    assert expected
    similar = [similarity for *_, similarity in found]
    assert similar == sorted(similar, reverse=True)
    assert duplicate_pairs(vectors[:1]) == duplicate_pairs(vectors[:0]) == []


@pytest.mark.requirement("176-memory-tools", "FR-016", "FR-017")
def test_close_tags_come_with_the_notes_to_correct():
    notes = [
        kept("a", tags=["invoices", "trip"]),
        kept("b", tags=["invoices"]),
        kept("c", tags=["invoice"]),
    ]
    [item] = tag_items(notes)
    assert item.check == "tags"
    assert item.values == ["invoices", "invoice"]
    assert "`invoices` (2 notes) and `invoice` (1 note)" in item.reason
    # The less used tag is the one to correct.
    assert [note.id for note in item.notes] == ["c"]
    assert item.notes[0].version == notes[2].version
    assert tag_items(notes[:2]) == []


@pytest.mark.requirement("176-memory-tools", "FR-016", "FR-017")
def test_active_notes_that_contradict_each_other_are_one_item():
    a = kept("a", links=NoteLinks(contradicts=["b"]))
    b = kept("b", links=NoteLinks(contradicts=["a"]))
    [item] = contradiction_items([a, b])
    assert (item.check, [n.id for n in item.notes]) == ("contradictions", ["a", "b"])
    assert contradiction_items([a]) == []
    # A note that came back, and the active one that replaces it.
    new = kept("new", links=NoteLinks(supersedes=["old"]))
    [item] = contradiction_items([new, kept("old")])
    assert "supersedes it" in item.reason
    assert {note.id for note in item.notes} == {"new", "old"}


@pytest.mark.requirement("176-memory-tools", "FR-016", "FR-017")
def test_files_and_lost_links_are_found_in_the_files(tmp_path):
    folder = tmp_path / "memory"
    assert read_files(tmp_path, folder).notes == {}
    write_note(folder, kept("a", links=NoteLinks(related=["lost", "b"])))
    write_note(folder, kept("b"))
    write_note(folder / "copy", kept("b"))
    (folder / "README.md").write_text("# Memory\n")
    files = read_files(tmp_path, folder)
    invalid, twice = file_items(files)
    assert (invalid.check, invalid.values) == ("files", ["memory/README.md"])
    assert "is not a note" in invalid.reason
    assert twice.values == ["memory/b.md", "memory/copy/b.md"]
    assert [note.id for note in twice.notes] == ["b", "b"]
    [link] = link_items(files)
    assert (link.check, link.values) == ("links", ["lost"])
    assert link.notes[0].id == "a"
    assert link.notes[0].version


@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_a_source_that_changed_or_disappeared_is_found(tmp_path):
    (tmp_path / "same.md").write_text("same")
    (tmp_path / "other.md").write_text("before")
    (tmp_path / "gone.md").write_text("gone")
    origin = ["file://same.md", "file://other.md", "file://gone.md"]
    sources = sources_of(tmp_path, origin)
    notes = [
        kept("a", origin=origin, sources=sources),
        kept("fine", origin=origin[:1], sources=sources[:1]),
        kept("retired", origin=origin, sources=sources, status="retired"),
        # Written before the hashes: only a missing document is seen.
        kept("first", origin=["file://other.md"]),
        kept("lost", origin=["file://gone.md"]),
        kept("away", origin=["session of today", "https://example.com/a.md"]),
        kept("outside", origin=["file://../gone.md", "memory://gone.md"]),
    ]
    assert source_items(tmp_path, notes) == []
    (tmp_path / "other.md").write_text("after")
    (tmp_path / "gone.md").unlink()
    items = {item.notes[0].id: item for item in source_items(tmp_path, notes)}
    assert set(items) == {"a", "lost"}
    assert items["a"].values == ["file://other.md", "file://gone.md"]
    assert "file://other.md changed" in items["a"].reason
    assert "file://gone.md is missing" in items["a"].reason


@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_a_section_of_a_document_is_followed_as_the_document(tmp_path):
    (tmp_path / "a.md").write_text("text")
    (tmp_path / "b#1.md").write_text("text")
    found = sources_of(tmp_path, ["file://a.md#refunds", "file://b#1.md"])
    assert [source.split(" ")[1] for source in found] == [
        "file://a.md",
        "file://b#1.md",
    ]
    note = kept("n", origin=["file://a.md#refunds"], sources=found[:1])
    assert source_items(tmp_path, [note]) == []
    (tmp_path / "a.md").unlink()
    assert source_items(tmp_path, [note])[0].values == ["file://a.md"]


@pytest.mark.requirement("176-memory-tools", "FR-018")
def test_a_short_list_keeps_a_share_of_each_check():
    items = [
        ReviewItem(check=check, reason=f"{check} {number}", notes=[])
        for check, count in (("duplicates", 10), ("tags", 1), ("links", 5))
        for number in range(count)
    ]
    short = shared_out(items, 6)
    assert [item.reason for item in short] == [
        *("duplicates 0", "duplicates 1", "duplicates 2"),
        "tags 0",
        *("links 0", "links 1"),
    ]
    assert shared_out(items, 100) == items
