"""The scripts of the annotate and evaluate skills, run as an agent runs them."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.evaluation.reference import load_reference_set

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
ANNOTATE = ROOT / "skills" / "annotate-duckdb-vectors" / "scripts"
EVALUATE = ROOT / "skills" / "evaluate-duckdb-vectors" / "scripts"
REFERENCE = FIXTURES / "tagged" / ".questions-and-answers.yaml"


def script(path: Path, *args, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(path), *map(str, args)],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )


@pytest.fixture
def topics(tmp_path):
    """The topics fixture, annotated offline."""
    folder = tmp_path / "topics"
    shutil.copytree(FIXTURES / "topics", folder)
    done = CliRunner().invoke(
        app,
        ["--manifest", str(folder / ".duckdb-vectors.yaml"), "annotate"],
    )
    assert done.exit_code == 0, done.output
    return folder


@pytest.fixture
def tagged(tmp_path):
    folder = tmp_path / "tagged"
    shutil.copytree(FIXTURES / "tagged", folder)
    (folder / ".duckdb-vectors.yaml").write_text(
        "version: 1\nembeddings: local:hashing\n", encoding="utf-8"
    )
    return folder


def test_assess_collection_writes_proposals_and_never_a_curated_file(tmp_path):
    out = tmp_path / "proposals"
    done = script(
        ANNOTATE / "assess_collection.py", FIXTURES / "assessment", "--out", out
    )
    assert done.returncode == 0, done.stderr
    expected = (FIXTURES / "assessment" / "expected.topics.yaml").read_text(
        encoding="utf-8"
    )
    assert (out / ".topics.yaml").read_text(encoding="utf-8") == expected
    assert (out / ".skos.ttl").is_file()
    assert "Pages that match no candidate" in (out / "coverage.md").read_text(
        encoding="utf-8"
    )
    pages = tmp_path / "pages"
    shutil.copytree(FIXTURES / "topics" / "pages", pages)
    before = (pages / ".topics.yaml").read_text(encoding="utf-8")
    done = script(ANNOTATE / "assess_collection.py", pages, "--topics", "--out", pages)
    assert done.returncode == 1 and "refused" in done.stdout
    assert (pages / ".topics.yaml").read_text(encoding="utf-8") == before


def test_inspect_annotations_passes_then_finds_a_stale_page(topics):
    done = script(ANNOTATE / "inspect_annotations.py", topics)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "| topics | 4 | 100% |" in done.stdout
    page = topics / "pages" / "shipping.md"
    page.write_text(
        page.read_text(encoding="utf-8") + "\n## Insure a parcel\n\nAsk the carrier.\n",
        encoding="utf-8",
    )
    done = script(ANNOTATE / "inspect_annotations.py", topics)
    assert done.returncode == 1
    assert "shipping.md: stale" in done.stdout


def test_write_scenarios_writes_valid_manifests_once(tmp_path):
    out = tmp_path / "scenarios"
    args = ("--method", "context", "--method", "topics", "--out", out)
    done = script(ANNOTATE / "write_scenarios.py", *args)
    assert done.returncode == 0, done.stdout + done.stderr
    assert sorted(p.name for p in out.iterdir()) == ["context.yaml", "topics.yaml"]
    assert "topics: $.topics[*]" in (out / "topics.yaml").read_text(encoding="utf-8")
    assert "evaluate-campaign" in done.stdout
    assert script(ANNOTATE / "write_scenarios.py", *args).returncode == 1


def test_validate_reference_set_accepts_the_fixture_and_rejects_a_broken_set(
    tmp_path,
):
    done = script(EVALUATE / "validate_reference_set.py", REFERENCE)
    assert done.returncode == 0, done.stdout
    assert f"digest: {load_reference_set(REFERENCE).digest()[:8]}" in done.stdout
    broken = tmp_path / "broken.yaml"
    broken.write_text(
        REFERENCE.read_text(encoding="utf-8") + "---\n- not a mapping\n",
        encoding="utf-8",
    )
    done = script(EVALUATE / "validate_reference_set.py", broken)
    assert done.returncode == 1 and "not a mapping" in done.stdout
    done = script(
        EVALUATE / "validate_reference_set.py", REFERENCE, "--pages", tmp_path
    )
    assert done.returncode == 1 and "not in" in done.stdout


def test_run_campaign_checks_then_runs_and_summarize_prints_every_row(tagged, tmp_path):
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    for name in ("title.yaml", "breadcrumbs.yaml"):
        shutil.copy(FIXTURES / "scenarios" / name, scenarios / name)
    common = ("--reference-set", REFERENCE, "--scenarios", scenarios)
    common += ("--baseline", tagged, "--split", "all")
    done = script(EVALUATE / "run_campaign.py", *common, "--check-only")
    assert done.returncode == 0, done.stdout + done.stderr
    results = tmp_path / "results"
    done = script(EVALUATE / "run_campaign.py", *common, "--results", results)
    assert done.returncode == 0, done.stdout + done.stderr
    done = script(EVALUATE / "summarize_campaign.py", results)
    assert done.returncode == 0, done.stderr
    assert "| breadcrumbs | hybrid |" in done.stdout
    assert "| title | hybrid |" in done.stdout
    assert "## Provenance" in done.stdout
    assert load_reference_set(REFERENCE).digest()[:8] in done.stdout
    (scenarios / "other.yaml").write_text(
        "version: 1\nembeddings: local:other\nbm25: true\n", encoding="utf-8"
    )
    done = script(EVALUATE / "run_campaign.py", *common, "--check-only")
    assert done.returncode == 1 and "embeddings" in done.stdout


def test_summarize_campaign_needs_a_campaign(tmp_path):
    assert script(EVALUATE / "summarize_campaign.py", tmp_path).returncode == 1


SCRIPTS = sorted([*ANNOTATE.glob("*.py"), *EVALUATE.glob("*.py")])
SECRET = re.compile(r"AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9-]{20,}|aws_secret_access_key")


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda path: path.name)
def test_every_script_answers_help(path):
    done = script(path, "--help")
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("usage:")


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda path: path.name)
def test_no_script_holds_a_credential(path):
    """Provider keys come from the environment, never from the script."""
    assert not SECRET.search(path.read_text(encoding="utf-8"))


@pytest.mark.requirement("170-knowledge-loop", "FR-030")
@pytest.mark.requirement("190-managed-documentation", "FR-022", "FR-023", "FR-025")
def test_the_skill_of_the_documents_follows_the_loop_of_the_server():
    """The skill and the prompt of the MCP server ask for approval, then write."""
    path = ROOT / "skills" / "duckdb-vectors" / "SKILL.md"
    skill = path.read_text(encoding="utf-8")
    loop = skill.split("## Improve a knowledge base")[1].split("\n## ")[0]
    assert "`organise_knowledge_base`" in loop
    assert "`mcp.write: true`" in loop
    steps = ["__Evaluate__", "__Explore__", "__Structure__", "approval"]
    steps += ["`update_vocabulary`", "`assign_labels`", "with `index`"]
    places = [loop.index(step) for step in steps]
    assert places == sorted(places)
    assert "Write with the arguments of the preview" in loop
    assert "When the request delegates the decision" in loop


def test_the_two_skills_have_six_scripts():
    assert [path.name for path in SCRIPTS] == [
        "assess_collection.py",
        "inspect_annotations.py",
        "write_scenarios.py",
        "run_campaign.py",
        "summarize_campaign.py",
        "validate_reference_set.py",
    ]


def test_inspect_annotations_writes_utf_8_to_a_pipe_of_another_code_page(topics):
    """A pipe on Windows takes the code page of the system, cp1252 for one (#111)."""
    done = subprocess.run(
        [sys.executable, str(ANNOTATE / "inspect_annotations.py"), str(topics)],
        capture_output=True,
        check=False,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert "Longest text \u2248" in done.stdout.decode("utf-8")
