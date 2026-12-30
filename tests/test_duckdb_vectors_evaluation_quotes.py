"""Quoted evidence: matching chunks, stale and unreachable questions (#117)."""

from pathlib import Path

import pytest

from duckdb_vectors.evaluation.quotes import (
    matches,
    normalize,
    page_body,
    resolve,
    stale_questions,
)
from duckdb_vectors.evaluation.reference import ReferenceSet
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.models import Chunk

QUOTE = "The refund window is 30 days from the invoice date."


def _chunk(page: str, index: int, text: str) -> Chunk:
    return Chunk(chunk_id=f"{page}:{index}", locator=page, text=text)


def _reference(*evidence: dict, **changes) -> ReferenceSet:
    question = {
        "id": "q1",
        "question": "How long is the refund window?",
        "answer": "Thirty days from the invoice.",
        "split": "test",
        "evidence": list(evidence)
        or [
            {
                "page": "refund-policy.md",
                "quote": QUOTE,
                "grades": {"agent": 2},
            }
        ],
    }
    question.update(changes)
    return ReferenceSet.model_validate({"questions": [question]})


def test_normalize_folds_case_and_collapses_whitespace():
    assert normalize("  The Refund\n\twindow  ") == "the refund window"


@pytest.mark.parametrize(
    "chunk, expected",
    [
        (f"## Summary\n\n{QUOTE}\n\nMore text follows.", True),
        (QUOTE.upper().replace(" ", "  "), True),
        ("The refund window is 30 days", True),
        ("The refund window is 30 days, unless agreed otherwise in writing.", False),
        ("Something else entirely.", False),
    ],
)
def test_a_chunk_matches_when_it_holds_the_quote_or_lies_inside_it(chunk, expected):
    assert matches(chunk, QUOTE) is expected


def test_page_body_drops_the_front_matter():
    body = page_body(Path("fixtures/tagged/refund-policy.md"))
    assert "doc_id" not in body
    assert QUOTE in body


def test_a_question_whose_quotes_are_in_their_pages_is_fresh():
    assert stale_questions(_reference(), Path("fixtures/tagged")) == {}


def test_a_question_whose_quote_left_its_page_is_stale(tmp_path):
    (tmp_path / "refund-policy.md").write_text("The window is now 60 days.\n")
    stale = stale_questions(_reference(), tmp_path)
    assert stale == {"q1": [f"refund-policy.md: {QUOTE}"]}


def test_a_question_whose_page_is_gone_is_stale(tmp_path):
    assert list(stale_questions(_reference(), tmp_path)) == ["q1"]


def test_grade_0_evidence_never_makes_a_question_stale(tmp_path):
    reference = _reference(
        {"page": "refund-policy.md", "quote": QUOTE, "grades": {"agent": 2}},
        {"page": "gone.md", "quote": "Not here.", "grades": {"agent": 0}},
    )
    (tmp_path / "refund-policy.md").write_text(QUOTE)
    assert stale_questions(reference, tmp_path) == {}


def test_resolve_groups_the_matching_chunks_of_the_evidence_page():
    chunks = [
        _chunk("refund-policy.md", 0, "The refund window is 30 days"),
        _chunk("refund-policy.md", 1, f"{QUOTE} Ask support."),
        _chunk("refund-policy-consumer.md", 0, QUOTE),
        _chunk("pricing.md", 0, "Plans are billed monthly."),
    ]
    items, unreachable = resolve(_reference(), chunks)
    assert unreachable == []
    item = items[0]
    assert item.alternatives == [["refund-policy.md:0", "refund-policy.md:1"]]
    assert item.golden == []
    assert item.grades == {"refund-policy.md:0": 2, "refund-policy.md:1": 2}
    assert item.split == "test" and item.valid


def test_a_chunk_takes_the_highest_grade_of_the_quotes_it_matches():
    reference = _reference(
        {"page": "a.md", "quote": "First fact.", "grades": {"agent": 1}},
        {"page": "a.md", "quote": "Second fact.", "grades": {"agent": 2}},
    )
    items, _ = resolve(reference, [_chunk("a.md", 0, "First fact. Second fact.")])
    assert items[0].alternatives == [["a.md:0"], ["a.md:0"]]
    assert items[0].grades == {"a.md:0": 2}


def test_a_quote_without_a_page_is_matched_across_the_knowledge_base():
    reference = _reference({"quote": QUOTE, "grades": {"agent": 2}})
    chunks = [_chunk("a.md", 0, "Intro."), _chunk("b.md", 0, QUOTE)]
    items, unreachable = resolve(reference, chunks)
    assert unreachable == []
    assert items[0].alternatives == [["b.md:0"]]


def test_a_quote_without_a_page_is_stale_when_no_page_holds_it(tmp_path):
    reference = _reference({"quote": QUOTE, "grades": {"agent": 2}})
    (tmp_path / "a.md").write_text("Nothing.")
    assert list(stale_questions(reference, tmp_path)) == ["q1"]
    (tmp_path / "b.md").write_text(QUOTE)
    assert stale_questions(reference, tmp_path) == {}


def test_a_quote_cut_by_a_chunk_boundary_is_unreachable():
    chunks = [
        _chunk("refund-policy.md", 0, "Intro. The refund window is 30 days"),
        _chunk("refund-policy.md", 1, "from the invoice date. Ask support."),
    ]
    items, unreachable = resolve(_reference(), chunks)
    assert unreachable == ["q1"]
    assert items == []


def test_a_question_with_no_golden_quote_is_unreachable():
    reference = _reference(
        {"page": "refund-policy.md", "quote": QUOTE, "grades": {"agent": 0}}
    )
    items, unreachable = resolve(reference, [_chunk("refund-policy.md", 0, QUOTE)])
    assert items == [] and unreachable == ["q1"]


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
def test_a_quote_is_searched_in_the_pages_that_index_keeps(tmp_path):
    reference = _reference({"quote": QUOTE, "grades": {"agent": 2}})
    for folder in (".obsidian", "archive"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.md").write_text(f"# A\n\n{QUOTE}\n")
        rules = WalkRules(ignore=("archive/",))
        assert list(stale_questions(reference, tmp_path, rules)) == ["q1"]
        rules = WalkRules(ignore=(), include=(f"{folder}/",))
        assert stale_questions(reference, tmp_path, rules) == {}
        assert list(stale_questions(reference, tmp_path, rules, False)) == ["q1"]
