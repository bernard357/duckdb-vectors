"""The gaps of a knowledge base, on the corpus with known defects (issue #190)."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "cycle"
runner = CliRunner()


def run(base, *args):
    result = runner.invoke(app, ["--manifest", str(base), *args])
    assert result.exit_code == 0, result.output
    return result.stdout


def gaps(base):
    return json.loads(run(base, "gaps", "--output", "json"))


def subjects(answer):
    found = {}
    for gap in answer["gaps"]:
        found.setdefault(gap["kind"], []).append(gap["subject"])
    return found


def skipped(answer):
    return {item["kind"]: item["command"] for item in answer["not_checked"]}


@pytest.fixture(scope="module")
def turned(tmp_path_factory):
    """The corpus after one turn of the loop."""
    base = tmp_path_factory.mktemp("gaps") / "kb"
    shutil.copytree(FIXTURE, base)
    run(base, "annotate")
    run(base, "index")
    run(base, "evaluate-retrieval", "--split", "all")
    run(base, "explore")
    return base


@pytest.fixture
def base(turned, tmp_path):
    folder = tmp_path / "kb"
    shutil.copytree(turned, folder)
    return folder


@pytest.mark.requirement("190-managed-documentation", "FR-012")
@pytest.mark.requirement("190-managed-documentation", "FR-013")
def test_every_known_defect_is_listed_once_and_nothing_else(turned):
    answer = gaps(turned)
    found = subjects(answer)
    clusters = found.pop("cluster without label")
    assert found == {
        "question without answer": ["canteen-hours"],
        "unused label": ["Visitors"],
        "page without label": [
            "engine.md",
            "no-heading.md",
            "rooms.md",
            "travel.docx",
            "travel.md",
        ],
    }
    assert "corpus/1" in clusters and "corpus/2" not in clusters
    assert answer["not_checked"] == []
    assert all(gap["evidence"] and gap["stages"] for gap in answer["gaps"])
    assert gaps(turned) == answer


@pytest.mark.requirement("190-managed-documentation", "FR-013")
def test_changed_and_unreadable_pages_are_gaps(base):
    pages = base / "pages"
    (pages / "broken.pdf").write_bytes(b"not a pdf")
    run(base, "index")
    (pages / "new.md").write_text("# New\n\nA new page.\n")
    (pages / "leave.md").write_text("# Leave\n\nOther text.\n")
    answer = gaps(base)
    found = {
        gap["subject"]: gap["stages"]
        for gap in answer["gaps"]
        if gap["kind"] == "page not indexed"
    }
    assert found == {"broken.pdf": ["file"], "new.md": ["index"], "leave.md": ["index"]}
    late = subjects(answer)["stale annotation"]
    assert {"leave.md", "new.md"} <= set(late)
    # The labels of the index are not those of the files any more.
    assert skipped(answer)["page without label"] == "duckdb-vectors index"
    assert "page without label" not in subjects(answer)


@pytest.mark.requirement("190-managed-documentation", "FR-014")
def test_a_test_question_is_counted_and_never_shown(base):
    questions = base / "pages" / ".questions-and-answers.yaml"
    text = questions.read_text()
    questions.write_text(text.replace("split: dev", "split: test"))
    run(base, "evaluate-retrieval", "--split", "test")
    for output in ("json", "text"):
        shown = run(base, "gaps", "--output", output)
        for secret in ("canteen-hours", "lunch", "cafeteria", "secret-test"):
            assert secret not in shown
    answer = gaps(base)
    assert answer["test_questions"] == {"evaluated": 3, "without_answer": 1}
    assert skipped(answer)["question without answer"].endswith("--split dev")


@pytest.mark.requirement("190-managed-documentation", "FR-015")
def test_what_is_missing_is_named_with_its_command(tmp_path):
    (tmp_path / "a.md").write_text("# A\n\nOne rule.\n")
    (tmp_path / ".duckdb-vectors.yaml").write_text("embeddings: hashing\n")
    assert set(skipped(gaps(tmp_path)).values()) == {
        "duckdb-vectors import-questions FILE",
        "duckdb-vectors index",
        "duckdb-vectors annotate",
    }
    run(tmp_path, "index")
    answer = gaps(tmp_path)
    assert answer["gaps"] == []
    assert skipped(answer) == {
        "question without answer": "duckdb-vectors import-questions FILE",
        "cluster without label": "duckdb-vectors assess-topics",
        "unused label": "duckdb-vectors assess-topics",
        "page without label": "duckdb-vectors assess-topics",
        "stale annotation": "duckdb-vectors annotate",
    }


@pytest.mark.requirement("190-managed-documentation", "FR-015")
def test_an_outdated_evaluation_gives_no_gap(base):
    (base / "pages" / "travel.md").write_text("# Travel\n\nWalk.\n")
    run(base, "index")
    answer = gaps(base)
    assert "question without answer" not in subjects(answer)
    assert "question without answer" in skipped(answer)
    assert skipped(answer)["cluster without label"] == "duckdb-vectors explore"


@pytest.mark.requirement("190-managed-documentation", "FR-013")
def test_a_broader_concept_is_used_through_a_narrower_one(tmp_path):
    (tmp_path / "a.md").write_text("# A\n\nA steam turbine.\n")
    (tmp_path / ".duckdb-vectors.yaml").write_text("embeddings: hashing\n")
    (tmp_path / ".skos.ttl").write_text(
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n"
        "@prefix ex: <https://example.org/kb#> .\n"
        "ex:s a skos:ConceptScheme .\n"
        'ex:machine a skos:Concept ; skos:prefLabel "Machine"@en ; '
        "skos:inScheme ex:s .\n"
        'ex:turbine a skos:Concept ; skos:prefLabel "Turbine"@en ; '
        "skos:broader ex:machine ; skos:inScheme ex:s .\n"
        'ex:boat a skos:Concept ; skos:prefLabel "Boat"@en ; skos:inScheme ex:s .\n'
    )
    run(tmp_path, "annotate")
    run(tmp_path, "index")
    assert subjects(gaps(tmp_path)) == {"unused label": ["ex:boat"]}


def test_the_text_says_what_repairs_each_kind(turned):
    text = run(turned, "gaps")
    assert "unused label (1), repaired in: structure, annotate" in text
    assert "Test questions without answer: 0 of 1" in text
