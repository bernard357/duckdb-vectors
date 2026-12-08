"""The annotation matrix: generated scenarios, one campaign per model."""

import json
import shutil
from pathlib import Path

import pytest

from scripts.benchmark_annotations import FIELDS, main, matrix

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
REFERENCE = FIXTURES / "evaluation" / "tagged" / "reference-set.yaml"


@pytest.fixture
def kb(tmp_path):
    pages = tmp_path / "tagged"
    shutil.copytree(FIXTURES / "tagged", pages)
    (pages / ".duckdb-vectors.yaml").write_text(
        "version: 1\nembeddings: local:hashing\n"
    )
    return pages


def test_the_matrix_crosses_method_placement_and_keyword_index():
    scenarios = matrix(list(FIELDS), ["prefix", "suffix"], [True, False])
    assert len(scenarios) == len(FIELDS) * 4
    assert scenarios["notes-suffix-vector"] == {
        "version": 1,
        "suffix": {"fields": ["notes: $.notes"]},
        "bm25": False,
    }


def test_a_dry_run_lists_the_matrix_and_runs_nothing(kb, capsys):
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE), "--dry-run"]
    assert main([*args, "--methods", "context", "--bm25", "on"]) == 0
    out = capsys.readouterr().out
    assert "- local:hashing: context-prefix" in out
    assert "context-suffix" in out and "vector" not in out
    assert not (kb / ".duckdb-vectors").exists()


def test_one_campaign_per_model_and_one_table(kb, tmp_path, capsys):
    results = tmp_path / "results"
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE)]
    args += ["--methods", "breadcrumbs", "--placements", "prefix", "--bm25", "on"]
    args += ["--models", "local:hashing", "--models", "hashing"]
    args += ["--split", "all", "--results", str(results)]
    assert main(args) == 0
    folders = sorted(p.name for p in results.iterdir())
    assert folders == ["annotations-hashing-all", "annotations-local-hashing-all"]
    campaign = json.loads(
        (results / "annotations-hashing-all" / "campaign.json").read_text()
    )
    assert campaign["backend"] == "hashing" and campaign["tests"] == 1
    out = capsys.readouterr().out
    assert "| local:hashing | breadcrumbs-prefix | hybrid |" in out
    assert "| hashing | breadcrumbs-prefix | hybrid |" in out


def test_a_broken_reference_set_stops_it(kb, tmp_path):
    broken = tmp_path / "broken.yaml"
    broken.write_text(REFERENCE.read_text().replace("licence: MIT", "licence: ''"))
    assert main(["--baseline", str(kb), "--reference-set", str(broken)]) == 1
