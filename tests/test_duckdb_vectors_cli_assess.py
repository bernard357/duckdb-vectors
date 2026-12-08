"""assess-skos and assess-topics: write the dot files once, never overwrite."""

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app

runner = CliRunner()
FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "assessment"


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "assessment"
    shutil.copytree(FIXTURE, folder, ignore=shutil.ignore_patterns("expected.*"))
    return folder


def run(*args):
    return runner.invoke(app, [*args])


@pytest.mark.parametrize(
    "command, names, expected",
    [
        ("assess-topics", [".topics.yaml"], "expected.topics.yaml"),
        ("assess-skos", [".skos.ttl", ".skos.yaml"], "expected.skos.ttl"),
    ],
)
def test_assess_writes_the_dot_files_once(pages, command, names, expected):
    first = run(command, str(pages))
    assert first.exit_code == 0, first.output
    for name in names:
        assert (pages / name).is_file()
    assert (pages / names[0]).read_text() == (FIXTURE / expected).read_text()

    (pages / names[0]).write_text((pages / names[0]).read_text() + "# curated\n")
    second = run(command, str(pages))
    assert second.exit_code == 1
    assert "nothing written" in second.output
    assert (pages / names[0]).read_text().endswith("# curated\n")

    forced = run(command, str(pages), "--force")
    assert forced.exit_code == 0, forced.output
    assert not (pages / names[0]).read_text().endswith("# curated\n")


@pytest.mark.parametrize("command", ["assess-topics", "assess-skos"])
def test_dry_run_writes_nothing(pages, command):
    before = sorted(path.name for path in pages.iterdir())
    result = run(command, str(pages), "--dry-run")
    assert result.exit_code == 0, result.output
    assert sorted(path.name for path in pages.iterdir()) == before


def test_check_topics_passes_on_a_clean_file_and_fails_on_a_finding(pages):
    assert run("assess-topics", str(pages), "--check").exit_code == 1
    assert run("assess-topics", str(pages)).exit_code == 0
    assert run("assess-topics", str(pages), "--check").exit_code == 0
    page = pages / "glossary.md"
    page.write_text("---\ntopics: [Unknown]\n---\n" + page.read_text())
    result = run("assess-topics", str(pages), "--check")
    assert result.exit_code == 1 and "Unknown" in result.output


def test_check_skos_passes_on_a_proposal(pages):
    assert run("assess-skos", str(pages)).exit_code == 0
    result = run("assess-skos", str(pages), "--check")
    assert result.exit_code == 0, result.output


def test_the_cap_is_an_option(pages):
    result = run("assess-topics", str(pages), "--max-topics", "2", "--dry-run")
    assert result.exit_code == 0
    assert result.output.count("- id:") == 2


def test_a_manifest_gets_the_scheme_key(pages):
    manifest = pages / ".duckdb-vectors.yaml"
    manifest.write_text("version: 1\nembeddings: local:hashing\n")
    result = run("--manifest", str(manifest), "assess-topics", str(pages))
    assert result.exit_code == 0, result.output
    assert "topics:" in manifest.read_text()
    assert ".topics.yaml" in manifest.read_text()


def test_init_skos_still_works_and_warns(pages):
    result = run("init-skos", str(pages))
    assert result.exit_code == 0, result.output
    assert "deprecated" in result.output
    assert (pages / ".skos.ttl").is_file()
