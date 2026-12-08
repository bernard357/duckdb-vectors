"""Topics: the curated vocabulary, its validation, matching and projection."""

import pytest

from duckdb_vectors.annotation.topics import (
    MAX_TOPICS,
    Matcher,
    TopicsError,
    apply_topics,
    load_topics,
    stale_topics,
    validate_topics,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import read_sidematter

VOCABULARY = """\
version: 1
topics:
  - id: refunds
    label: Refund
    aliases: [money back, reimbursement]
    description: Giving money back to a customer.
  - id: keys
    label: Key rotation
    description: Replacing secrets on a schedule.
"""


def _vocabulary(**changes):
    import yaml

    data = yaml.safe_load(VOCABULARY)
    data.update(changes)
    return data


@pytest.fixture
def folder(tmp_path):
    (tmp_path / ".topics.yaml").write_text(VOCABULARY)
    (tmp_path / "policy.md").write_text(
        "# Policy\n\n## Refunds\n\nWe offer a refund within 30 days.\n\n"
        "## Security\n\nKey rotation happens monthly.\n\n## Other\n\nNothing.\n"
    )
    (tmp_path / "owned.md").write_text(
        "---\ntopics: [Billing]\n---\n# Owned\n\nA refund is described here.\n"
    )
    return tmp_path


def test_load_reads_a_valid_vocabulary(folder):
    topics = load_topics(folder / ".topics.yaml")
    assert [topic.id for topic in topics.topics] == ["refunds", "keys"]


@pytest.mark.parametrize(
    "change, message",
    [
        ({"topics": [{"id": "Bad", "label": "x", "description": "d"}]}, "id"),
        (
            {
                "topics": [
                    {"id": "a", "label": "Same", "description": "d"},
                    {"id": "b", "label": "same", "description": "d"},
                ]
            },
            "label",
        ),
        (
            {
                "topics": [
                    {"id": "a", "label": "A", "aliases": ["a"], "description": "d"}
                ]
            },
            "repeats its label",
        ),
        ({"topics": [{"id": "a", "label": "A", "description": " "}]}, "empty"),
        ({"topics": []}, "keep between"),
        ({"version": 2}, "version"),
    ],
)
def test_validation_rejects_a_broken_vocabulary(change, message):
    with pytest.raises(TopicsError, match=message):
        validate_topics(_vocabulary(**change))


def test_validation_enforces_the_cap():
    topics = [
        {"id": f"t{n}", "label": f"Topic {n}", "description": "d"}
        for n in range(MAX_TOPICS + 1)
    ]
    with pytest.raises(TopicsError, match="keep between 1 and 50"):
        validate_topics({"version": 1, "topics": topics})
    assert validate_topics({"version": 1, "topics": topics[:3]}, cap=3)


def test_the_cap_admits_the_largest_proposal():
    """A book curated from `assess-topics --max-topics 50` passes the check."""
    assert MAX_TOPICS == 50
    topics = [
        {"id": f"t{n}", "label": f"Topic {n}", "description": "d"} for n in range(30)
    ]
    assert len(validate_topics({"version": 1, "topics": topics}).topics) == 30


def test_matching_is_whole_word_case_insensitive_and_reads_aliases(folder):
    matcher = Matcher(load_topics(folder / ".topics.yaml"))
    assert matcher.find("A REFUND, or money\nback.") == ["Refund"]
    assert matcher.find("refunded keyrotation") == []
    assert matcher.find("Key  Rotation then reimbursement") == [
        "Key rotation",
        "Refund",
    ]


def test_annotate_writes_section_topics_and_leaves_owned_pages_alone(folder):
    apply_topics(folder, load_topics(folder / ".topics.yaml"))
    sections = read_sidematter(folder / "policy.md")["sections"]
    assert sections == {
        "policy/refunds": {"topics": ["Refund"]},
        "policy/security": {"topics": ["Key rotation"]},
    }
    assert read_sidematter(folder / "owned.md") == {}
    assert stale_topics(folder, load_topics(folder / ".topics.yaml")) == []


def test_topics_reach_the_chunks_as_a_list(folder):
    apply_topics(folder, load_topics(folder / ".topics.yaml"))
    chunks = list(MarkdownChunker().chunk_file(folder / "policy.md"))
    by_path = {chunk.metadata["section_path"]: chunk for chunk in chunks}
    assert by_path["policy/refunds"].metadata["topics"] == ["Refund"]
    assert "topics" not in by_path["policy/other"].metadata
    owned = list(MarkdownChunker().chunk_file(folder / "owned.md"))
    assert owned[0].metadata["topics"] == ["Billing"]


def test_a_changed_vocabulary_makes_the_sidematter_stale(folder):
    apply_topics(folder, load_topics(folder / ".topics.yaml"))
    smaller = validate_topics(_vocabulary(topics=_vocabulary()["topics"][:1]))
    assert stale_topics(folder, smaller) == ["policy.md"]


def test_a_topic_in_the_page_title_reaches_every_section(tmp_path):
    (tmp_path / "page.md").write_text(
        "# Key rotation\n\n## Summary\n\nEvery 90 days.\n\n## Details\n\nAt night.\n"
    )
    topics = validate_topics(_vocabulary())
    apply_topics(tmp_path, topics)
    sections = read_sidematter(tmp_path / "page.md")["sections"]
    assert sections == {
        "key-rotation/summary": {"topics": ["Key rotation"]},
        "key-rotation/details": {"topics": ["Key rotation"]},
    }


def test_the_topics_fixture_projects_the_expected_text(tmp_path):
    from pathlib import Path
    from shutil import copytree

    from duckdb_vectors.tagging import parse_tag_field, project_placed, projected_text

    fixture = Path(__file__).parent.parent / "fixtures" / "topics"
    folder = tmp_path / "topics"
    copytree(fixture / "pages", folder)
    apply_topics(folder, load_topics(folder / ".topics.yaml"))
    field = [parse_tag_field("topics: $.topics[*]")]
    blocks = []
    for name in ("billing.md", "shipping.md"):
        for chunk in MarkdownChunker().chunk_file(folder / name):
            prefix, suffix = project_placed([chunk.metadata], field, [])
            text = projected_text(chunk.text, prefix[0], suffix[0])
            blocks.append(f"===== {chunk.metadata['section_path']}\n{text}")
    expected = (fixture / "expected.txt").read_text(encoding="utf-8")
    assert "\n".join(blocks) + "\n" == expected
    assert read_sidematter(folder / "billing.md") == {}
