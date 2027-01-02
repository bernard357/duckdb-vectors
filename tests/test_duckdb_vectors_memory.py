"""The memory of an agent: writing, limits, corrections, several writers."""

import datetime
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from development.memory_testing import (
    memory_base,
    new_note,
    stored,
    write_note,
)
from duckdb_vectors import memory as memory_module
from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locks import file_lock
from duckdb_vectors.manifest import MANIFEST_NAME, load_manifest
from duckdb_vectors.memory import Correction, Memory, MemoryRefusedError
from duckdb_vectors.notes import NoteLinks
from duckdb_vectors.store import VectorStore

NO_SYMLINK = pytest.mark.skipif(os.name == "nt", reason="links need a privilege")


@pytest.fixture
def root(tmp_path) -> Path:
    memory_base(tmp_path)
    return tmp_path


@pytest.fixture
def memory(root):
    manifest = load_manifest(root)
    with VectorStore(manifest=manifest) as store:
        yield Memory(store, manifest)


def opened(root: Path) -> Memory:
    manifest = load_manifest(root)
    return Memory(VectorStore(manifest=manifest), manifest)


def files(root: Path) -> dict[str, bytes]:
    """Every file, except the database and the work folder."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and ".duckdb" not in path.suffixes
        and ".duckdb-vectors" not in path.relative_to(root).parts
    }


def note_file(root: Path, note_id: str) -> Path:
    return next((root / "pages" / "memory").rglob(f"{note_id}.md"))


def refused(code: str, match: str | None = None):
    return pytest.raises(
        MemoryRefusedError, match=match, check=lambda error: error.code == code
    )


# Where the notes are, for a reader that has only the database


@pytest.mark.requirement("203-typescript-notes", "FR-007")
def test_indexing_records_where_the_notes_are(root):
    manifest = load_manifest(root)
    with VectorStore(manifest=manifest) as store:
        index_folder(store, manifest.pages)
        assert store.read_state("memory_prefix") == "file://memory/"
    path = root / MANIFEST_NAME
    path.write_text(path.read_text().split("memory:")[0])
    manifest = load_manifest(root)
    with VectorStore(manifest=manifest) as store:
        index_folder(store, manifest.pages)
        assert store.read_state("memory_prefix") is None


@pytest.mark.requirement("203-typescript-notes", "FR-007")
def test_a_note_records_where_the_notes_are(memory, root):
    memory.write([new_note()])
    with VectorStore(manifest=load_manifest(root)) as store:
        assert store.read_state("memory_prefix") == "file://memory/"


# Story 1: keep a note and find it again


@pytest.mark.requirement("176-agentic-memory", "FR-006", "FR-025", "FR-026", "FR-009")
def test_a_note_is_written_and_found_at_once(memory, root):
    [written] = memory.write([new_note(keywords=["zorglub", "b", "c"])])
    note = written.note
    day = datetime.datetime.now(datetime.UTC)
    assert (written.outcome, written.searchable, written.reason) == (
        *("written", True),
        "",
    )
    assert note.id == f"{day:%Y%m%d}-refund-delay"
    assert note.locator == f"file://memory/{day:%Y}/{note.id}.md"
    assert (note.status, note.revision, note.updated_by) == ("active", 1, "agent")
    [(found, score)] = memory.search("zorglub")
    assert found == note
    assert score > 0
    assert memory.get(note.id) == note


@pytest.mark.requirement("176-agentic-memory", "FR-025", "FR-029")
def test_the_locator_of_a_note_can_be_read(memory):
    [written] = memory.write([new_note(text="# One\n\nx\n\n# Two\n\ny")])
    text = memory._store.get_document(written.note.locator, line_numbers=False).text
    assert text.endswith("# One\n\nx\n\n# Two\n\ny")


@pytest.mark.requirement("176-agentic-memory", "FR-006")
def test_the_same_title_on_one_day_gives_two_ids(memory):
    first, second, third = memory.write(
        [new_note(), new_note(text="Other."), new_note(text="Third.", title="🦆")]
    )
    assert second.note.id == f"{first.note.id}-2"
    assert third.note.id.endswith("-note")
    [fourth] = memory.write([new_note(text="Fourth.")])
    assert fourth.note.id == f"{first.note.id}-3"


@pytest.mark.requirement("176-agentic-memory", "FR-013")
def test_the_text_of_an_active_note_is_not_written_twice(memory, root):
    [first] = memory.write([new_note()])
    before = files(root)
    again, other, twice = memory.write(
        [
            new_note(title="Again", text="Refunds take 30 days for consumers.\r\n"),
            new_note(text="Other."),
            new_note(text="Other."),
        ]
    )
    assert (again.outcome, again.note) == ("exists", first.note)
    assert other.outcome == "written"
    assert (twice.outcome, twice.note.id) == ("exists", other.note.id)
    assert len(files(root)) == len(before) + 2
    memory.correct(first.note.id, first.note.version, status="retired")
    assert memory.write([new_note()])[0].outcome == "written"


@pytest.mark.requirement("176-agentic-memory", "FR-007")
def test_every_problem_of_every_note_is_told_and_nothing_is_written(memory, root):
    before = files(root)
    with refused("invalid") as caught:
        memory.write([new_note(), new_note(title="", tags=[]), new_note(kind="x")])
    lines = str(caught.value).splitlines()
    assert [line[:7] for line in lines] == ["note 2:", "note 2:", "note 3:"]
    for notes in ([], [new_note()] * 21):
        with refused("invalid", "1 to 20"):
            memory.write(notes)
    assert files(root) == before


@pytest.mark.requirement("176-agentic-memory", "FR-018")
def test_a_link_to_an_unknown_note_is_refused_with_the_closest(memory, root):
    [first] = memory.write([new_note()])
    before = files(root)
    links = NoteLinks(related=[f"{first.note.id}x"])
    with refused("unknown-note", first.note.id):
        memory.write([new_note(text="Other.", links=links)])
    with refused("unknown-note", first.note.id):
        memory.get("nothing")
    assert files(root) == before


@pytest.mark.requirement("176-agentic-memory", "FR-011", "FR-023")
@pytest.mark.parametrize("failing", range(5))
def test_a_failure_at_any_file_leaves_nothing(memory, root, monkeypatch, failing):
    [old] = memory.write([new_note(text="Old.")])
    before = files(root)
    replace, calls = memory_module.replace_file, []

    def fail(path, text):
        if len(calls) == failing:
            raise OSError("the disk is full")
        calls.append(path)
        replace(path, text)

    monkeypatch.setattr(memory_module, "replace_file", fail)
    links = NoteLinks(supersedes=[old.note.id])
    with pytest.raises(OSError, match="disk is full"):
        memory.write([new_note(links=links), new_note(text="Two.")])
    assert files(root) == before
    monkeypatch.undo()
    assert len(memory.write([new_note(links=links), new_note(text="Two.")])) == 2


@pytest.mark.requirement("176-agentic-memory", "FR-023")
def test_the_sidematter_is_written_before_its_note(memory, monkeypatch):
    seen = []
    monkeypatch.setattr(memory_module, "replace_file", lambda p, t: seen.append(p.name))
    with pytest.raises(OSError):  # Nothing is there to be read again.
        memory.write([new_note()])
    assert seen[0].endswith(".sidematter.yaml")
    assert seen[1].endswith(".md")


@pytest.mark.requirement("176-agentic-memory", "FR-012")
def test_a_trial_changes_nothing(memory, root):
    [old] = memory.write([new_note(text="Old.")])
    before = files(root)
    links = NoteLinks(supersedes=[old.note.id])
    planned = memory.write([new_note(links=links), new_note(text="b")], dry_run=True)
    assert [one.outcome for one in planned] == ["planned", "planned"]
    assert planned[0].note.id.endswith("-refund-delay-2")
    assert planned[0].note.locator.endswith("-refund-delay-2.md")
    trial = memory.correct(old.note.id, old.note.version, tags=["x"], dry_run=True)
    assert (trial.outcome, trial.note.tags) == ("planned", ["x"])
    with refused("invalid"):
        memory.write([new_note(title="")], dry_run=True)
    assert files(root) == before
    assert len(memory.search("refund", status=None)) == 1


@pytest.mark.requirement("176-agentic-memory", "FR-031")
def test_a_note_that_cannot_be_indexed_is_kept_and_told(memory, root, monkeypatch):
    def locked(*args):
        raise TimeoutError("the database is held")

    monkeypatch.setattr(memory_module, "index_files", locked)
    [written] = memory.write([new_note()])
    assert (written.outcome, written.searchable) == ("written", False)
    assert "the database is held" in written.reason
    assert memory.search("refund") == []
    index_folder(memory._store, root / "pages")
    assert memory.search("refund")[0][0] == written.note


@pytest.mark.requirement("176-agentic-memory", "FR-025", "FR-027")
def test_a_search_gives_active_notes_only_by_default(memory, root):
    [old] = memory.write([new_note(text="Refunds: 30 days.")])
    links = NoteLinks(supersedes=[old.note.id])
    [new] = memory.write([new_note(text="Refunds: 14 days.", links=links)])
    index_folder(memory._store, root / "pages")

    def ids(**options):
        return {note.id for note, _ in memory.search("refunds policy", **options)}

    assert ids() == {new.note.id}
    assert ids(status="superseded") == {old.note.id}
    assert ids(status=None) == {old.note.id, new.note.id}
    assert ids(filter={"memory.status": "superseded"}) == {old.note.id}
    assert ids(filter={"memory.tags": "travel"}) == set()
    # The store finds notes among documents, as before.
    hits = memory._store.query("refunds policy")
    assert {hit.chunk.locator for hit in hits} >= {"file://policy.md", new.note.locator}


# Story 2: limits


@pytest.mark.requirement("176-agentic-memory", "FR-008")
def test_writing_is_off_by_default(root):
    memory_base(root, write=False)
    note = stored(new_note())
    write_note(root / "pages" / "memory", note)
    before = files(root)
    memory = opened(root)
    current = memory.get(note.id)
    with refused("read-only", "memory.write: true"):
        memory.write([new_note(text="Other.")])
    with refused("read-only", "memory.write: true"):
        memory.correct(note.id, current.version, tags=["x"])
    assert files(root) == before


@pytest.mark.requirement("176-agentic-memory", "FR-008")
def test_the_right_on_labels_gives_none_on_notes(root):
    memory_base(root, write=False, extra="mcp: {write: true}\n")
    with refused("read-only"):
        opened(root).write([new_note()])


def test_a_base_without_a_section_has_no_memory(root):
    manifest = load_manifest(root)
    manifest.memory = None
    with refused("no-memory", "manifest"):
        Memory(VectorStore(manifest=manifest), manifest)


@pytest.mark.parametrize("rule", [".gitignore", "ignore", "recursive"])
def test_a_folder_that_is_not_indexed_is_refused(root, rule):
    extra = {
        "ignore": "indexing: {ignore: [memory]}\n",
        "recursive": "recursive: false\n",
    }
    memory_base(root, extra=extra.get(rule, ""))
    if rule == ".gitignore":
        (root / "pages" / ".gitignore").write_text("memory/\n")
    with refused("ignored", "would not be found"):
        opened(root)


@NO_SYMLINK
@pytest.mark.requirement("176-agentic-memory", "FR-010")
@pytest.mark.parametrize("place", ["folder", "year", "note"])
def test_a_link_never_leads_a_write_outside(root, place):
    """Checks success criterion 5: no file changes outside the memory."""
    outside, folder = root / "outside", root / "pages" / "memory"
    outside.mkdir()
    if place == "folder":
        folder.symlink_to(outside)
    elif place == "year":
        folder.mkdir()
        (folder / f"{datetime.datetime.now(datetime.UTC):%Y}").symlink_to(outside)
    else:
        note = stored(new_note())
        real = write_note(outside, note)
        folder.mkdir()
        (folder / real.name).symlink_to(real)
        side = sidematter_path(real)
        (folder / side.name).symlink_to(side)
    before = files(root)
    with refused("outside", "symbolic links"):
        memory = opened(root)
        if place == "note":
            current = memory.get(note.id)
            memory.correct(note.id, current.version, tags=["x"])
        else:
            memory.write([new_note()])
    assert files(root) == before


@pytest.mark.requirement("176-agentic-memory", "FR-010")
def test_titles_and_ids_do_not_lead_outside(memory, root):
    before = files(root)
    titles = ["../../up", "/etc/passwd", "a\\..\\b", "C:\\x", "CON", "."]
    written = memory.write(
        [new_note(title=title, text=title) for title in titles],
    )
    for id in ("../policy", "/etc/passwd", "../../pages/policy"):
        with refused("unknown-note"):
            memory.correct(id, "1-00000000", tags=["x"])
    after = files(root)
    assert {name: after[name] for name in before} == before
    added = set(after) - set(before)
    assert len(added) == 2 * len(written)
    assert all(name.startswith("pages/memory/20") for name in added)


# Story 3: corrections


@pytest.mark.requirement("176-agentic-memory", "FR-014", "FR-015", "FR-026")
def test_a_correction_changes_the_attributes_and_not_the_text(memory, root):
    note = memory.write([new_note()])[0].note
    before = note_file(root, note.id).read_bytes()
    result = memory.correct(note.id, note.version, tags=["Blorpish x"], by="person")
    assert (result.outcome, result.searchable) == ("corrected", True)
    now = result.note
    assert (now.revision, now.tags, now.updated_by) == (2, ["blorpish-x"], "person")
    assert now.updated >= note.updated
    same = {"revision", "tags", "updated", "updated_by", "version"}
    assert now.model_dump(exclude=same) == note.model_dump(exclude=same)
    assert note_file(root, note.id).read_bytes() == before
    assert [found for found, _ in memory.search("blorpish")] == [now]


@pytest.mark.requirement("176-agentic-memory", "FR-014")
def test_what_is_written_once_cannot_be_given(memory):
    note = memory.write([new_note()])[0].note
    for name in ("text", "title", "kind", "created", "observed", "origin"):
        with pytest.raises(TypeError):
            memory.correct(note.id, note.version, **{name: "x"})


@pytest.mark.requirement("176-agentic-memory", "FR-015")
def test_a_correction_that_changes_nothing_keeps_the_revision(memory, root):
    note = memory.write([new_note()])[0].note
    before = files(root)
    result = memory.correct(note.id, note.version, tags=["Billing"], status="active")
    assert result.note == note
    assert files(root) == before


@pytest.mark.requirement("176-agentic-memory", "FR-007", "FR-015")
def test_a_wrong_correction_is_refused(memory, root):
    note = memory.write([new_note()])[0].note
    before = files(root)
    with refused("invalid") as caught:
        memory.correct(note.id, note.version, tags=[], keywords=["a"], context="")
    assert len(str(caught.value).splitlines()) == 3
    with refused("loop"):
        memory.correct(note.id, note.version, links=NoteLinks(related=[note.id]))
    with refused("unknown-note"):
        memory.correct(note.id, note.version, links=NoteLinks(related=["other"]))
    assert files(root) == before


@pytest.mark.requirement("176-agentic-memory", "FR-016")
def test_a_correction_of_an_older_copy_is_refused_with_the_current_note(memory):
    note = memory.write([new_note()])[0].note
    first = memory.correct(note.id, note.version, tags=["one"]).note
    with refused("conflict", first.version) as caught:
        memory.correct(note.id, note.version, tags=["two"])
    assert caught.value.current == first
    assert memory.correct(note.id, first.version, tags=["two"]).note.revision == 3


@pytest.mark.requirement("176-agentic-memory", "FR-017", "FR-019")
def test_a_new_note_supersedes_an_older_one(memory):
    old = memory.write([new_note(text="30 days.")])[0].note
    links = NoteLinks(supersedes=[old.id])
    new = memory.write([new_note(text="14 days.", links=links)])[0].note
    marked = memory.get(old.id)
    assert (marked.status, marked.revision, marked.text) == ("superseded", 2, old.text)
    assert new.links == links
    # It stays with both of its successors.
    memory.write([new_note(text="10 days.", links=links)])
    assert memory.get(old.id) == marked


@pytest.mark.requirement("176-agentic-memory", "FR-017", "FR-019")
def test_a_correction_supersedes_and_a_status_comes_back(memory):
    a, b = (w.note for w in memory.write([new_note(text="a"), new_note(text="b")]))
    a = memory.correct(a.id, a.version, status="retired").note
    b = memory.correct(b.id, b.version, links=NoteLinks(supersedes=[a.id])).note
    assert (b.revision, b.links.supersedes) == (2, [a.id])
    a = memory.get(a.id)
    assert (a.status, a.revision) == ("superseded", 3)
    # Without the link, the status of the target stays.
    b = memory.correct(b.id, b.version, links=NoteLinks()).note
    assert (b.links, memory.get(a.id)) == (NoteLinks(), a)
    assert memory.correct(a.id, a.version, status="active").note.status == "active"


@pytest.mark.requirement("176-agentic-memory", "FR-019")
def test_a_chain_of_replacements_never_comes_back(memory, root):
    a = memory.write([new_note(text="a")])[0].note
    b = memory.write([new_note(text="b", links=NoteLinks(supersedes=[a.id]))])[0].note
    c = memory.write([new_note(text="c", links=NoteLinks(supersedes=[b.id]))])[0].note
    a = memory.get(a.id)
    before = files(root)
    for target in (b.id, c.id, a.id):
        with refused("loop"):
            memory.correct(a.id, a.version, links=NoteLinks(supersedes=[target]))
    assert files(root) == before


# Story 4: files that people change


@pytest.mark.requirement("176-agentic-memory", "FR-022")
@pytest.mark.parametrize("indexed", [False, True])
def test_the_correction_of_a_person_is_not_covered(memory, root, indexed):
    note = memory.write([new_note()])[0].note
    side = sidematter_path(note_file(root, note.id))
    side.write_text(side.read_text().replace("- billing", "- by-hand"))
    if indexed:
        index_folder(memory._store, root / "pages")
        assert memory.search("refund")[0][0].tags == ["by-hand"]
    with refused("conflict") as caught:
        memory.correct(note.id, note.version, tags=["agent"])
    assert caught.value.current.tags == ["by-hand"]
    assert caught.value.current.revision == 1
    # What a search gave is enough to correct it.
    if indexed:
        found = memory.search("refund")[0][0]
        assert (
            memory.correct(found.id, found.version, tags=["agent"]).note.revision == 2
        )


@pytest.mark.requirement("176-agentic-memory", "FR-022")
def test_an_attribute_in_the_note_itself_cannot_be_corrected(memory, root):
    note = memory.write([new_note()])[0].note
    path = note_file(root, note.id)
    path.write_text(path.read_text().replace("  kind:", "  tags: [mine]\n  kind:"))
    note = memory.get(note.id)
    before = files(root)
    with refused("invalid", "memory.tags is in the note itself"):
        memory.correct(note.id, note.version, tags=["x"])
    assert files(root) == before
    assert memory.correct(note.id, note.version, context="Other.").note.revision == 2


def test_a_moved_note_keeps_its_id_and_two_files_with_one_id_are_refused(memory, root):
    note = memory.write([new_note()])[0].note
    path = note_file(root, note.id)
    target = root / "pages" / "memory" / "billing" / "delay.md"
    target.parent.mkdir()
    sidematter_path(path).rename(sidematter_path(target))
    path.rename(target)
    moved = memory.get(note.id)
    assert moved.locator == "file://memory/billing/delay.md"
    assert moved.version == note.version
    memory.write([new_note(text="Other.", links=NoteLinks(related=[note.id]))])
    write_note(root / "pages" / "memory", note)
    with refused("ambiguous", "billing/delay.md"):
        memory.correct(note.id, note.version, tags=["x"])


# Story 5: several writers


@pytest.mark.requirement("176-agentic-memory", "FR-016", "FR-030")
def test_a_busy_lock_writes_nothing(memory, root):
    before = files(root)
    memory._store.settings.lock_timeout = 0.1
    with file_lock(root / ".duckdb-vectors" / "memory.lock", 1):
        with refused("busy"):
            memory.write([new_note()])
    assert files(root) == before
    assert memory.write([new_note()])[0].searchable


WRITER = """
import json, sys
from duckdb_vectors.manifest import load_manifest
from duckdb_vectors.memory import Correction, Memory, MemoryRefusedError
from duckdb_vectors.store import VectorStore
from development.memory_testing import new_note

root, name, count, mode = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
manifest = load_manifest(root)
store = VectorStore(manifest=manifest)
store.settings.lock_timeout = 60
memory = Memory(store, manifest)
print("ready", flush=True)
sys.stdin.readline()
won = 0
for number in range(count):
    if mode == "write":
        words = [f"{name}{number}", name, "note"]
        text = f"Note {number} of {name}."
        [one] = memory.write([new_note(text=text, title=text, keywords=words)])
        won += one.searchable
    else:
        note = sys.stdin.readline().split()
        try:
            memory.correct(note[0], note[1], context=f"{name} {number}.")
            print("won", flush=True)
        except MemoryRefusedError as error:
            print(error.code, flush=True)
print(won, flush=True)
"""


def writer(root: Path, name: str, count: int, mode: str) -> subprocess.Popen:
    process = subprocess.Popen(
        [sys.executable, "-c", WRITER, str(root), name, str(count), mode],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    assert process.stdout.readline().strip() == "ready"
    return process


def say(process: subprocess.Popen, line: str) -> None:
    process.stdin.write(f"{line}\n")
    process.stdin.flush()


@pytest.mark.requirement("176-agentic-memory", "FR-016", "FR-030")
def test_one_of_two_corrections_of_the_same_copy_succeeds(memory):
    """Checks success criterion 4 with fewer trials than the quickstart."""
    trials = int(os.environ.get("MEMORY_TRIALS", "10"))
    root = memory._pages.parent
    note = memory.write([new_note()])[0].note
    memory._store.close()
    pair = [writer(root, name, trials, "correct") for name in ("ann", "bob")]
    for process in pair:
        say(process, "go")
    for _ in range(trials):
        for process in pair:
            say(process, f"{note.id} {note.version}")
        outcomes = [process.stdout.readline().strip() for process in pair]
        assert sorted(outcomes) == ["conflict", "won"]
        after = memory.get(note.id)
        assert after.revision == note.revision + 1
        note = after
    for process in pair:
        process.communicate(timeout=30)


@pytest.mark.requirement("176-agentic-memory", "FR-030")
def test_no_note_is_lost_while_two_processes_write_and_a_run_goes_on(memory):
    """Checks success criterion 3 with fewer notes than the quickstart."""
    count = int(os.environ.get("MEMORY_NOTES", "10"))
    root = memory._pages.parent
    memory._store.close()
    pair = [writer(root, name, count, "write") for name in ("ann", "bob")]
    stop = threading.Event()
    runs = []

    def index() -> None:
        while not stop.is_set():
            with VectorStore(manifest=load_manifest(root)) as store:
                store.settings.lock_timeout = 60
                runs.append(index_folder(store, root / "pages", batch_size=1))

    thread = threading.Thread(target=index)
    thread.start()
    for process in pair:
        say(process, "go")
    for process in pair:
        out, _ = process.communicate(timeout=300)
        assert process.returncode == 0, out
    stop.set()
    thread.join()
    assert runs
    with VectorStore(manifest=load_manifest(root)) as store:
        rows = store._con.execute(
            "SELECT count(*) FROM chunks WHERE note_tags <> ''"
        ).fetchone()
        assert rows == (2 * count,)
        for name in ("ann", "bob"):
            for number in range(count):
                assert len(store._text_ranking(f"{name}{number}", 5, None, None)) == 1
    notes = [name for name in files(root) if name.endswith(".md") and "memory/" in name]
    assert len(notes) == 2 * count


def test_the_answers_are_plain_data(memory):
    [written] = memory.write([new_note(origin=["session:abc"])])
    data = json.loads(written.model_dump_json())
    assert data["note"]["origin"] == ["session:abc"]
    assert data["note"]["links"]["supersedes"] == []


# Phase 2: what the tools of an agent read


@pytest.mark.requirement("176-memory-tools", "FR-001", "FR-002")
def test_the_recent_notes_come_first(memory, root):
    for day in (3, 1, 2):
        note = new_note(text=f"Day {day}.", kind="episodic")
        created = datetime.datetime(2026, 12, day, tzinfo=datetime.UTC)
        write_note(
            root / "pages" / "memory",
            stored(note, id=f"day-{day}", created=created),
        )
    write_note(
        root / "pages" / "memory",
        stored(new_note(text="Gone."), id="gone", status="retired"),
    )
    index_folder(memory._store, root / "pages")

    def ids(*arguments, **options) -> list[str]:
        return [note.id for note in memory.recent(*arguments, **options)]

    assert ids() == ["day-3", "day-2", "day-1"]
    assert ids(2) == ["day-3", "day-2"]
    assert ids(filter={"memory.created": {"lt": "2026-12-03"}}) == ["day-2", "day-1"]
    assert ids(filter={"memory.status": "retired"}) == ["gone"]
    assert ids(filter={"memory.kind": "procedural"}) == []


@pytest.mark.requirement("176-memory-tools", "FR-001")
def test_notes_of_the_same_second_follow_what_they_observed(memory, root):
    created = datetime.datetime(2026, 12, 27, 16, 43, 33, tzinfo=datetime.UTC)
    seen = {
        "a": datetime.date(2023, 10, 20),
        "b": datetime.datetime(2023, 10, 22, 9, 55, tzinfo=datetime.UTC),
        "c": datetime.date(2023, 10, 22),
        # Without a date, what a note says was seen when it was written.
        "d": None,
    }
    for name, observed in seen.items():
        note = new_note(text=f"Note {name}.", observed=observed)
        write_note(root / "pages" / "memory", stored(note, id=name, created=created))
    older = created - datetime.timedelta(seconds=1)
    note = new_note(text="Older.", observed=datetime.date(2026, 12, 27))
    write_note(root / "pages" / "memory", stored(note, id="e", created=older))
    index_folder(memory._store, root / "pages")
    assert [note.id for note in memory.recent()] == ["d", "b", "c", "a", "e"]


@pytest.mark.requirement("176-memory-tools", "FR-004")
def test_the_notes_of_the_index_have_the_version_of_the_files(memory):
    memory.write([new_note(origin=["file://policy.md"], observed="2026-12-01")])
    [note] = memory.recent()
    assert note == memory.get(note.id)


@pytest.mark.requirement("176-memory-tools", "FR-001", "FR-002", "FR-005")
def test_notes_are_read_by_id_with_the_links_that_come_to_them(memory):
    [old] = memory.write([new_note(title="Old", text="It was 14 days.")])
    old_id = old.note.id
    links = NoteLinks(supersedes=[old_id], supports=[old_id])
    [new] = memory.write([new_note(title="New", links=links)])
    notes, unknown = memory.read([new.note.id, old_id, "20261227-olt", old_id])
    assert [note.id for note in notes] == [new.note.id, old_id]
    assert notes[1].status == "superseded"
    assert list(unknown) == ["20261227-olt"]
    assert old_id in unknown["20261227-olt"]
    assert memory.linked_from([new.note.id, old_id]) == {
        old_id: {"supports": [new.note.id], "supersedes": [new.note.id]}
    }
    assert memory.linked_from([]) == {}


# Phase 2: what the tools of an agent write


def written_one(memory, **changes):
    [written] = memory.write([new_note(**changes)])
    return written.note


def alike(similar: str):
    """Texts with the same words: the hashing embedder finds them similar."""
    return {"text": f"Refunds of Atlas take 30 days {similar}", "title": similar}


@pytest.mark.requirement("176-memory-tools", "FR-008", "FR-009")
def test_a_new_note_comes_with_the_close_ones(memory):
    first = written_one(memory, **alike("today"))
    other = written_one(
        memory,
        title="Lunch",
        text="Everybody eats soup at noon.",
        keywords=["soup", "noon", "eat"],
        tags=["life"],
        context="Habit of a kitchen.",
    )
    new = written_one(memory, **alike("now"))
    [close] = memory.close_to([new])
    assert [note.id for note in close] == [first.id, other.id]
    assert close[0].similarity > close[1].similarity
    assert [note.probable_duplicate for note in close] == [True, False]
    assert close[0].model_dump(exclude={"similarity", "probable_duplicate"}) == {
        "id": first.id,
        "title": "today",
        "context": first.context,
        "status": "active",
        "version": first.version,
    }
    assert memory.close_to([]) == []


@pytest.mark.requirement("176-memory-tools", "FR-008", "FR-009")
def test_replaced_notes_are_never_duplicates_and_come_after_the_active_ones(memory):
    olds = [written_one(memory, **alike(f"old {n}")) for n in range(6)]
    active = written_one(memory, title="Lunch", text="Soup at noon.", tags=["life"])
    for old in olds:
        memory.correct(old.id, old.version, status="retired")
    [close] = memory.close_to([written_one(memory, **alike("old"))])
    assert len(close) == 5
    assert active.id in [note.id for note in close]
    assert {n.status for n in close if n.id != active.id} == {"retired"}
    assert not any(n.probable_duplicate for n in close if n.status == "retired")
    assert [n.similarity for n in close] == sorted(
        (n.similarity for n in close), reverse=True
    )


@pytest.mark.requirement("176-memory-tools", "FR-008", "FR-009", "FR-015")
@pytest.mark.parametrize("dry_run", [True, False])
def test_the_notes_of_one_call_are_compared_and_not_what_they_replace(
    memory, root, dry_run
):
    old = written_one(memory, **alike("yesterday"))
    before = files(root)
    links = NoteLinks(supersedes=[old.id])
    notes = [new_note(**alike("one"), links=links), new_note(**alike("two"))]
    results = memory.write(notes, dry_run=dry_run)
    one, two = memory.close_to([result.note for result in results])
    assert [note.id for note in one] == [results[1].note.id]
    # The old note is not active any more, so it does not hide the pair.
    assert one[0].probable_duplicate
    assert results[0].note.id in [note.id for note in two]
    assert (files(root) == before) is dry_run


@pytest.mark.requirement("176-memory-tools", "FR-010")
def test_new_tags_come_with_the_close_ones(memory):
    written_one(memory, tags=["invoices", "well-being"])
    gone = written_one(memory, text="Gone.", tags=["refunds"])
    memory.correct(gone.id, gone.version, status="retired")
    notes = memory.write(
        [
            new_note(text="a", tags=["invoice", "well-being", "refund"]),
            new_note(text="b", tags=["wellbeing", "trip"]),
            new_note(text="c", tags=["trips"]),
        ]
    )
    assert memory.close_tags([written.note for written in notes]) == [
        {"invoice": ["invoices"]},
        {"wellbeing": ["well-being"], "trip": ["trips"]},
        {"trips": ["trip"]},
    ]


@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_a_note_keeps_the_hash_of_its_documents(memory, root):
    outside = root / "secret.md"
    outside.write_text("secret")
    origin = [
        "file://policy.md",
        "file://missing.md",
        "file://../secret.md",
        "https://example.com/policy.md",
        "session of 2026-12-27",
        "memory://policy.md",
    ]
    note = written_one(memory, origin=origin)
    [source] = note.sources
    digest, _, locator = source.partition(" ")
    assert (len(digest), locator) == (8, "file://policy.md")
    assert memory.get(note.id) == note
    assert memory.recent()[0] == note
    assert "sources" not in note_file(root, note.id).read_text()
    rows = memory._store._con.execute(
        "SELECT value FROM chunk_attributes WHERE path = '$.memory.sources[*]'"
    ).fetchall()
    assert rows == [(source,)]
    # The line ends of Windows make no difference.
    policy = root / "pages" / "policy.md"
    for text, newline in (("Unix.", "\n"), ("Windows.", "\r\n")):
        policy.write_text(policy.read_text(), newline=newline)
        assert written_one(memory, text=text, origin=origin[:1]).sources == [source]
    assert written_one(memory, text="None.").sources == []


@NO_SYMLINK
@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_a_link_out_of_the_pages_is_not_a_source(memory, root):
    (root / "secret.md").write_text("secret")
    (root / "pages" / "link.md").symlink_to(root / "secret.md")
    assert written_one(memory, origin=["file://link.md"]).sources == []


@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_an_id_and_a_version_confirm_a_note_whose_document_changed(memory, root):
    note = written_one(memory, origin=["file://policy.md"])
    same = Correction(id=note.id, version=note.version)
    [result] = memory.correct_many([same])
    assert (result.outcome, result.note) == ("unchanged", note)
    (root / "pages" / "policy.md").write_text("# Policy\n\nNew delay.\n")
    [planned] = memory.correct_many([same], dry_run=True)
    assert (planned.outcome, memory.get(note.id)) == ("planned", note)
    [result] = memory.correct_many([same])
    assert result.outcome == "corrected"
    assert result.note.revision == 2
    assert result.note.sources != note.sources
    assert result.note == memory.get(note.id) == memory.recent()[0]


@pytest.mark.requirement("176-memory-tools", "FR-011", "FR-012")
def test_outdated_corrections_are_put_aside_and_the_others_are_made(memory):
    a, b, c = (written_one(memory, text=text, title=text) for text in "abc")
    newer = memory.correct(b.id, b.version, tags=["newer"], by="person").note
    results = memory.correct_many(
        [
            Correction(id=a.id, version=a.version, tags=["Mine"], context="New."),
            Correction(id=b.id, version=b.version, tags=["mine"]),
            Correction(id=c.id, version=c.version, status="retired"),
        ]
    )
    assert [r.outcome for r in results] == ["corrected", "conflict", "corrected"]
    assert results[1].note == newer == memory.get(b.id)
    now = memory.get(a.id)
    assert results[0].note == now
    # What is not given stays.
    assert (now.tags, now.context, now.keywords) == (["mine"], "New.", a.keywords)
    assert (now.revision, memory.get(c.id).status) == (2, "retired")


@pytest.mark.requirement("176-memory-tools", "FR-011", "FR-012", "FR-015")
def test_one_wrong_correction_changes_nothing(memory, root):
    a, b = (written_one(memory, text=text, title=text) for text in "ab")
    before = files(root)
    good = Correction(id=a.id, version=a.version, tags=["x"])

    def change(**values):
        return Correction(**{"id": b.id, "version": b.version, **values})

    with refused("invalid", "(?s)note 2: keywords.*note 2: context"):
        memory.correct_many([good, change(keywords=["a"], context="x\ny")])
    with refused("unknown-note", "closest"):
        memory.correct_many([good, change(id="b")])
    with refused("unknown-note"):
        memory.correct_many([good, change(link=NoteLinks(related=["b"]))])
    with refused("invalid", f"{a.id}.*twice"):
        memory.correct_many([good, good])
    with refused("invalid", "is not linked"):
        memory.correct_many([good, change(unlink=[a.id])])
    for number in (0, 21):
        with refused("invalid", "1 to 20"):
            memory.correct_many([good] * number)
    assert files(root) == before
    [planned] = memory.correct_many([good], dry_run=True)
    assert (planned.outcome, planned.searchable) == ("planned", False)
    assert files(root) == before


@pytest.mark.requirement("176-memory-tools", "FR-013")
def test_one_link_is_added_or_removed_without_the_others(memory):
    a, b, c = (written_one(memory, text=text, title=text) for text in "abc")

    def change(**values):
        now = memory.get(a.id)
        change = Correction(id=a.id, version=now.version, **values)
        return memory.correct_many([change])[0]

    change(link=NoteLinks(related=[b.id]))
    linked = change(link=NoteLinks(related=[c.id], supports=[b.id])).note.links
    assert linked == NoteLinks(related=[b.id, c.id], supports=[b.id])
    assert change(link=NoteLinks(related=[c.id])).outcome == "unchanged"
    # An id leaves every type, and can come back under another one.
    moved = change(unlink=[b.id], link=NoteLinks(refines=[b.id])).note.links
    assert moved == NoteLinks(related=[c.id], refines=[b.id])
    # A link to a note that is lost can be removed.
    path = note_file(memory._pages.parent, b.id)
    sidematter_path(path).unlink()
    path.unlink()
    assert change(unlink=[b.id]).note.links == NoteLinks(related=[c.id])


@pytest.mark.requirement("176-memory-tools", "FR-013")
def test_an_added_link_does_not_replace_again_a_note_that_came_back(memory):
    a = written_one(memory, text="a")
    b = written_one(memory, text="b", links=NoteLinks(supersedes=[a.id]))
    c = written_one(memory, text="c")
    memory.correct(a.id, memory.get(a.id).version, status="active")
    link = NoteLinks(related=[c.id])
    memory.correct_many([Correction(id=b.id, version=b.version, link=link)])
    assert memory.get(a.id).status == "active"


@pytest.mark.requirement("176-memory-tools", "FR-012", "FR-013")
@pytest.mark.parametrize("target_first", [True, False])
def test_a_note_is_corrected_and_superseded_in_one_call(memory, target_first):
    a, b = (written_one(memory, text=text, title=text) for text in "ab")
    changes = [
        Correction(id=a.id, version=a.version, tags=["old"]),
        Correction(id=b.id, version=b.version, link=NoteLinks(supersedes=[a.id])),
    ]
    results = memory.correct_many(changes if target_first else changes[::-1])
    now = memory.get(a.id)
    assert (now.status, now.tags, now.revision) == ("superseded", ["old"], 2)
    assert now in [result.note for result in results]
    assert memory.recent(filter={"memory.id": a.id}, status=None) == [now]


@pytest.mark.requirement("176-memory-tools", "FR-012", "FR-013")
def test_the_corrections_of_one_call_agree(memory, root):
    a, b = (written_one(memory, text=text, title=text) for text in "ab")
    before = files(root)
    replaces_b = Correction(
        id=a.id, version=a.version, link=NoteLinks(supersedes=[b.id])
    )
    replaces_a = Correction(
        id=b.id, version=b.version, link=NoteLinks(supersedes=[a.id])
    )
    with refused("loop"):
        memory.correct_many([replaces_b, replaces_a])
    active = Correction(id=b.id, version=b.version, status="retired")
    with refused("invalid", "superseded in the same call"):
        memory.correct_many([replaces_b, active])
    assert files(root) == before
    # A note put aside can still be superseded, and comes back as it is now.
    old = Correction(id=b.id, version="1-00000000", tags=["x"])
    result = memory.correct_many([replaces_b, old])[1]
    assert (result.outcome, result.note.status) == ("conflict", "superseded")
    assert result.note == memory.get(b.id)


def planted(memory, root) -> None:
    """One problem of each kind, among notes that have none."""
    twins = {"text": "Refunds of Atlas take 30 days", "title": "Refunds"}
    written_one(memory, **twins, tags=["invoices"])
    written_one(memory, **{**twins, "text": twins["text"] + " now"}, tags=["billing"])
    opposite = written_one(
        memory,
        title="Lunch",
        text="Soup is served at noon.",
        keywords=["soup", "noon", "kitchen"],
        context="Habit of a kitchen.",
        tags=["invoice"],
        origin=["file://backup.md"],
    )
    links = NoteLinks(contradicts=[opposite.id])
    other = written_one(
        memory,
        title="Evening",
        text="Dinner begins after sunset.",
        keywords=["dinner", "sunset", "evening"],
        context="Another habit.",
        tags=["life"],
        links=links,
    )
    side = sidematter_path(note_file(root, other.id))
    side.write_text(
        side.read_text().replace("  links:", "  links:\n    related: [lost]")
    )
    (root / "pages" / "backup.md").write_text("# Backups\n\nBackups run at noon.\n")
    (root / "pages" / "memory" / "README.md").write_text("# Memory\n")
    index_folder(memory._store, root / "pages")


@pytest.mark.requirement("176-memory-tools", "FR-016", "FR-017", "FR-018")
def test_the_review_finds_one_problem_of_each_kind(memory, root):
    planted(memory, root)
    before = files(root)
    items = memory.review()
    assert [item.check for item in items] == [
        *("duplicates", "tags", "links", "contradictions", "sources", "files"),
    ]
    assert files(root) == before
    for item in items[:-1]:
        assert item.notes
        assert all(memory.get(n.id).version == n.version for n in item.notes)
    assert [item.check for item in memory.review(["files", "links"])] == [
        "links",
        "files",
    ]


@pytest.mark.requirement("176-memory-tools", "FR-016", "FR-018")
def test_a_clean_memory_has_nothing_to_repair(memory):
    assert memory.review() == []
    subjects = "ab cd ef gh ij kl mn op qr st uv wx yz ba dc fe hg ji lk nm".split()
    for word in subjects:
        written_one(
            memory,
            title=word,
            text=" ".join(f"{word}{n}" for n in range(9)),
            keywords=[f"{word}{letter}" for letter in "xyz"],
            tags=[f"{word}-tag"],
            context=f"{word}ctx",
            origin=["file://policy.md"],
        )
    assert memory.review() == []


@pytest.mark.requirement("176-memory-tools", "FR-016")
def test_a_confirmed_note_leaves_the_review(memory, root):
    note = written_one(memory, origin=["file://policy.md"])
    (root / "pages" / "policy.md").write_text("# Policy\n\nOther.\n")
    [item] = memory.review(["sources"])
    [ref] = item.notes
    assert (ref.id, ref.version, ref.title) == (note.id, note.version, note.title)
    memory.correct_many([Correction(id=ref.id, version=ref.version)])
    assert memory.review() == []


def test_a_memory_folder_with_a_dot_name_takes_notes(root):
    """The rule on dot names spares it, and an ``ignore`` still refuses it (#187)."""
    text = "pages: pages\nembeddings: hashing\nmemory: {folder: .notes, write: true}\n"
    (root / ".duckdb-vectors.yaml").write_text(text)
    memory = opened(root)
    [written] = memory.write([new_note()])
    assert list((root / "pages" / ".notes").rglob("*.md"))
    assert written
    (root / ".duckdb-vectors.yaml").write_text(text + "indexing: {ignore: [.notes]}\n")
    with refused("ignored", "would not be found"):
        opened(root)
