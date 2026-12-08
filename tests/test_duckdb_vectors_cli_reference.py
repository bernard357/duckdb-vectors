"""import-reference-set and export-reference-set: a portable, checked file."""

import json
import re
import shutil
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.evaluation.reference import load_reference_set

runner = CliRunner()
REFERENCE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "evaluation"
    / "tagged"
    / "reference-set.yaml"
)


@pytest.fixture
def work(tmp_path):
    return tmp_path / "work"


def run(*args):
    return runner.invoke(app, [*args])


def flat(output: str) -> str:
    """The words of an error panel, whatever its width and the length of its paths."""
    return " ".join(re.sub("[\u2500-\u257f]", " ", output).split())


def test_import_then_export_round_trips(work, tmp_path):
    imported = run("import-reference-set", str(REFERENCE), "--work", str(work))
    assert imported.exit_code == 0, imported.output
    validation = json.loads((work / "validation.json").read_text(encoding="utf-8"))
    assert {item["split"] for item in validation["items"]} == {"dev", "test"}
    target = tmp_path / "out.yaml"
    exported = run(
        "export-reference-set", str(target), "--licence", "MIT", "--work", str(work)
    )
    assert exported.exit_code == 0, exported.output
    assert load_reference_set(target).digest() == load_reference_set(REFERENCE).digest()


def test_the_frozen_split_is_kept(work):
    run("import-reference-set", str(REFERENCE), "--work", str(work))
    validation = json.loads((work / "validation.json").read_text(encoding="utf-8"))
    expected = {q.id: q.split for q in load_reference_set(REFERENCE).questions}
    assert {item["id"]: item["split"] for item in validation["items"]} == expected
    assert validation["split"]["digest"]


def test_nothing_is_replaced_without_force(work, tmp_path):
    assert (
        run("import-reference-set", str(REFERENCE), "--work", str(work)).exit_code == 0
    )
    again = run("import-reference-set", str(REFERENCE), "--work", str(work))
    assert again.exit_code == 1 and "--force" in again.output
    forced = run("import-reference-set", str(REFERENCE), "--work", str(work), "--force")
    assert forced.exit_code == 0
    target = tmp_path / "out.yaml"
    target.write_text("keep me", encoding="utf-8")
    refused = run(
        "export-reference-set", str(target), "--licence", "MIT", "--work", str(work)
    )
    assert refused.exit_code == 1 and target.read_text(encoding="utf-8") == "keep me"
    assert (
        run(
            "export-reference-set",
            str(target),
            "--licence",
            "MIT",
            "--work",
            str(work),
            "--force",
        ).exit_code
        == 0
    )


def test_a_malformed_set_is_refused(work, tmp_path):
    data = yaml.safe_load(REFERENCE.read_text(encoding="utf-8"))
    data["questions"][0]["valid"] = None
    broken = tmp_path / "broken.yaml"
    broken.write_text(yaml.safe_dump(data), encoding="utf-8")
    result = run("import-reference-set", str(broken), "--work", str(work))
    assert result.exit_code == 2
    assert "not rated" in flat(result.output)
    assert not (work / "validation.json").exists()


def test_the_template_is_refused_until_it_is_filled(work):
    template = REFERENCE.parent.parent / "reference-set.template.yaml"
    shutil.copy(template, work.parent / "t.yaml")
    result = run(
        "import-reference-set", str(work.parent / "t.yaml"), "--work", str(work)
    )
    assert result.exit_code == 2


# check-questions-and-answers (#117)

TAGGED = Path(__file__).resolve().parent.parent / "fixtures" / "tagged"


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "tagged"
    shutil.copytree(TAGGED, folder)
    (folder / ".duckdb-vectors.yaml").write_text(
        "version: 1\nembeddings: local:hashing\n", encoding="utf-8"
    )
    return folder


def check(pages, *args):
    return run(
        "--manifest",
        str(pages / ".duckdb-vectors.yaml"),
        "check-questions-and-answers",
        *args,
    )


def test_a_fresh_file_passes_the_check(pages):
    result = check(pages)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["stale"] == {}
    assert not (pages / "chunks.duckdb").exists()


def test_an_edited_page_makes_its_questions_stale(pages):
    page = pages / "refund-policy.md"
    page.write_text(
        page.read_text(encoding="utf-8").replace("30 days", "31 days"), encoding="utf-8"
    )
    (pages / "rotate-keys.md").unlink()
    result = check(pages)
    assert result.exit_code == 1
    stale = json.loads(result.stdout)["stale"]
    assert set(stale) == {
        "contextual-39939ca7e4",
        "local-2e8da1e49c",
        "local-c8b4a7c5d1",
    }
    assert "refund window is 30 days" in stale["contextual-39939ca7e4"][0]
    assert "3 stale" in result.stderr


def test_a_file_given_is_checked_against_its_own_folder(pages, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy(pages / ".questions-and-answers.yaml", other)
    result = check(pages, str(other / ".questions-and-answers.yaml"))
    assert result.exit_code == 1
    assert len(json.loads(result.stdout)["stale"]) == 14


def test_a_version_1_file_cannot_be_checked(pages):
    result = check(pages, str(REFERENCE))
    assert result.exit_code == 2
    assert "version 1" in result.output


def test_a_version_2_file_cannot_become_a_work_folder(pages, work):
    result = run(
        "import-reference-set",
        str(pages / ".questions-and-answers.yaml"),
        "--work",
        str(work),
    )
    assert result.exit_code == 2
    assert "version 2" in result.output
