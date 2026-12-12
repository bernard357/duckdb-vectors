"""ReferenceSet: the questions file, multi-document and envelope-free."""

import pytest
import yaml

from duckdb_vectors.evaluation.reference import (
    Evidence,
    ReferenceError,
    ReferenceQuestion,
    ReferenceSet,
    content_hash,
    dump_reference_set,
    load_reference_set,
    rehash_questions,
)


def _question(id_="q-1", **changes):
    data = {
        "id": id_,
        "question": "How long do refunds take?",
        "split": "test",
        "evidence": [
            {
                "page": "refund-policy.md",
                "quote": "Refunds take thirty days.",
                "grades": {"agent": 2},
            }
        ],
    }
    data.update(changes)
    return data


def _write(tmp_path, *documents, text=None):
    path = tmp_path / ".questions-and-answers.yaml"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    else:
        path.write_text(
            yaml.safe_dump_all(list(documents), sort_keys=False), encoding="utf-8"
        )
    return path


def test_a_multi_document_file_loads_every_question_in_order(tmp_path):
    path = _write(tmp_path, _question("q-1"), _question("q-2"))
    reference = load_reference_set(path)
    assert [question.id for question in reference.questions] == ["q-1", "q-2"]


def test_empty_documents_are_skipped(tmp_path):
    text = "---\n" + yaml.safe_dump(_question()) + "---\n"
    reference = load_reference_set(_write(tmp_path, text=text))
    assert len(reference.questions) == 1


def test_a_non_mapping_document_names_its_index(tmp_path):
    text = yaml.safe_dump(_question()) + "---\n- just a list\n"
    with pytest.raises(ReferenceError, match="document 2"):
        load_reference_set(_write(tmp_path, text=text))


def test_a_duplicate_id_is_refused(tmp_path):
    path = _write(tmp_path, _question("q-1"), _question("q-1"))
    with pytest.raises(ReferenceError, match="duplicate question id: q-1"):
        load_reference_set(path)


def test_an_empty_file_is_refused(tmp_path):
    with pytest.raises(ReferenceError, match="holds no question"):
        load_reference_set(_write(tmp_path, text="# nothing here\n"))


def test_a_legacy_single_document_file_points_to_the_migration(tmp_path):
    legacy = {"version": 2, "corpus": "x", "licence": "MIT", "questions": []}
    with pytest.raises(ReferenceError, match="migrate_questions_and_answers"):
        load_reference_set(_write(tmp_path, text=yaml.safe_dump(legacy)))


def test_a_version_1_file_is_refused(tmp_path):
    legacy = {
        "version": 1,
        "corpus": "x",
        "licence": "MIT",
        "questions": [
            {
                "id": "q-1",
                "question": "Why?",
                "stratum": "local",
                "split": "test",
                "valid": True,
                "evidence": [{"chunk": "a.md:0", "grade": 2}],
            }
        ],
    }
    with pytest.raises(ReferenceError, match="version 1"):
        load_reference_set(_write(tmp_path, text=yaml.safe_dump(legacy)))


def test_comments_and_set_aside_documents_survive_a_write(tmp_path):
    text = (
        "# header\n"
        + yaml.safe_dump(_question("q-1"), sort_keys=False)
        + "# set aside\n# id: q-2\n# question: parked\n"
        + "---\n"
        + "# a comment-only document\n"
        + "---\n"
        + yaml.safe_dump(_question("q-3"), sort_keys=False)
    )
    path = _write(tmp_path, text=text)
    reference = load_reference_set(path)
    assert [question.id for question in reference.questions] == ["q-1", "q-3"]
    reference.questions[0].answer = "Thirty days."
    dump_reference_set(reference, path)
    written = path.read_text(encoding="utf-8")
    assert "# set aside" in written
    assert "# id: q-2" in written
    assert "# a comment-only document" in written
    assert load_reference_set(path).questions[0].answer == "Thirty days."


def test_the_hash_ignores_case_and_spacing_but_not_quotes():
    assert content_hash("How  long?", ["A  refund"]) == content_hash(
        "how LONG?", ["a refund"]
    )
    assert content_hash("How long?", ["A refund"]) != content_hash(
        "How long?", ["A refund today"]
    )
    assert content_hash("How long?", ["A refund", "Another"]) == content_hash(
        "How long?", ["Another", "A refund"]
    )


def test_the_digest_ignores_order_hash_and_channel():
    first = ReferenceSet(
        questions=[
            ReferenceQuestion.model_validate(
                _question(
                    "q-1",
                    hash="a" * 12,
                    evidence=[
                        {"page": "a.md", "quote": "One.", "grades": {"agent": 2}}
                    ],
                )
            ),
            ReferenceQuestion.model_validate(_question("q-2")),
        ]
    )
    second = ReferenceSet(
        questions=[
            ReferenceQuestion.model_validate(_question("q-2")),
            ReferenceQuestion.model_validate(
                _question(
                    "q-1",
                    hash="b" * 12,
                    evidence=[
                        {
                            "page": "a.md",
                            "quote": "One.",
                            "grades": {"agent": 2, "human": 2},
                        }
                    ],
                )
            ),
        ]
    )
    assert first.digest() == second.digest()
    assert len(first.digest()) == 64


def test_the_digest_changes_with_a_quote_or_grade():
    base = ReferenceSet(questions=[ReferenceQuestion.model_validate(_question())])
    quoted = _question()
    quoted["evidence"][0]["quote"] = "Refunds take sixty days."
    graded = _question()
    graded["evidence"][0]["grades"] = {"agent": 1}
    assert (
        ReferenceSet(questions=[ReferenceQuestion.model_validate(quoted)]).digest()
        != base.digest()
    )
    assert (
        ReferenceSet(questions=[ReferenceQuestion.model_validate(graded)]).digest()
        != base.digest()
    )


@pytest.mark.parametrize(
    "evidence, message",
    [
        ({"page": "a.md", "quote": "  ", "grades": {"agent": 2}}, "empty quote"),
        ({"page": "a.md", "quote": "Text.", "grades": {"agent": 3}}, "not 0, 1 or 2"),
        ({"page": "a.md", "quote": "Text.", "grades": {"": 2}}, "channel"),
    ],
)
def test_a_broken_evidence_is_refused(evidence, message):
    with pytest.raises((ValueError, ReferenceError), match=message):
        ReferenceSet(
            questions=[ReferenceQuestion.model_validate(_question(evidence=[evidence]))]
        ).check()


def test_a_quote_without_a_page_is_accepted():
    question = ReferenceQuestion.model_validate(
        _question(
            evidence=[{"quote": "Refunds take thirty days.", "grades": {"agent": 2}}]
        )
    )
    assert question.evidence[0].page == ""
    assert question.golden_quotes()[0].grade() == 2


def test_the_effective_grade_prefers_human_then_agent():
    evidence = Evidence(quote="x", grades={"agent": 2, "human": 1})
    assert evidence.grade() == 1
    assert evidence.grade("agent") == 2
    assert Evidence(quote="x", grades={"agent": 2}).grade() == 2
    assert Evidence(quote="x", grades={}).grade() == 0


def test_an_unknown_split_is_refused():
    with pytest.raises(ReferenceError, match="dev or test"):
        ReferenceSet(
            questions=[ReferenceQuestion.model_validate(_question(split="later"))]
        ).check()


def test_rehash_changes_only_the_hash_line(tmp_path):
    text = "# keep this comment\n" + yaml.safe_dump(
        _question(hash="0" * 12), sort_keys=False
    )
    path = _write(tmp_path, text=text)
    changed = rehash_questions(path)
    assert changed[0]["before"] == "0" * 12
    assert changed[0]["after"] == content_hash(
        "How long do refunds take?", ["Refunds take thirty days."]
    )
    written = path.read_text(encoding="utf-8")
    assert "# keep this comment" in written
    assert f"hash: {changed[0]['after']}" in written


def test_rehash_check_writes_nothing(tmp_path):
    path = _write(tmp_path, text=yaml.safe_dump(_question(hash="0" * 12)))
    before = path.read_text(encoding="utf-8")
    assert rehash_questions(path, check=True)
    assert path.read_text(encoding="utf-8") == before


def test_dumping_twice_gives_the_same_bytes(tmp_path):
    path = _write(tmp_path, _question("q-1"), _question("q-2"))
    reference = load_reference_set(path)
    dump_reference_set(reference, path)
    first = path.read_text(encoding="utf-8")
    dump_reference_set(load_reference_set(path), path)
    assert path.read_text(encoding="utf-8") == first
