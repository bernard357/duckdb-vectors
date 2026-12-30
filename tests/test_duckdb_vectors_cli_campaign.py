"""evaluate-campaign: one baseline, many scenarios, one correction."""

import json
import re
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.store import VectorStore

runner = CliRunner()
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
REFERENCE = FIXTURES / "tagged" / ".questions-and-answers.yaml"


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
        assert {"skos", "all"} <= set(row["strata"])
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


def test_without_a_results_folder_the_campaign_goes_to_the_work_folder(
    kb, scenarios, tmp_path
):
    for name in ("path.yaml", "breadcrumbs.yaml"):
        (scenarios / name).unlink()
    done = run(kb, "--scenarios", str(scenarios), "--split", "all")
    assert done.exit_code == 0, done.output
    (written,) = tmp_path.rglob("campaign.json")
    assert written.parent.parent.name == "results"
    assert re.fullmatch(r"campaign-\w+-[0-9a-f]{8}-all", written.parent.name)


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
    assert sorted(vocabularies) == [".skos.ttl", ".skos.yaml", ".topics.yaml"]
    assert all(len(digest) == 64 for digest in vocabularies.values())


def test_without_a_reference_set_the_file_of_the_pages_is_used(kb, scenarios, tmp_path):
    result = runner.invoke(
        app,
        [
            "--manifest",
            str(kb / ".duckdb-vectors.yaml"),
            "evaluate-campaign",
            "--scenarios",
            str(scenarios),
            "--split",
            "all",
            "--results",
            str(tmp_path / "out"),
        ],
    )
    assert result.exit_code == 0, result.output
    campaign = json.loads((tmp_path / "out" / "campaign.json").read_text())
    assert campaign["questions_from"]["grades"] == "effective"
    assert campaign["questions_from"]["path"].endswith(".questions-and-answers.yaml")
    assert campaign["excluded"] == {"stale": [], "unreachable": []}


def test_a_given_reference_set_wins_in_a_campaign(kb, scenarios, tmp_path):
    other = tmp_path / "other.yaml"
    other.write_text(REFERENCE.read_text(encoding="utf-8"), encoding="utf-8")
    result = runner.invoke(
        app,
        [
            "--manifest",
            str(kb / ".duckdb-vectors.yaml"),
            "evaluate-campaign",
            "--reference-set",
            str(other),
            "--scenarios",
            str(scenarios),
            "--split",
            "all",
            "--results",
            str(tmp_path / "out"),
        ],
    )
    assert result.exit_code == 0, result.output
    campaign = json.loads((tmp_path / "out" / "campaign.json").read_text())
    assert campaign["questions_from"]["path"] == str(other)


def test_a_campaign_without_questions_is_a_usage_error(kb, scenarios):
    (kb / ".questions-and-answers.yaml").unlink()
    result = runner.invoke(
        app,
        [
            "--manifest",
            str(kb / ".duckdb-vectors.yaml"),
            "evaluate-campaign",
            "--scenarios",
            str(scenarios),
        ],
    )
    assert result.exit_code == 2
    assert "no questions" in result.output


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
def test_a_campaign_leaves_out_an_ignored_page(kb, scenarios, tmp_path):
    (kb / "archive").mkdir()
    shutil.copy(kb / "refund-policy.md", kb / "archive" / "old.md")
    manifest = kb / ".duckdb-vectors.yaml"
    manifest.write_text(
        manifest.read_text() + "indexing: {ignore: [archive/]}\nwork: out\n"
    )
    (kb / "out").mkdir()
    (kb / "out" / "notes.md").write_text("# Notes\n\nA page of the work folder.\n")
    index = tmp_path / "indexes"
    args = ("--split", "all", "--results", str(tmp_path / "r"))
    done = run(kb, "--scenarios", str(scenarios), *args, "--index-dir", str(index))
    assert done.exit_code == 0, done.output
    for path in index.glob("*.duckdb"):
        with VectorStore(db_path=str(path), backend="hashing") as store:
            rows = store._con.execute("SELECT DISTINCT locator FROM chunks")
            found = {row[0] for row in rows.fetchall()}
        assert "file://refund-policy.md" in found
        assert not found & {"file://archive/old.md", "file://out/notes.md"}


@pytest.mark.parametrize(
    "key, text",
    [
        ("indexing.ignore", "indexing: {ignore: [a/]}"),
        ("recursive", "recursive: false"),
    ],
)
def test_a_scenario_shares_the_file_rules_of_the_baseline(kb, scenarios, key, text):
    (scenarios / "other.yaml").write_text(f"bm25: true\n{text}\n")
    done = run(kb, "--scenarios", str(scenarios))
    assert done.exit_code == 2
    assert key in done.output
