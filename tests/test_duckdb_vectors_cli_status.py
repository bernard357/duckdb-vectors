"""``status`` follows the cycle of managed documentation (issue #190)."""

import json
import os
import shlex
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.cycle import quoted

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "cycle"
runner = CliRunner()


@pytest.fixture
def base(tmp_path):
    """The corpus with known defects, not indexed yet."""
    folder = tmp_path / "kb"
    shutil.copytree(FIXTURE, folder)
    return folder


def run(base, *args):
    result = runner.invoke(app, ["--manifest", str(base), *args])
    assert result.exit_code == 0, result.output
    return result.stdout


def words_of(command):
    """The words of a command, where a path of Windows keeps its backslashes."""
    return shlex.split(command, posix=os.name != "nt")


def status(base, *args):
    return json.loads(run(base, "status", *args))


def states(answer):
    return {item["stage"]: item["state"] for item in answer["stages"]}


def files(folder):
    return {
        path: path.stat().st_mtime_ns for path in folder.rglob("*") if path.is_file()
    }


@pytest.mark.requirement("190-managed-documentation", "FR-001")
@pytest.mark.requirement("190-managed-documentation", "FR-004")
def test_the_suggested_commands_lead_through_one_turn(base):
    (base / "pages" / ".topics.yaml").unlink()
    manifest = base / ".duckdb-vectors.yaml"
    manifest.write_text(manifest.read_text().split("topics:")[0])
    followed = []
    for _ in range(12):
        answer = status(base)
        command = answer["next"]
        if command.endswith("search QUERY"):
            break
        followed.append(command.removeprefix("duckdb-vectors "))
        run(base, *command.split()[1:])
    # The labels are new passages to embed, so the loop is closed by an indexing.
    assert followed[:5] == [
        "index",
        "evaluate-retrieval --split dev",
        "explore",
        "assess-topics",
        "annotate",
    ]
    assert followed[5:7] == ["index", "evaluate-retrieval --split dev"]
    assert set(states(answer).values()) == {"done"}


@pytest.mark.requirement("190-managed-documentation", "FR-002")
def test_every_changed_file_is_named_whatever_its_format(base):
    run(base, "index")
    pages = base / "pages"
    answer = status(base)
    assert states(answer)["index"] == "done"
    assert answer["pages"]["documents"] == 7
    (pages / "leave.md").write_text("# Leave\n\nAnother rule.\n")
    (pages / "engine.md").unlink()
    shutil.copy(FIXTURE.parent / "office" / "sample.xlsx", pages / "sheet.xlsx")
    answer = status(base)
    assert answer["pages"]["modified"] == ["leave.md"]
    assert answer["pages"]["deleted"] == ["engine.md"]
    assert answer["pages"]["not_indexed"] == ["sheet.xlsx"]
    assert states(answer)["index"] == "to do again"
    assert answer["next"] == "duckdb-vectors index"
    assert "late" in answer["ready"]


@pytest.mark.requirement("190-managed-documentation", "FR-003")
def test_labels_written_after_the_indexing_ask_for_another_one(base):
    run(base, "index")
    run(base, "annotate")
    answer = status(base)
    assert "leave.md" in answer["pages"]["relabelled"]
    assert answer["next"] == "duckdb-vectors index"
    assert states(answer)["annotate"] == "done"


@pytest.mark.requirement("190-managed-documentation", "FR-005")
def test_quick_answers_need_nothing_more(base):
    run(base, "index")
    answer = status(base)
    assert answer["ready"].startswith("Search is ready")
    optional = [item["stage"] for item in answer["stages"] if item["optional"]]
    assert optional == ["evaluate", "explore", "structure", "annotate"]


@pytest.mark.requirement("190-managed-documentation", "FR-006")
def test_an_evaluation_is_outdated_by_the_index_and_by_the_questions(base):
    run(base, "index")
    asked = status(base)["questions"]
    assert (asked["questions"], asked["dev"], asked["test"]) == (3, 2, 1)
    run(base, "evaluate-retrieval", "--split", "dev")
    assert states(status(base))["evaluate"] == "done"
    run(base, "index")
    assert states(status(base))["evaluate"] == "done"
    questions = base / "pages" / ".questions-and-answers.yaml"
    before = questions.read_text()
    questions.write_text(before.replace("How long before", "How many weeks before"))
    assert states(status(base))["evaluate"] == "to do again"
    questions.write_text(before)
    assert states(status(base))["evaluate"] == "done"
    (base / "pages" / "travel.md").write_text("# Travel\n\nWalk.\n")
    run(base, "index")
    stage = status(base)["stages"][2]
    assert stage["state"] == "to do again" and "index" in stage["reason"]


def test_questions_that_cannot_be_read_are_said(base):
    questions = base / "pages" / ".questions-and-answers.yaml"
    questions.write_text("version: 1\nqueries: []\n")
    run(base, "index")
    answer = status(base)
    assert states(answer)["evaluate"] == "to do again"
    assert answer["questions"]["error"]


@pytest.mark.requirement("190-managed-documentation", "FR-007")
def test_a_paid_command_is_marked(base):
    manifest = base / ".duckdb-vectors.yaml"
    manifest.write_text(
        manifest.read_text() + "annotation:\n  model: bedrock:eu.anthropic.claude\n"
    )
    (base / "pages" / ".questions-and-answers.yaml").unlink()
    run(base, "index")
    answer = status(base)
    evaluate, annotate = answer["stages"][2], answer["stages"][5]
    assert answer["next"] == evaluate["command"] and not evaluate["paid"]
    assert "calls a paid model" in evaluate["alternative"]
    assert annotate["paid"] and "--no-context" in annotate["alternative"]


@pytest.mark.requirement("190-managed-documentation", "FR-008")
def test_status_writes_nothing(base):
    empty = files(base)
    status(base)
    assert files(base) == empty
    for command in ("index", "explore", "annotate"):
        run(base, command)
    before = files(base)
    status(base)
    assert files(base) == before


def test_a_page_changed_after_its_annotation_is_named(base):
    run(base, "annotate")
    assert states(status(base))["annotate"] == "done"
    page = base / "pages" / "leave.md"
    page.write_text(page.read_text() + "\nOne more rule.\n")
    stage = status(base)["stages"][5]
    assert stage["state"] == "to do again" and "leave.md" in stage["reason"]
    run(base, "annotate")
    topics = base / "pages" / ".topics.yaml"
    topics.write_text(topics.read_text().replace("holiday]", "holiday, vacation]"))
    stage = status(base)["stages"][5]
    assert stage["state"] == "to do again" and "vocabulary" in stage["reason"]


def test_a_folder_without_a_manifest_has_the_same_service(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pages = tmp_path / "my pages"
    pages.mkdir()
    (pages / "a.md").write_text("# A\n\nOne rule.\n")
    given = ["--database", str(tmp_path / "kb.duckdb"), "--embeddings", "hashing"]

    def ask(*args):
        result = runner.invoke(app, [*args, *given])
        assert result.exit_code == 0, result.output
        return json.loads(result.stdout)

    assert ask("status")["next"] == "duckdb-vectors index FOLDER"
    ask("index", str(pages))
    assert "Search is ready" in ask("status")["ready"]
    (pages / "a.md").write_text("# A\n\nAnother rule.\n")
    answer = ask("status")
    assert answer["next"] == f"duckdb-vectors index {quoted(str(pages))}"
    assert "a.md" in answer["stages"][1]["reason"]
    pages.rename(tmp_path / "moved")
    answer = ask("status")
    assert [item["state"] for item in answer["stages"][:2]] == ["not checked"] * 2


def test_an_empty_folder_asks_for_documents(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / ".duckdb-vectors.yaml").write_text(
        "version: 1\npages: pages\nembeddings: hashing\n"
    )
    assert status(tmp_path)["next"].startswith("add documents to ")


def test_an_index_of_an_earlier_release_asks_for_an_indexing(base):
    from duckdb_vectors import Settings, VectorStore
    from duckdb_vectors.freshness import RECORD_KEY

    run(base, "index")
    (path,) = base.glob("*.duckdb")
    with VectorStore(settings=Settings(db_path=str(path), backend="hashing")) as store:
        store.write_state(RECORD_KEY, "")
    answer = status(base)
    assert answer["next"] == "duckdb-vectors index"
    assert "no record" in answer["stages"][1]["reason"]
    assert "no record" in answer["pages"]["not_compared"]


@pytest.mark.requirement("190-managed-documentation", "FR-004", "FR-005")
def test_a_plain_folder_goes_through_one_turn(tmp_path, monkeypatch):
    """From a folder of files, with nothing but the commands that status gives."""
    shutil.copytree(FIXTURE / "pages", tmp_path / "pages")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DUCKDB_VECTORS_EMBEDDINGS", "hashing")
    assert runner.invoke(app, ["index", "pages"]).exit_code == 0
    given = []
    for _ in range(10):
        found = runner.invoke(app, ["status"])
        assert found.exit_code == 0, found.output
        command = json.loads(found.stdout)["next"]
        if command in given or not command.startswith("duckdb-vectors "):
            break
        given.append(command)
        done = runner.invoke(app, words_of(command)[1:])
        assert done.exit_code == 0, f"{command}: {done.output}"
    names = [words_of(command)[1] for command in given]
    # Then the labels are in the index, and status asks for a second evaluation.
    assert names == ["init", "evaluate-retrieval", "explore", "annotate", "index"]
    assert command == given[1]
