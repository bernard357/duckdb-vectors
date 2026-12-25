"""Grouping documents and sections by the similarity of their vectors."""

import numpy as np
import pytest

from duckdb_vectors.grouping import (
    GroupingError,
    Passage,
    default_groups,
    group_passages,
)

RANDOM = np.random.default_rng(7)
COMMON = RANDOM.normal(size=32) * 3
SUBJECTS = RANDOM.normal(size=(6, 32))


def passage(document, section="", text="some words", number=0, title=""):
    locator = f"file://{document}.md"
    return Passage(
        chunk_id=f"{document}.md:{number}",
        locator=locator,
        section=section,
        title=title,
        text=text,
    )


def near(*directions, noise=0.05):
    """A vector close to the sum of ``directions``, as real documents are."""
    return COMMON + sum(directions) + RANDOM.normal(size=32) * noise


def families(sizes):
    passages, vectors = [], []
    for family, size in enumerate(sizes):
        for number in range(size):
            passages.append(
                passage(
                    f"f{family}-{number:02}",
                    text=f"shared words family{chr(97 + family)} item",
                    title="Overview",
                )
            )
            vectors.append(near(SUBJECTS[family]))
    return passages, vectors


def names(group):
    return {locator.removeprefix("file://")[:2] for locator, _ in group.members}


@pytest.mark.requirement("170-knowledge-loop", "FR-001", "FR-003")
def test_categories_finds_the_families():
    grouping = group_passages(*families([9, 6, 4]), "categories", groups=3)
    assert [len(group.members) for group in grouping.groups] == [9, 6, 4]
    assert [names(group) for group in grouping.groups] == [{"f0"}, {"f1"}, {"f2"}]
    assert grouping.ungrouped == []


def test_a_group_of_fewer_than_three_documents_is_dissolved():
    grouping = group_passages(*families([6, 5, 2]), "categories", groups=3)
    assert [names(group) for group in grouping.groups] == [{"f0"}, {"f1"}]
    assert {locator[:9] for locator, _ in grouping.ungrouped} == {"file://f2"}


@pytest.mark.requirement("170-knowledge-loop", "FR-001", "FR-003")
def test_facets_gathers_a_subject_across_documents():
    passages, vectors = [], []
    for document in range(8):
        for section in range(3):
            passages.append(passage(f"d{document}", f"s{section}", number=section))
            vectors.append(near(SUBJECTS[section], RANDOM.normal(size=32) * 0.2))
    grouping = group_passages(passages, vectors, "facets", groups=3)
    assert len(grouping.groups) == 3
    for group in grouping.groups:
        assert group.documents == 8
        assert len({section for _, section in group.members}) == 1


def test_a_document_with_one_section_has_no_facet():
    grouping = group_passages(*families([5, 5]), "facets")
    assert grouping.groups == []
    assert len(grouping.ungrouped) == 10


@pytest.mark.requirement("170-knowledge-loop", "FR-001")
def test_revisions_finds_versions_not_themes():
    passages, vectors = families([4, 4])
    version = near(SUBJECTS[4], SUBJECTS[5] * 2)
    for number in range(2):
        passages.append(passage(f"v{number}"))
        vectors.append(version + RANDOM.normal(size=32) * 0.01)
    themes = [
        item.model_copy(update={"text": f"alpha{at} beta{at} gamma{at} shared"})
        for at, item in enumerate(passages[:8])
    ]
    grouping = group_passages([*themes, *passages[8:]], vectors, "revisions")
    assert [names(group) for group in grouping.groups] == [{"v0", "v1"}]


@pytest.mark.requirement("170-knowledge-loop", "FR-004")
def test_the_same_vectors_give_the_same_groups():
    passages, vectors = families([9, 6, 4])
    first = group_passages(passages, vectors, "categories")
    assert group_passages(passages, vectors, "categories") == first


def test_the_most_used_words_come_first_when_they_tie():
    passages, vectors = families([3, 3])
    texts = ["aardvark zebra zebra", "beta"]
    passages = [
        item.model_copy(update={"text": texts[0] if at < 3 else texts[1]})
        for at, item in enumerate(passages)
    ]
    grouping = group_passages(passages, vectors, "categories", groups=2)
    found = next(g.terms for g in grouping.groups if "zebra" in g.terms)
    assert found == ["zebra", "aardvark"]


def test_the_evidence_tells_a_group_from_the_others():
    grouping = group_passages(*families([9, 6, 4]), "categories", groups=3)
    assert grouping.groups[0].terms == ["familya"]
    assert grouping.groups[0].headings == ["Overview"]
    assert len(grouping.groups[0].passages) == 2


@pytest.mark.requirement("170-knowledge-loop", "FR-002")
def test_the_number_of_groups_is_a_maximum():
    grouping = group_passages(*families([9, 6, 4]), "categories", groups=2)
    assert len(grouping.groups) <= 2
    few = group_passages(*families([3]), "categories", groups=50)
    assert len(few.groups) + len(few.ungrouped) <= 3


def test_documents_that_are_all_the_same_have_no_group():
    passages, vectors = families([4])
    same = group_passages(passages, [vectors[0]] * 4, "categories")
    assert same.groups == []
    assert len(same.ungrouped) == 4
    assert len(group_passages(passages, [vectors[0]] * 4, "revisions").groups) == 1


def test_an_empty_scope_has_no_group():
    assert group_passages([], [], "categories").groups == []


@pytest.mark.parametrize(("kind", "groups"), [("categories", 1), ("facets", 101)])
def test_a_number_of_groups_out_of_range_is_refused(kind, groups):
    with pytest.raises(GroupingError, match="between 2 and 100"):
        group_passages(*families([4]), kind, groups=groups)


def test_revisions_takes_no_number_of_groups():
    with pytest.raises(GroupingError, match="omit groups"):
        group_passages(*families([4]), "revisions", groups=3)


@pytest.mark.parametrize(("members", "expected"), [(3, 2), (213, 10), (5000, 30)])
def test_the_default_number_of_groups(members, expected):
    assert default_groups(members) == expected


def test_a_word_of_most_documents_is_not_a_term():
    passages, vectors = families([9, 6, 4])
    grouping = group_passages(passages, vectors, "categories", groups=3)
    assert all("shared" not in group.terms for group in grouping.groups)


@pytest.mark.requirement("170-knowledge-loop", "FR-003")
def test_categories_do_not_chain_families_through_the_documents_between():
    """Each document is close to the next one, from one family to the other."""
    passages, vectors = families([6, 6])
    for step in range(1, 10):
        passages.append(passage(f"x{step}"))
        share = step / 10
        vectors.append(near(SUBJECTS[0] * (1 - share), SUBJECTS[1] * share, noise=0.01))
    grouping = group_passages(passages, vectors, "categories", groups=3)
    assert any("f0" in names(group) for group in grouping.groups)
    assert any("f1" in names(group) for group in grouping.groups)
    assert not any({"f0", "f1"} <= names(group) for group in grouping.groups)
