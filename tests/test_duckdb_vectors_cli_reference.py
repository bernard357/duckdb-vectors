"""import-reference-set and export-reference-set: a portable, checked file."""

import json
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


def test_import_then_export_round_trips(work, tmp_path):
    imported = run("import-reference-set", str(REFERENCE), "--work", str(work))
    assert imported.exit_code == 0, imported.output
    validation = json.loads((work / "validation.json").read_text())
    assert {item["split"] for item in validation["items"]} == {"dev", "test"}
    target = tmp_path / "out.yaml"
    exported = run(
        "export-reference-set", str(target), "--licence", "MIT", "--work", str(work)
    )
    assert exported.exit_code == 0, exported.output
    assert load_reference_set(target).digest() == load_reference_set(REFERENCE).digest()


def test_the_frozen_split_is_kept(work):
    run("import-reference-set", str(REFERENCE), "--work", str(work))
    validation = json.loads((work / "validation.json").read_text())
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
    target.write_text("keep me")
    refused = run(
        "export-reference-set", str(target), "--licence", "MIT", "--work", str(work)
    )
    assert refused.exit_code == 1 and target.read_text() == "keep me"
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
    data = yaml.safe_load(REFERENCE.read_text())
    data["questions"][0]["valid"] = None
    broken = tmp_path / "broken.yaml"
    broken.write_text(yaml.safe_dump(data))
    result = run("import-reference-set", str(broken), "--work", str(work))
    assert result.exit_code == 2
    assert "not rated" in result.output
    assert not (work / "validation.json").exists()


def test_the_template_is_refused_until_it_is_filled(work):
    template = REFERENCE.parent.parent / "reference-set.template.yaml"
    shutil.copy(template, work.parent / "t.yaml")
    result = run(
        "import-reference-set", str(work.parent / "t.yaml"), "--work", str(work)
    )
    assert result.exit_code == 2
