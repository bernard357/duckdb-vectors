"""Labels assigned to documents, sections and pages."""

import os

import pytest
import yaml

from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.config import Settings
from duckdb_vectors.edits import LabelError
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.labels import (
    Sections,
    Target,
    assign,
    assigned_labels,
    change_assigned,
    parse_target,
    without,
)
from duckdb_vectors.store import VectorStore

PAGE = "file://guide.md"
KNOWN = {
    PAGE: Sections(sections={"guide", "guide/engine"}),
    "file://report.pdf": Sections(pages={"1", "2"}),
    "file://notes/c#.md": Sections(sections={"c/a#b"}),
    "memory://note": Sections(),
    "file://gone.md": Sections(),
}


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "pages"
    (root / "notes").mkdir(parents=True)
    for name in ("guide.md", "report.pdf", "notes/c#.md"):
        (root / name).write_text("text")
    return root


def side(folder, name="guide.md"):
    return sidematter_path(folder / name)


def put(folder, *targets, kind="topic", label="Security", **options):
    held = [parse_target(target, KNOWN) for target in targets]
    return assign(folder, KNOWN, held, kind, label, **options)


@pytest.mark.requirement("170-knowledge-loop", "FR-012", "FR-013")
def test_a_label_goes_to_the_document_a_section_or_a_page(folder):
    answer = put(folder, PAGE, f"{PAGE}#guide/engine", "report.pdf#2")
    assert answer["changed"] == 2
    assert answer["documents"] == [PAGE, "file://report.pdf"]
    assert yaml.safe_load(side(folder).read_text()) == {
        "assigned": {
            "topics": ["Security"],
            "sections": {"guide/engine": {"topics": ["Security"]}},
        }
    }
    assert yaml.safe_load(side(folder, "report.pdf").read_text()) == {
        "assigned": {"pages": {2: {"topics": ["Security"]}}}
    }


@pytest.mark.requirement("170-knowledge-loop", "FR-016")
def test_twice_the_same_label_changes_nothing(folder):
    put(folder, PAGE)
    before = side(folder).read_text(), side(folder).stat().st_mtime_ns
    answer = put(folder, PAGE)
    assert (answer["changed"], answer["unchanged"]) == (0, 1)
    assert before == (side(folder).read_text(), side(folder).stat().st_mtime_ns)


@pytest.mark.requirement("170-knowledge-loop", "FR-012")
def test_removing_the_last_label_removes_what_is_empty(folder):
    put(folder, f"{PAGE}#guide", kind="concept", label="kb:engine")
    put(folder, f"{PAGE}#guide")
    put(folder, f"{PAGE}#guide", remove=True)
    assert yaml.safe_load(side(folder).read_text())["assigned"] == {
        "sections": {"guide": {"skos": {"subject": ["kb:engine"]}}}
    }
    put(folder, f"{PAGE}#guide", kind="concept", label="kb:engine", remove=True)
    assert not side(folder).exists()
    assert put(folder, PAGE, remove=True)["unchanged"] == 1
    assert not side(folder).exists()


@pytest.mark.requirement("170-knowledge-loop", "FR-023")
def test_the_rest_of_the_file_is_kept(folder):
    text = "# mine\nsections:\n  guide:  # by hand\n    topics: [Written]\n"
    side(folder).write_text(text)
    put(folder, PAGE)
    assert side(folder).read_text().startswith(text)
    put(folder, PAGE, remove=True)
    assert side(folder).read_text() == text


@pytest.mark.requirement("170-knowledge-loop", "FR-021")
def test_a_preview_changes_no_file(folder):
    assert put(folder, PAGE, dry_run=True)["changed"] == 1
    assert not side(folder).exists()


@pytest.mark.requirement("170-knowledge-loop", "FR-022")
@pytest.mark.parametrize(
    ("target", "reason"),
    [
        ("file://other.md", "not a document of the index"),
        ("../secret.md", "not a document of the index"),
        ("/etc/passwd", "not a document of the index"),
        ("memory://note", "added by a program"),
        ("file://gone.md", "run index"),
        (f"{PAGE}#nowhere", "no such section"),
    ],
)
def test_a_target_out_of_reach_is_reported(folder, target, reason):
    answer = put(folder, target, "report.pdf")
    assert answer["changed"] == 1
    assert reason in answer["skipped"][0]["reason"]
    assert answer["skipped_total"] == 1


@pytest.mark.parametrize(
    "text",
    [
        "a: [1\n",
        "- a\n",
        "assigned: Ada\n",
        "date: 2026-13-45\n",
        "a: !unknown b\n",
        b"\xff\xfe",
    ],
)
def test_a_file_that_cannot_be_edited_is_left_alone(folder, text):
    raw = text if isinstance(text, bytes) else text.encode()
    side(folder).write_bytes(raw)
    answer = put(folder, PAGE, "report.pdf")
    assert answer["changed"] == 1
    assert [item["target"] for item in answer["skipped"]] == [PAGE]
    assert side(folder).read_bytes() == raw


def test_a_failure_to_write_is_reported(folder, monkeypatch):
    def fails(*_arguments):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", fails)
    assert "Permission denied" in put(folder, PAGE)["skipped"][0]["reason"]


@pytest.mark.requirement("170-knowledge-loop", "FR-022")
def test_a_link_out_of_the_folder_is_refused(folder, tmp_path):
    outside = tmp_path / "outside.yaml"
    outside.write_text("owner: Ada\n")
    try:
        side(folder).symlink_to(outside)
    except OSError:
        pytest.skip("links need a permission on this system")
    assert "outside" in put(folder, PAGE)["skipped"][0]["reason"]
    assert outside.read_text() == "owner: Ada\n"


def test_a_target_is_read_whatever_its_separators():
    assert parse_target("guide.md", KNOWN) == Target(locator=PAGE)
    assert parse_target("notes/c#.md", KNOWN) == Target(locator="file://notes/c#.md")
    assert parse_target("file://notes/c#.md#c/a#b", KNOWN) == Target(
        locator="file://notes/c#.md", section="c/a#b"
    )


@pytest.mark.requirement("170-knowledge-loop", "FR-012")
def test_exclusions_cover_a_section_or_its_document():
    page, section = Target(locator="a"), Target(locator="a", section="s")
    other = Target(locator="b", section="s")
    assert without([page, section, other, other], [section]) == [page, other]
    assert without([page, section, other], [page]) == [other]


def test_an_exclusion_that_leaves_out_nothing_is_refused():
    """A typo, or a section of a member that is a whole document."""
    page = Target(locator="a")
    for wrong in (Target(locator="b"), Target(locator="a", section="s")):
        with pytest.raises(LabelError, match="not a member"):
            without([page], [wrong])


def test_labels_written_by_hand_in_the_key_are_kept():
    current = {"topics": "One", "note": "mine"}
    changed = change_assigned(
        current, [Target(locator="a")], Sections(), "topic", "Two"
    )
    assert changed == {"topics": ["One", "Two"], "note": "mine"}


def test_the_ranking_is_the_same_after_an_assignment(tmp_path):
    """A label goes to the filters, not to the text that search compares."""
    words = ["turbine blade", "wing flap spar", "cabin seat", "rotor turbine shaft"]
    for number, text in enumerate(words):
        (tmp_path / f"{number}.md").write_text(f"# Part {number}\n\n{text}.\n")
    settings = Settings(db_path=str(tmp_path / "x.duckdb"), backend="hashing")

    def ranking():
        with VectorStore(settings=settings) as store:
            index_folder(store, str(tmp_path))
            found = store.query("turbine wing seat", top_k=10)
            labelled = [hit.chunk.metadata.get("topics") for hit in found]
            return [(hit.chunk.chunk_id, hit.score) for hit in found], labelled

    before, _ = ranking()
    known = {f"file://{number}.md": Sections() for number in range(4)}
    targets = [Target(locator=locator) for locator in known]
    assert assign(tmp_path, known, targets, "topic", "Turbine")["changed"] == 4
    after, labelled = ranking()
    assert labelled == [["Turbine"]] * 4
    assert after == before


def test_a_document_without_headings_is_labelled_as_a_whole(folder):
    known = {"file://guide.md": Sections()}
    target = Target(locator="file://guide.md", section="")
    assert assign(folder, known, [target], "topic", "X")["changed"] == 1
    assert yaml.safe_load(side(folder).read_text()) == {"assigned": {"topics": ["X"]}}
    answer = assign(folder, KNOWN, [target], "topic", "Y")
    assert "before the first heading" in answer["skipped"][0]["reason"]


def test_the_assigned_labels_are_listed(folder):
    put(folder, PAGE, "report.pdf#2")
    put(folder, f"{PAGE}#guide", kind="concept", label="kb:engine")
    (folder / "broken.md.sidematter.yaml").write_text("assigned: [\n")
    assert list(assigned_labels(folder, "topic")) == [
        (folder / "guide.md", "Security"),
        (folder / "report.pdf", "Security"),
    ]
    assert list(assigned_labels(folder, "concept")) == [
        (folder / "guide.md", "kb:engine")
    ]
