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


# A book split into a few long chapters


def _book(folder: Path, chapters: dict[str, str]) -> Path:
    folder.mkdir()
    for number, (name, body) in enumerate(chapters.items(), start=1):
        (folder / f"{number:02d}-{name}.md").write_text(
            f"---\ntitle: Homo hortus — {name.capitalize()}\n---\n\n{body}",
            encoding="utf-8",
        )
    return folder


def test_a_comment_in_a_code_block_is_not_a_heading():
    text = "## Soil\n\n```r\n# calcul de la fourchette\nx <- 1 # **bold**\n```\n"
    labels = [term.text for term in assessment.terms_of(text)]
    assert labels == ["Soil"]


def test_the_number_of_a_heading_is_not_part_of_its_label():
    text = "### 2 Température\n\n#### 2.2.4 Vernalisation et montaison\n"
    terms = assessment.terms_of(text)
    assert [term.text for term in terms] == [
        "Température",
        "Vernalisation et montaison",
    ]
    assert terms[1].parent == "Température"


def test_a_title_prefix_shared_by_every_page_is_dropped(tmp_path):
    folder = _book(
        tmp_path / "book",
        {name: "Text.\n" for name in ("lumière", "vent", "sol", "eau")},
    )
    page = folder / "02-vent.md"
    page.write_text(page.read_text().replace("— Vent", "— 4 Vent"))
    labels = _labels(assessment.assess_topics(folder))
    assert {"Lumière", "Vent", "Sol", "Eau"} <= set(labels)
    assert not any("hortus" in label for label in labels)


def test_a_short_collection_counts_the_sections_a_term_covers(tmp_path):
    folder = _book(
        tmp_path / "book",
        {
            "température": (
                "## Vernalisation\n\nCold makes a plant bolt.\n\n"
                "## Montaison\n\nVernalisation explains bolting.\n\n"
                "## Gel\n\nA frost is cold.\n"
            ),
            "lumière": "## Photopériode\n\nDay length.\n",
            "vent": "## Brise\n\nAir.\n",
            "sol": "## Texture\n\nSand and clay.\n",
        },
    )
    proposal = assessment.assess_topics(folder)
    by_label = {candidate.label: candidate for candidate in proposal.candidates}
    assert by_label["Vernalisation"].sections == 2
    assert by_label["Vernalisation"].pages == ["01-température.md"]
    assert "Gel" not in by_label


def test_a_long_collection_still_counts_pages(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    for number in range(assessment.SECTION_PAGES):
        (folder / f"page-{number:02d}.md").write_text(
            f"# Page {number}\n\n## Retention\n\nRetention, again.\n"
            if number == 0
            else f"# Page {number}\n\nText.\n",
            encoding="utf-8",
        )
    labels = _labels(assessment.assess_topics(folder))
    assert "Retention" not in labels


def test_a_short_collection_ranks_by_the_sections_covered(tmp_path):
    folder = _book(
        tmp_path / "book",
        {
            "température": (
                "## Introduction\n\nCold.\n\n## Gel\n\nGel and gel.\n\n"
                "## Abri\n\nAgainst gel.\n\n## Serre\n\nNo gel here.\n"
            ),
            "lumière": "## Photopériode\n\nGel at night.\n",
            "vent": "## Brise\n\nAir.\n",
            "sol": "## Texture\n\nSand.\n",
        },
    )
    labels = _labels(assessment.assess_topics(folder))
    assert labels[0] == "Gel"
    assert "Introduction" not in labels


_FRENCH = (
    "## Semis\n\nLe semis des graines se fait dans une terre fine et humide, "
    "et la levée dépend de la température du sol. Les plants sont repiqués "
    "quand ils ont deux feuilles.\n"
)


def test_the_language_of_french_pages_is_detected(tmp_path):
    folder = _book(
        tmp_path / "book", {name: _FRENCH for name in ("lumière", "vent", "sol")}
    )
    proposal = assessment.assess_skos(folder)
    assert proposal.language == "fr"
    turtle = assessment.scheme_turtle(proposal, "book")
    assert "@fr" in turtle
    assert "@en" not in turtle


def test_the_language_of_english_pages_is_english(pages):
    assert assessment.assess_skos(pages).language == "en"


def test_the_language_of_the_front_matter_wins(tmp_path):
    folder = _book(tmp_path / "book", {name: _FRENCH for name in ("sol", "eau")})
    for page in folder.glob("*.md"):
        page.write_text(page.read_text().replace("---\n\n", "lang: de\n---\n\n", 1))
    assert assessment.assess_skos(folder).language == "de"


def test_concept_ids_fold_accents_into_plain_letters(tmp_path):
    folder = _book(
        tmp_path / "book", {name: _FRENCH for name in ("température", "maïs")}
    )
    turtle = assessment.scheme_turtle(assessment.assess_skos(folder), "book")
    assert "kb:temperature a skos:Concept" in turtle
    assert "kb:mais a skos:Concept" in turtle


def _topics(*entries):
    from duckdb_vectors.annotation.topics import Topic, TopicList

    return TopicList(topics=[Topic(**entry) for entry in entries])


def test_a_curated_topic_list_seeds_the_concepts(pages):
    topics = _topics(
        {
            "id": "hybrid",
            "label": "Hybrid retrieval",
            "aliases": ["hybrid search"],
            "description": "Vector and keyword search together.",
        },
        {"id": "chunks", "label": "Chunking", "description": "Cutting pages."},
    )
    proposal = assessment.assess_skos(pages, topics=topics)
    assert proposal.source == "topics"
    assert _labels(proposal) == ["Hybrid retrieval", "Chunking"]
    assert proposal.matched
    turtle = assessment.scheme_turtle(proposal, "assessment")
    assert "kb:hybrid a skos:Concept" in turtle
    assert "kb:chunks a skos:Concept" in turtle
    assert 'skos:altLabel "hybrid search"@en' in turtle
    assert '"Vector and keyword search together."@en' in turtle
    assert "Rewrite this description" not in turtle


def test_a_curated_topic_list_is_not_cut_to_the_bound(pages):
    topics = _topics(
        *(
            {"id": f"t{n}", "label": f"Topic {n}", "description": "A topic."}
            for n in range(assessment.MAX_TOPICS + 5)
        )
    )
    proposal = assessment.assess_skos(pages, topics=topics)
    assert len(proposal.candidates) == assessment.MAX_TOPICS + 5


def test_without_topics_the_proposal_comes_from_the_pages(pages):
    assert assessment.assess_skos(pages).source == "pages"
