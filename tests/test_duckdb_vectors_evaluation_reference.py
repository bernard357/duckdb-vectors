"""ReferenceSet: the portable, manually verified form of a validation set."""

from pathlib import Path

import pytest

from duckdb_vectors.evaluation.reference import (
    Evidence,
    ReferenceError,
    ReferenceQuestion,
    ReferenceSet,
    dump_reference_set,
    from_validation,
    load_reference_set,
    to_validation,
)
from duckdb_vectors.evaluation.validation import Item, ValidationSet


def _question(id_="q1", **changes):
    data = {
        "id": id_,
        "question": "How long do refunds take?",
        "answer": "Thirty days.",
        "stratum": "local",
        "source": "refund-policy.md",
        "evidence": [
            {"chunk": "refund-policy.md:0", "grade": 2},
            {"chunk": "pricing.md:1", "grade": 0},
        ],
        "split": "test",
        "valid": True,
    }
    data.update(changes)
    return data


def _set(*questions, **changes):
    data = {
        "version": 1,
        "corpus": "tagged",
        "licence": "CC-BY-4.0",
        "provenance": {"generated_by": "fake", "verified_by": "a person"},
        "strata": ["local", "contextual"],
        "split": {"dev_share": 0.3, "seed": 0},
        "questions": list(questions) or [_question()],
    }
    data.update(changes)
    return data


def test_a_valid_set_round_trips_through_yaml(tmp_path):
    reference = ReferenceSet.model_validate(_set())
    path = tmp_path / "set.yaml"
    dump_reference_set(reference, path)
    again = load_reference_set(path)
    assert again == reference
    assert again.questions[0].golden == ["refund-policy.md:0"]


def test_the_digest_is_stable_and_ignores_order_and_provenance():
    first = ReferenceSet.model_validate(_set(_question("q1"), _question("q2")))
    second = ReferenceSet.model_validate(
        _set(_question("q2"), _question("q1"), provenance={"other": "x"})
    )
    assert first.digest() == second.digest()
    assert len(first.digest()) == 64


def test_the_digest_changes_with_a_grade():
    first = ReferenceSet.model_validate(_set())
    changed = _question()
    changed["evidence"][1]["grade"] = 1
    assert first.digest() != ReferenceSet.model_validate(_set(changed)).digest()


@pytest.mark.parametrize(
    "questions, message",
    [
        ([_question(valid=None)], "not rated"),
        ([_question(evidence=[{"chunk": "a:0", "grade": 0}])], "golden"),
        ([_question(evidence=[])], "golden"),
        ([_question("q1"), _question("q1")], "duplicate"),
        ([_question(stratum="unknown")], "stratum"),
        ([_question(split="later")], "split"),
    ],
)
def test_a_broken_set_is_rejected(questions, message):
    with pytest.raises(ReferenceError, match=message):
        ReferenceSet.model_validate(_set(*questions)).check()


def test_an_invalid_question_needs_no_evidence():
    reference = ReferenceSet.model_validate(
        _set(_question(), _question("q2", valid=False, evidence=[]))
    )
    reference.check()


def test_a_grade_is_zero_one_or_two():
    with pytest.raises(ValueError):
        Evidence(chunk="a:0", grade=3)


def test_conversion_to_and_from_a_validation_set_keeps_the_split():
    reference = ReferenceSet.model_validate(
        _set(_question("q1"), _question("q2", split="dev", stratum="contextual"))
    )
    validation = to_validation(reference)
    assert [item.split for item in validation.items] == ["test", "dev"]
    assert validation.items[0].golden == ["refund-policy.md:0"]
    assert validation.items[0].grades == {"refund-policy.md:0": 2, "pricing.md:1": 0}
    assert validation.split["digest"]
    back = from_validation(
        validation, licence="CC-BY-4.0", provenance=reference.provenance
    )
    assert back.digest() == reference.digest()


def test_an_unjudged_validation_set_cannot_be_exported():
    validation = ValidationSet(
        corpus="x",
        items=[Item(id="q1", text="Why?", stratum="local", split="test")],
        split={"dev_share": 0.3, "seed": 0},
    )
    with pytest.raises(ReferenceError, match="golden"):
        from_validation(validation, licence="CC0-1.0")


def test_an_unsplit_validation_set_cannot_be_exported():
    validation = ValidationSet(
        corpus="x",
        items=[Item(id="q1", text="Why?", stratum="local", golden=["a:0"])],
    )
    with pytest.raises(ReferenceError, match="split"):
        from_validation(validation, licence="CC0-1.0")


def test_a_question_reads_its_golden_from_its_evidence():
    question = ReferenceQuestion.model_validate(_question())
    assert question.golden == ["refund-policy.md:0"]


# Version 2: quoted evidence (issue #117)

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "evaluation"


def _quoted(id_="q1", **changes):
    data = _question(id_)
    data["evidence"] = [
        {"page": "refund-policy.md", "quote": "Refunds take thirty days.", "grade": 2},
        {"page": "pricing.md", "quote": "Plans are billed monthly.", "grade": 0},
    ]
    data.update(changes)
    return data


def test_a_version_2_set_round_trips_through_yaml(tmp_path):
    reference = ReferenceSet.model_validate(_set(_quoted(), version=2))
    path = tmp_path / ".questions-and-answers.yaml"
    dump_reference_set(reference, path)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Questions and answers of tagged")
    assert "chunk:" not in text
    again = load_reference_set(path)
    assert again == reference
    assert again.questions[0].golden_quotes == [
        Evidence(page="refund-policy.md", quote="Refunds take thirty days.", grade=2)
    ]


@pytest.mark.parametrize(
    "evidence, message",
    [
        ({"page": "a.md", "quote": "  ", "grade": 2}, "quote"),
        ({"chunk": "a.md:0", "page": "a.md", "quote": "Text.", "grade": 2}, "chunk"),
        ({"page": "a.md", "grade": 2}, "quote"),
    ],
)
def test_a_broken_quote_is_refused(evidence, message):
    with pytest.raises((ReferenceError, ValueError), match=message):
        ReferenceSet.model_validate(
            _set(_quoted(evidence=[evidence]), version=2)
        ).check()


@pytest.mark.parametrize("version, maker", [(1, _quoted), (2, _question)])
def test_evidence_must_match_the_version(version, maker):
    with pytest.raises(ReferenceError, match="version"):
        ReferenceSet.model_validate(_set(maker(), version=version)).check()


def test_the_version_1_digest_of_the_fixture_is_unchanged():
    reference = load_reference_set(FIXTURE / "tagged" / "reference-set.yaml")
    header = (FIXTURE / "tagged" / "reference-set.yaml").read_text().splitlines()[0]
    assert reference.digest() in header


def test_the_version_2_digest_ignores_order_case_and_spacing_not_quotes():
    first = ReferenceSet.model_validate(_set(_quoted("q1"), _quoted("q2"), version=2))
    spaced = _quoted("q1")
    spaced["evidence"][0]["quote"] = "refunds  take\nTHIRTY days."
    second = ReferenceSet.model_validate(
        _set(_quoted("q2"), spaced, version=2, provenance={"other": "x"})
    )
    assert first.digest() == second.digest()
    for key, value in (("quote", "Refunds take ten days."), ("page", "b.md")):
        changed = _quoted("q1")
        changed["evidence"][0][key] = value
        other = ReferenceSet.model_validate(_set(changed, _quoted("q2"), version=2))
        assert other.digest() != first.digest()


def test_a_version_2_set_cannot_become_a_work_folder():
    reference = ReferenceSet.model_validate(_set(_quoted(), version=2))
    with pytest.raises(ReferenceError, match="version 2"):
        to_validation(reference)
