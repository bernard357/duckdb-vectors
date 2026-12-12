"""The one-off migration of a single-document questions file."""

import pytest
import yaml

from duckdb_vectors.evaluation.reference import load_reference_set
from scripts import migrate_questions_and_answers as migration

LEGACY = {
    "version": 2,
    "corpus": "tagged",
    "licence": "MIT",
    "provenance": {"steps": ["judge"]},
    "strata": ["local"],
    "split": {"dev_share": 0.3, "seed": 0},
    "questions": [
        {
            "id": "local-1",
            "question": "How long do refunds take?",
            "answer": "Thirty days.",
            "stratum": "local",
            "source": "refund-policy.md",
            "split": "dev",
            "valid": True,
            "evidence": [
                {
                    "page": "refund-policy.md",
                    "quote": "Refunds take thirty days.",
                    "grade": 2,
                },
                {"page": "pricing.md", "quote": "Plans renew yearly.", "grade": 0},
            ],
        },
        {
            "id": "local-2",
            "question": "A parked question?",
            "stratum": "local",
            "split": "test",
            "valid": False,
            "evidence": [],
        },
    ],
}


@pytest.fixture
def legacy(tmp_path):
    path = tmp_path / ".questions-and-answers.yaml"
    path.write_text(yaml.safe_dump(LEGACY, sort_keys=False), encoding="utf-8")
    return path


def test_a_legacy_file_becomes_one_document_per_question(legacy):
    assert migration.main(["--file", str(legacy)]) == 0
    reference = load_reference_set(legacy)
    assert [question.id for question in reference.questions] == ["local-1"]
    text = legacy.read_text(encoding="utf-8")
    assert "version:" not in text and "licence:" not in text
    assert "# id: local-2" in text  # the invalid one stays set aside
    assert reference.questions[0].hash


def test_the_grade_goes_to_the_chosen_channel(legacy):
    assert migration.main(["--file", str(legacy), "--channel", "human"]) == 0
    evidence = load_reference_set(legacy).questions[0].evidence
    assert [item.grades for item in evidence] == [{"human": 2}, {"human": 0}]


def test_the_default_channel_is_agent(legacy):
    assert migration.main(["--file", str(legacy)]) == 0
    evidence = load_reference_set(legacy).questions[0].evidence
    assert [item.grades for item in evidence] == [{"agent": 2}, {"agent": 0}]


def test_ids_splits_pages_and_quotes_are_kept(legacy):
    assert migration.main(["--file", str(legacy)]) == 0
    question = load_reference_set(legacy).questions[0]
    assert question.id == "local-1"
    assert question.split == "dev"
    assert question.answer == "Thirty days."
    assert [(item.page, item.quote) for item in question.evidence] == [
        ("refund-policy.md", "Refunds take thirty days."),
        ("pricing.md", "Plans renew yearly."),
    ]


def test_a_second_run_writes_nothing(legacy, capsys):
    assert migration.main(["--file", str(legacy)]) == 0
    before = legacy.read_text(encoding="utf-8")
    assert migration.main(["--file", str(legacy)]) == 1
    assert legacy.read_text(encoding="utf-8") == before
    assert "already multi-document" in capsys.readouterr().err


def test_a_dry_run_writes_nothing(legacy, capsys):
    before = legacy.read_text(encoding="utf-8")
    assert migration.main(["--file", str(legacy), "--dry-run"]) == 0
    assert legacy.read_text(encoding="utf-8") == before
    assert '"dry_run": true' in capsys.readouterr().out


def test_a_version_1_file_is_refused(tmp_path):
    legacy = LEGACY | {
        "version": 1,
        "questions": [
            {
                "id": "q1",
                "question": "Why?",
                "stratum": "local",
                "split": "test",
                "valid": True,
                "evidence": [{"chunk": "a.md:0", "grade": 2}],
            }
        ],
    }
    path = tmp_path / "v1.yaml"
    path.write_text(yaml.safe_dump(legacy), encoding="utf-8")
    assert migration.main(["--file", str(path)]) == 2
