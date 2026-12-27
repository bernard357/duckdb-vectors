"""The form of a note: its rules, its two files, its id and its version."""

import datetime

import pytest
import yaml

from development.memory_testing import CREATED, new_note, stored, write_note
from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.models import Chunk
from duckdb_vectors.notes import (
    InvalidNoteError,
    NoteLinks,
    cleaned,
    new_id,
    note_from_metadata,
    read_note,
    with_attributes,
)


def problems(**changes) -> list[str]:
    return cleaned(new_note(**changes))[1]


# The rules for agents


@pytest.mark.requirement("176-agentic-memory", "FR-001", "FR-003")
def test_a_note_that_follows_the_rules_has_no_problem():
    assert problems() == []
    assert problems(text="word " * 300) == []
    assert problems(keywords=[f"k{n}" for n in range(7)], tags=list("abcde")) == []


@pytest.mark.requirement("176-agentic-memory", "FR-001", "FR-002", "FR-003", "FR-007")
@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"text": "  \n"}, "text"),
        ({"text": "word " * 301}, "300 words"),
        ({"text": "字" * 2401}, "2400 characters"),
        ({"text": "a\x00b"}, "control character"),
        ({"text": "a\ud800b"}, "control character"),
        ({"title": ""}, "title"),
        ({"title": "a\nb"}, "one line"),
        ({"title": "a" * 101}, "100 characters"),
        ({"kind": "opinion"}, "episodic, semantic or procedural"),
        ({"keywords": ["a", "b"]}, "3 to 7 keywords"),
        ({"keywords": ["a", "A", "b"]}, "3 to 7 keywords"),
        ({"keywords": list("abcdefgh")}, "3 to 7 keywords"),
        ({"keywords": ["a", "b", "c" * 61]}, "60 characters"),
        ({"keywords": ["a", "b", "c\nd"]}, "one line"),
        ({"tags": []}, "1 to 5 tags"),
        ({"tags": list("abcdef")}, "1 to 5 tags"),
        ({"context": ""}, "context"),
        ({"context": "a\nb"}, "one line"),
        ({"context": "a" * 301}, "300 characters"),
        ({"observed": datetime.datetime(2026, 1, 1, 10)}, "time zone"),
        ({"origin": ["a\nb"]}, "one line"),
    ],
)
def test_each_rule_is_checked(changes, expected):
    found = problems(**changes)
    assert len(found) == 1, found
    assert expected in found[0]


@pytest.mark.requirement("176-agentic-memory", "FR-007")
def test_every_problem_comes_at_once():
    found = problems(text="", title="", kind="x", keywords=[], tags=[], context="")
    assert len(found) == 6


@pytest.mark.requirement("176-agentic-memory", "FR-004")
def test_tags_have_one_form():
    note, found = cleaned(new_note(tags=["Billing Policy", "billing-policy", "Été_1"]))
    assert found == []
    assert note.tags == ["billing-policy", "été-1"]


@pytest.mark.requirement("176-agentic-memory", "FR-004", "FR-005")
def test_dates_are_in_utc_in_one_form(tmp_path):
    zone = datetime.timezone(datetime.timedelta(hours=2))
    observed = datetime.datetime(2026, 12, 1, 1, 30, tzinfo=zone)
    path = write_note(tmp_path, stored(new_note(observed=observed)))
    memory = yaml.safe_load(path.read_text().split("---")[1])["memory"]
    assert memory["created"] == "2026-12-27T14:12:00Z"
    assert memory["observed"] == "2026-11-30T23:30:00Z"
    alone = write_note(tmp_path, stored(new_note(observed="2026-12-01")))
    assert read_note(alone).note.observed == datetime.date(2026, 12, 1)
    assert "'2026-12-01'" in alone.read_text()


@pytest.mark.requirement("176-agentic-memory", "FR-018")
def test_a_link_has_a_known_type():
    links = NoteLinks(supports=["b", "a"], supersedes=["a"])
    assert links.targets() == ["b", "a"]
    with pytest.raises(ValueError, match="similar"):
        NoteLinks(similar=["a"])


# The files


@pytest.mark.requirement("176-agentic-memory", "FR-020")
@pytest.mark.parametrize(
    "text",
    [
        "Plain text.",
        "---\ntitle: other\nmemory: {id: x}\n---\nA fence first.",
        "# A heading\n\n## Another\n\n```sh\n# a comment\n```",
        "L'été à Zürich, 料金 🦆",
        "A line.  \n\n    indented\n\ttab",
    ],
)
def test_a_note_comes_back_from_its_files(tmp_path, text):
    note = stored(
        new_note(
            text=text,
            title="C'est: l'été # 🦆",
            observed="2026-12-01T10:00:00Z",
            origin=["file://policy.md", "session:abc"],
            links=NoteLinks(related=["20261226-other"]),
        )
    )
    read = read_note(write_note(tmp_path, note), locator="file://memory/note.md")
    assert read.warnings == []
    assert read.note == note.model_copy(
        update={"version": read.note.version, "locator": "file://memory/note.md"}
    )


@pytest.mark.requirement("176-agentic-memory", "FR-020")
def test_what_is_written_once_and_what_changes_are_in_two_files(tmp_path):
    path = write_note(tmp_path, stored(new_note()))
    first = yaml.safe_load(path.read_text().split("---")[1])
    second = yaml.safe_load(sidematter_path(path).read_text())
    assert set(first) == {"title", "memory"}
    assert set(first["memory"]) == {"id", "kind", "created"}
    assert set(second["memory"]) == {
        *("keywords", "tags", "context", "status"),
        *("revision", "updated", "updated_by"),
    }


@pytest.mark.requirement("176-agentic-memory", "FR-020", "FR-022")
def test_line_ends_of_windows_do_not_change_a_note(tmp_path):
    path = write_note(tmp_path, stored(new_note(text="One.\n\nTwo.")))
    before = read_note(path).note
    for file in (path, sidematter_path(path)):
        text = file.read_bytes().replace(b"\n", b"\r\n")
        file.write_bytes(b"\xef\xbb\xbf" + text if file == path else text)
    assert read_note(path).note == before


@pytest.mark.requirement("176-agentic-memory", "FR-020")
def test_a_correction_keeps_the_other_keys_and_the_comments():
    before = (
        "# Seen by Ann\ntopics: [sql]\nmemory:\n  status: active\n  mine: 1\n"
        "\n# Labels\nassigned:\n  topics: [a]\n"
    )
    after = with_attributes(before, stored(new_note(), revision=2))
    assert "# Seen by Ann\ntopics: [sql]\n" in after
    assert "# Labels\nassigned:\n  topics: [a]\n" in after
    memory = yaml.safe_load(after)["memory"]
    assert memory["revision"] == 2
    assert memory["mine"] == 1


def test_the_note_wins_over_its_sidematter(tmp_path, caplog):
    path = write_note(tmp_path, stored(new_note()))
    path.write_text(path.read_text().replace("  kind:", "  status: retired\n  kind:"))
    read = read_note(path)
    assert read.note.status == "retired"
    assert read.fixed == {"status"}
    assert "memory.status" in caplog.text


# The id and the version


@pytest.mark.requirement("176-agentic-memory", "FR-006")
@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Refund delay", "20261227-refund-delay"),
        ("L'Été à Zürich!", "20261227-l-ete-a-zurich"),
        ("L\u2019\u00e9t\u00e9", "20261227-l-ete"),
        ("../../etc/passwd", "20261227-etc-passwd"),
        ("🦆", "20261227-note"),
        ("料金", "20261227-note"),
        ("a" * 59 + " bcd", "20261227-" + "a" * 59),
    ],
)
def test_the_id_comes_from_the_date_and_the_title(title, expected):
    assert new_id(CREATED, title, set()) == expected


@pytest.mark.requirement("176-agentic-memory", "FR-006")
def test_an_id_that_is_taken_gets_a_number():
    taken = {"20261227-refund-delay", "20261227-refund-delay-2"}
    assert new_id(CREATED, "Refund delay", taken) == "20261227-refund-delay-3"


@pytest.mark.requirement("176-agentic-memory", "FR-022")
def test_the_version_is_that_of_the_search_result(tmp_path):
    path = write_note(tmp_path, stored(new_note(observed="2026-12-01")))
    side = sidematter_path(path)
    # A value of a person, which JSON stores in another form.
    side.write_text(side.read_text() + "  checked: 2026-12-28\n  1: one\n")
    read = read_note(path, locator="file://memory/note.md")
    chunk = Chunk(
        chunk_id="x",
        text=read.note.text,
        title=read.note.title,
        locator="file://memory/note.md",
        metadata=read.metadata,
    )
    found = note_from_metadata(chunk.text, chunk.title, chunk.metadata, chunk.locator)
    assert found == read.note
    assert found.version.startswith("1-") and len(found.version) == 10


@pytest.mark.requirement("176-agentic-memory", "FR-022")
@pytest.mark.parametrize("part", ["text", "tag"])
def test_the_version_changes_with_a_word_of_a_person(tmp_path, part):
    path = write_note(tmp_path, stored(new_note()))
    before = read_note(path).note
    file = path if part == "text" else sidematter_path(path)
    old, new = ("30 days", "31 days") if part == "text" else ("billing", "bills")
    file.write_text(file.read_text().replace(old, new))
    after = read_note(path).note
    assert after.revision == before.revision
    assert after.version != before.version


# The files that people change


@pytest.mark.requirement("176-agentic-memory", "FR-032")
def test_a_person_may_write_a_longer_text_and_fewer_keywords(tmp_path):
    note = stored(new_note(text="word " * 400, keywords=["one"], context=""))
    read = read_note(write_note(tmp_path, note))
    assert read.note.keywords == ["one"]
    assert len(read.warnings) == 3


@pytest.mark.requirement("176-agentic-memory", "FR-032")
def test_what_a_person_leaves_out_gets_a_value(tmp_path):
    path = tmp_path / "hand.md"
    path.write_text(
        "---\nmemory:\n  id: my-note\n  kind: episodic\n  created: 2026-12-27\n"
        "  status: active\n  tags: Billing Policy\n---\nBy hand.\n"
    )
    read = read_note(path)
    assert read.note.title == "my-note"
    assert read.note.tags == ["billing-policy"]
    assert read.note.created == datetime.datetime(2026, 12, 27, tzinfo=datetime.UTC)
    assert (read.note.revision, read.note.updated_by) == (1, "person")
    assert read.warnings


@pytest.mark.requirement("176-agentic-memory", "FR-032")
@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("  id: 20261227-refund-delay\n", "", "memory.id"),
        ("id: 20261227-refund-delay", "id: ../x", "memory.id"),
        ("kind: semantic", "kind: [a]", "memory.kind"),
        ("created: '2026-12-27T14:12:00Z'", "created: soon", "memory.created"),
        ("Refunds take 30 days for consumers.", "", "text"),
        ("title: Refund delay", "title: [", "does not parse"),
        ("status: active", "status: old", "memory.status"),
    ],
)
def test_a_file_that_is_not_a_note_says_why(tmp_path, old, new, expected):
    path = write_note(tmp_path, stored(new_note()))
    for file in (path, sidematter_path(path)):
        file.write_text(file.read_text().replace(old, new))
    with pytest.raises(InvalidNoteError, match=expected):
        read_note(path)


@pytest.mark.requirement("176-agentic-memory", "FR-032")
def test_a_page_without_front_matter_is_not_a_note(tmp_path):
    path = tmp_path / "README.md"
    path.write_text("# Memory\n\nHow we use it.\n")
    with pytest.raises(InvalidNoteError) as caught:
        read_note(path)
    assert len(caught.value.problems) == 4
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(InvalidNoteError, match="UTF-8"):
        read_note(path)


@pytest.mark.requirement("176-agentic-memory", "FR-018", "FR-032")
def test_links_that_a_person_wrote_badly_are_left_out(tmp_path):
    path = write_note(tmp_path, stored(new_note()))
    side = sidematter_path(path)
    side.write_text(side.read_text() + "  links: {related: other, similar: [x]}\n")
    read = read_note(path)
    assert read.note.links == NoteLinks(related=["other"])
    assert any("similar" in warning for warning in read.warnings)


@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_an_older_index_with_other_sources_is_still_read(tmp_path):
    note = stored(new_note())
    metadata = read_note(write_note(tmp_path, note)).metadata
    metadata["memory"]["sources"] = {"file://a.md": "1234abcd"}
    found = note_from_metadata(note.text, note.title, metadata, "file://memory/a.md")
    assert found.sources == []
