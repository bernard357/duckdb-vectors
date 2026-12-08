"""evaluate-campaign: one baseline, many scenarios, one correction."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app

runner = CliRunner()
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
REFERENCE = FIXTURES / "evaluation" / "tagged" / "reference-set.yaml"


@pytest.fixture
def kb(tmp_path):
    """A copy of the tagged pages with an offline baseline manifest."""
    pages = tmp_path / "tagged"
    shutil.copytree(FIXTURES / "tagged", pages)
    (pages / ".duckdb-vectors.yaml").write_text(
        "version: 1\nembeddings: local:hashing\n"
    )
    return pages


@pytest.fixture
def scenarios(tmp_path):
    folder = tmp_path / "scenarios"
    folder.mkdir()
    for name in ("title.yaml", "path.yaml", "breadcrumbs.yaml"):
        shutil.copy(FIXTURES / "scenarios" / name, folder / name)
    return folder


def run(kb, *args):
    return runner.invoke(
        app,
        [
            "--manifest",
            str(kb / ".duckdb-vectors.yaml"),
            "evaluate-campaign",
            "--reference-set",
            str(REFERENCE),
            *args,
        ],
    )


def test_a_campaign_scores_every_scenario_once(kb, scenarios, tmp_path):
    results = tmp_path / "results"
    done = run(
        kb,
        "--scenarios",
        str(scenarios),
        "--split",
        "all",
        "--results",
        str(results),
        "--index-dir",
        str(tmp_path / "indexes"),
    )
    assert done.exit_code == 0, done.output
    campaign = json.loads((results / "campaign.json").read_text())
    names = [row["name"] for row in campaign["scenarios"]]
    assert names == ["breadcrumbs", "path", "title"]
    assert campaign["tests"] == 3 and campaign["correction"] == "holm"
    assert campaign["queries"] == 14
    assert len(campaign["reference_set"]["digest"]) == 64
    assert campaign["backend"] == "local:hashing"
    for row in campaign["scenarios"]:
        assert row["p_adjusted"] >= row["p"]
        assert len(row["manifest_digest"]) == 64
        assert {"local", "contextual", "all"} <= set(row["strata"])
        result = json.loads(Path(row["result"]).read_text())
        assert set(result["conditions"]) == {"baseline", "scenario"}
        assert result["reference_digest"] == campaign["reference_set"]["digest"]
    indexes = sorted(path.name for path in (tmp_path / "indexes").iterdir())
    assert sum("baseline" in name for name in indexes) == 1
    assert "path.yaml" not in done.output  # the summary names scenarios, not files
    assert "Holm" in done.output


def test_the_split_selects_the_questions(kb, scenarios, tmp_path):
    done = run(
        kb, "--scenarios", str(scenarios), "--split", "dev", "--results", str(tmp_path)
    )
    assert done.exit_code == 0, done.output
    campaign = json.loads((tmp_path / "campaign.json").read_text())
    assert campaign["queries"] == 5 and campaign["split"] == "dev"


def test_a_divergent_scenario_is_refused_before_anything_runs(kb, scenarios, tmp_path):
    (scenarios / "other.yaml").write_text(
        "version: 1\nembeddings: local:other\nbm25: true\n"
    )
    done = run(kb, "--scenarios", str(scenarios), "--results", str(tmp_path / "r"))
    assert done.exit_code == 2
    assert "embeddings.model" in done.output
    assert "local:other" in done.output and "local:hashing" in done.output
    assert not (tmp_path / "r").exists()


def test_the_time_of_embedding_is_recorded(kb, scenarios, tmp_path):
    for name in ("path.yaml", "breadcrumbs.yaml"):
        (scenarios / name).unlink()
    done = run(
        kb,
        "--scenarios",
        str(scenarios),
        "--split",
        "all",
        "--results",
        str(tmp_path),
        "--time-embedding",
    )
    assert done.exit_code == 0, done.output
    row = json.loads((tmp_path / "campaign.json").read_text())["scenarios"][0]
    assert row["embed_seconds"] > 0 and "embed_growth" in row


def test_the_vocabularies_are_recorded_by_digest(kb, scenarios, tmp_path):
    (kb / ".topics.yaml").write_text(
        "version: 1\ntopics:\n  - id: refunds\n    label: Refund\n"
        "    description: Money back.\n"
    )
    done = run(kb, "--scenarios", str(scenarios), "--results", str(tmp_path / "r"))
    assert done.exit_code == 0, done.output
    vocabularies = json.loads((tmp_path / "r" / "campaign.json").read_text())[
        "vocabularies"
    ]
    assert list(vocabularies) == [".topics.yaml"]
    assert len(vocabularies[".topics.yaml"]) == 64
