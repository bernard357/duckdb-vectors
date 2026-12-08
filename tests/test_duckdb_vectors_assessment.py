"""assess_topics and assess_skos: a bounded, deterministic proposal from pages."""

import shutil
from pathlib import Path

import pytest

from duckdb_vectors.annotation import assessment
from duckdb_vectors.annotation.topics import validate_topics

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "assessment"


@pytest.fixture
def pages(tmp_path):
    """A copy of the assessment pages, without the expected proposals."""
    folder = tmp_path / "assessment"
    shutil.copytree(FIXTURE, folder, ignore=shutil.ignore_patterns("expected.*"))
    return folder


def _labels(proposal):
    return [candidate.label for candidate in proposal.candidates]


def test_the_proposal_matches_the_committed_drafts(pages):
    topics = assessment.topics_yaml(assessment.assess_topics(pages))
    scheme = assessment.scheme_turtle(assessment.assess_skos(pages), "assessment")
    assert topics == (FIXTURE / "expected.topics.yaml").read_text()
    assert scheme == (FIXTURE / "expected.skos.ttl").read_text()


def test_the_proposal_is_deterministic(pages):
    first = assessment.assess_skos(pages)
    second = assessment.assess_skos(pages)
    assert first.model_dump() == second.model_dump()


def test_case_variants_fold_into_the_label_and_plurals_into_aliases(pages):
    proposal = assessment.assess_topics(pages)
    by_label = {candidate.label: candidate for candidate in proposal.candidates}
    assert by_label["Search"].aliases == []
    assert by_label["Embedding model"].aliases == ["Embedding models"]
    assert by_label["Keyword"].aliases == ["keywords"]
    assert proposal.folded >= 2


def test_the_drafted_topics_pass_the_vocabulary_check(pages):
    text = assessment.topics_yaml(assessment.assess_topics(pages))
    import yaml

    assert validate_topics(yaml.safe_load(text)).topics


def test_page_coverage_is_counted(pages):
    proposal = assessment.assess_topics(pages)
    by_label = {candidate.label: candidate for candidate in proposal.candidates}
    assert by_label["Hybrid retrieval"].pages == [
        "chunking.md",
        "glossary.md",
        "retrieval.md",
    ]
    assert proposal.pages == 3 and proposal.total == 3


def test_a_page_title_is_a_subject_not_furniture(pages):
    assert "Chunking" in _labels(assessment.assess_topics(pages))


def test_broader_comes_from_the_heading_hierarchy(pages):
    turtle = assessment.scheme_turtle(assessment.assess_skos(pages), "assessment")
    block = turtle.split("kb:embedding-model a skos:Concept")[1].split("\n\n")[0]
    assert "skos:broader kb:vector-search" in block


def test_the_cap_bounds_the_proposal(pages):
    assert len(assessment.assess_topics(pages, max_topics=2).candidates) == 2
    assert len(assessment.assess_skos(pages, max_concepts=3).candidates) == 3


def test_the_depth_bound_cuts_broader_links(pages):
    proposal = assessment.assess_skos(pages, depth=1)
    turtle = assessment.scheme_turtle(proposal, "assessment")
    assert "skos:broader" not in turtle


def test_the_assess_pass_writes_nothing_and_calls_no_model(pages, monkeypatch):
    import duckdb_vectors.generation as generation

    def boom(*args, **kwargs):
        raise AssertionError("no model call is expected")

    for name in dir(generation):
        if name.startswith(("resolve", "generate", "complete")):
            monkeypatch.setattr(generation, name, boom, raising=False)
    before = sorted(path.name for path in pages.iterdir())
    assessment.assess_topics(pages)
    assessment.assess_skos(pages)
    assert sorted(path.name for path in pages.iterdir()) == before
