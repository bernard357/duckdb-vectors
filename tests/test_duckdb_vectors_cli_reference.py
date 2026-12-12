"""lint-questions and hash-questions: the questions file checked in place."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.evaluation.reference import (
    dump_reference_set,
    load_reference_set,
)

runner = CliRunner()
TAGGED = Path(__file__).resolve().parent.parent / "fixtures" / "tagged"
REFERENCE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "evaluation"
    / "tagged"
    / "reference-set.yaml"
)


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "tagged"
    shutil.copytree(TAGGED, folder)
    (folder / ".duckdb-vectors.yaml").write_text(
        "version: 1\nembeddings: local:hashing\n", encoding="utf-8"
    )
    return folder


def run(*args):
    return runner.invoke(app, [*args])


def manifest(pages):
    return ["--manifest", str(pages / ".duckdb-vectors.yaml")]


def lint(pages, *args):
    return run(*manifest(pages), "lint-questions", *args)


def test_a_fresh_file_passes_the_check(pages):
    result = lint(pages)
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["stale"] == {}
    assert report["hashes"] == []
    assert report["problems"] == []
    assert not (pages / "chunks.duckdb").exists()


def test_an_edited_page_makes_its_questions_stale(pages):
    page = pages / "refund-policy.md"
    page.write_text(
        page.read_text(encoding="utf-8").replace("30 days", "31 days"), encoding="utf-8"
    )
    (pages / "rotate-keys.md").unlink()
    result = lint(pages)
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
    result = lint(pages, "--file", str(other / ".questions-and-answers.yaml"))
    assert result.exit_code == 1
    assert len(json.loads(result.stdout)["stale"]) == 14


def test_a_version_1_file_is_refused(pages):
    result = lint(pages, "--file", str(REFERENCE))
    assert result.exit_code == 1
    assert "version 1" in result.output


def test_a_stale_hash_is_reported(pages):
    path = pages / ".questions-and-answers.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "How soon must the on-call engineer acknowledge a page?",
            "How quickly must the on-call engineer acknowledge a page?",
        ),
        encoding="utf-8",
    )
    result = lint(pages)
    assert result.exit_code == 1
    assert json.loads(result.stdout)["hashes"]
    assert "review-questions" in result.output


def test_hash_questions_rewrites_only_the_hash(pages):
    path = pages / ".questions-and-answers.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "How soon must the on-call engineer acknowledge a page?",
            "How quickly must the on-call engineer acknowledge a page?",
        ),
        encoding="utf-8",
    )
    before = load_reference_set(path).questions[0]
    result = run(*manifest(pages), "hash-questions")
    assert result.exit_code == 0, result.output
    after = load_reference_set(path).questions[0]
    assert after.hash != before.hash
    assert after.evidence == before.evidence
    assert lint(pages).exit_code == 0


def test_hash_questions_check_exits_1_without_writing(pages):
    path = pages / ".questions-and-answers.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "How soon must the on-call engineer acknowledge a page?",
            "How quickly must the on-call engineer acknowledge a page?",
        ),
        encoding="utf-8",
    )
    before = path.read_text(encoding="utf-8")
    result = run(*manifest(pages), "hash-questions", "--check")
    assert result.exit_code == 1
    assert path.read_text(encoding="utf-8") == before


def test_review_questions_fills_what_is_missing(pages):
    path = pages / ".questions-and-answers.yaml"
    reference = load_reference_set(path)
    first = reference.questions[0]
    first.id = ""
    first.split = ""
    first.hash = ""
    for evidence in first.evidence:
        evidence.grades.pop("agent", None)
    dump_reference_set(reference, path)
    result = run(*manifest(pages), "review-questions", "--model", "fake")
    assert result.exit_code == 0, result.output
    again = load_reference_set(path).questions[0]
    assert again.id and again.split and again.hash
    assert all("agent" in evidence.grades for evidence in again.evidence)
    before = path.read_text(encoding="utf-8")
    second = run(*manifest(pages), "review-questions", "--model", "fake")
    assert second.exit_code == 0, second.output
    assert path.read_text(encoding="utf-8") == before


def test_review_recreates_evidence_when_the_question_changed(pages):
    from duckdb_vectors.evaluation.reference import content_hash

    path = pages / ".questions-and-answers.yaml"
    reference = load_reference_set(path)
    reference.questions[
        0
    ].question = "How quickly must the on-call engineer acknowledge a page?"
    dump_reference_set(reference, path)
    result = run(*manifest(pages), "review-questions", "--model", "fake")
    assert result.exit_code == 0, result.output
    after = load_reference_set(path).questions[0]
    assert after.evidence
    assert after.hash == content_hash(after.question, after.quotes)


def test_review_refuses_without_a_judge_model(pages):
    path = pages / ".questions-and-answers.yaml"
    reference = load_reference_set(path)
    reference.questions[
        0
    ].question = "How quickly must the on-call engineer acknowledge a page?"
    dump_reference_set(reference, path)
    before = path.read_text(encoding="utf-8")
    result = run(*manifest(pages), "review-questions", "--file", str(path))
    assert result.exit_code == 2
    assert "annotation.model" in result.output or "generation model" in result.output
    assert path.read_text(encoding="utf-8") == before


def test_review_stale_recreates_evidence_that_left_the_pages(pages):
    from duckdb_vectors.evaluation.reference import content_hash

    path = pages / ".questions-and-answers.yaml"
    reference = load_reference_set(path)
    first = reference.questions[0]
    gone = "A sentence that is not in the page."
    first.evidence[0].quote = gone
    first.hash = content_hash(first.question, first.quotes)
    dump_reference_set(reference, path)
    kept = run(*manifest(pages), "review-questions", "--model", "fake")
    assert kept.exit_code == 0, kept.output
    assert gone in [
        evidence.quote for evidence in load_reference_set(path).questions[0].evidence
    ]
    result = run(*manifest(pages), "review-questions", "--stale", "--model", "fake")
    assert result.exit_code == 0, result.output
    after = load_reference_set(path).questions[0]
    assert after.evidence
    assert gone not in [evidence.quote for evidence in after.evidence]
    assert after.hash == content_hash(after.question, after.quotes)
