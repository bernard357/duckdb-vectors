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


PROMPTS = FIXTURES / "prompts"
CONTEXT = ["--methods", "context", "--placements", "prefix", "--bm25", "on"]


def test_a_dry_run_lists_the_prompt_copies_and_annotates_nothing(kb, tmp_path, capsys):
    results = tmp_path / "results"
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE), *CONTEXT]
    args += ["--prompt", "default", "--prompt", str(PROMPTS / "short.md")]
    assert main([*args, "--results", str(results), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "- prompt default: contextual-header.v1" in out
    assert "- prompt short: generate-section-context@" in out
    assert not results.exists()


def test_one_annotated_copy_and_one_campaign_per_prompt(kb, tmp_path, capsys):
    results = tmp_path / "results"
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE), *CONTEXT]
    args += ["--prompt", "default", "--prompt", str(PROMPTS / "short.md")]
    args += ["--generation-model", "fake", "--models", "hashing"]
    args += ["--split", "all", "--results", str(results)]
    assert main(args) == 0
    for name, label in [("default", "contextual-header.v1"), ("short", "@")]:
        copy = results / "prompts" / name
        assert any(copy.joinpath("pages").glob("*.sidematter.yaml"))
        report = json.loads((copy / "work" / "context-report.json").read_text())
        assert label in report["prompt"] and report["model"] == "fake"
        assert (results / f"annotations-{name}-hashing-all" / "campaign.json").exists()
    assert not any(kb.glob("*.sidematter.yaml"))
    out = capsys.readouterr().out
    assert "| default | hashing | context-prefix | hybrid |" in out
    assert "| short | hashing | context-prefix | hybrid |" in out
    assert "| Prompt | Label | Median words | Output tokens |" in out


def test_the_seeded_cache_answers_without_the_model(kb, tmp_path):
    results = tmp_path / "results"
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE), *CONTEXT]
    args += ["--prompt", "default", "--generation-model", "fake"]
    args += ["--models", "hashing", "--split", "all"]
    assert main([*args, "--results", str(results)]) == 0
    seed = results / "prompts" / "default" / "work" / "cache" / "context"
    again = tmp_path / "again"
    assert main([*args, "--results", str(again), "--seed-cache", str(seed)]) == 0
    report = json.loads(
        (again / "prompts" / "default" / "work" / "context-report.json").read_text()
    )
    assert report["usage"]["calls"] == 0 and report["usage"]["cached_answers"] > 0


def test_a_missing_prompt_file_stops_it(kb, tmp_path, capsys):
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE), *CONTEXT]
    args += ["--prompt", str(tmp_path / "missing.md"), "--dry-run"]
    assert main(args) == 1
    assert "missing.md" in capsys.readouterr().err


def test_prompts_need_a_scenario_that_projects_the_context(kb, tmp_path, capsys):
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    (scenarios / "legacy.yaml").write_text(
        "version: 1\nprefix:\n  fields:\n    - 'context: $.retrieval.context'\n"
    )
    args = ["--baseline", str(kb), "--reference-set", str(REFERENCE)]
    args += ["--scenarios", str(scenarios), "--prompt", "default", "--dry-run"]
    assert main(args) == 1
    assert "$.context" in capsys.readouterr().err
