"""Grouping chunks by the similarity of their vectors."""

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
    return {member.locator.removeprefix("file://")[:2] for member in group.members}


def ids(groups):
    return [[member.chunk_id for member in group.members] for group in groups]


@pytest.mark.requirement("189-explore-corpus", "FR-001")
def test_the_families_are_found():
    groups = group_passages(*families([9, 6, 4]), groups=3)
    assert [len(group.members) for group in groups] == [9, 6, 4]
    assert [names(group) for group in groups] == [{"f0"}, {"f1"}, {"f2"}]


@pytest.mark.requirement("189-explore-corpus", "FR-001")
def test_a_document_is_in_the_group_of_each_of_its_subjects():
    passages, vectors = [], []
    for document in range(8):
        for section in range(3):
            passages.append(passage(f"d{document}", f"s{section}", number=section))
            vectors.append(near(SUBJECTS[section], RANDOM.normal(size=32) * 0.2))
    groups = group_passages(passages, vectors, groups=3)
    assert len(groups) == 3
    for group in groups:
        assert group.documents == 8
        assert len({member.section for member in group.members}) == 1


@pytest.mark.requirement("189-explore-corpus", "FR-002")
def test_a_small_group_is_kept_and_every_chunk_is_in_one_group():
    passages, vectors = families([6, 5, 1])
    groups = group_passages(passages, vectors, groups=3)
    assert [names(group) for group in groups] == [{"f0"}, {"f1"}, {"f2"}]
    held = [chunk for group in ids(groups) for chunk in group]
    assert sorted(held) == sorted(item.chunk_id for item in passages)


@pytest.mark.requirement("189-explore-corpus", "FR-002")
def test_one_long_document_has_groups_and_terms():
    passages, vectors = families([5, 5])
    passages = [
        item.model_copy(update={"locator": "file://book.md"}) for item in passages
    ]
    groups = group_passages(passages, vectors, groups=2)
    assert [group.documents for group in groups] == [1, 1]
    assert sorted(group.terms for group in groups) == [["familya"], ["familyb"]]


@pytest.mark.requirement("189-explore-corpus", "FR-004")
def test_the_same_vectors_give_the_same_groups():
    passages, vectors = families([9, 6, 4])
    first = group_passages(passages, vectors)
    assert group_passages(passages, vectors) == first


def test_the_most_used_words_come_first_when_they_tie():
    passages, vectors = families([3, 3])
    texts = ["aardvark zebra zebra", "beta"]
    passages = [
        item.model_copy(update={"text": texts[0] if at < 3 else texts[1]})
        for at, item in enumerate(passages)
    ]
    groups = group_passages(passages, vectors, groups=2)
    found = next(g.terms for g in groups if "zebra" in g.terms)
    assert found == ["zebra", "aardvark"]


def test_the_evidence_tells_a_group_from_the_others():
    first = group_passages(*families([9, 6, 4]), groups=3)[0]
    assert first.terms == ["familya"]
    assert first.headings == ["Overview"]
    assert first.passages == [member.chunk_id for member in first.members[:2]]


def test_the_main_documents_have_the_most_chunks():
    passages, vectors = families([6, 3])
    owners = ["b", "b", "b", "a", "a", "c", "d", "d", "d"]
    passages = [
        item.model_copy(update={"locator": f"file://{owner}.md"})
        for item, owner in zip(passages, owners, strict=True)
    ]
    first = group_passages(passages, vectors, groups=2)[0]
    assert first.main_documents == ["file://b.md", "file://a.md", "file://c.md"]


@pytest.mark.requirement("189-explore-corpus", "FR-003")
def test_the_number_of_groups_is_a_maximum():
    assert len(group_passages(*families([9, 6, 4]), groups=2)) == 2
    assert len(group_passages(*families([3]), groups=50)) <= 3


@pytest.mark.parametrize("size", [1, 4])
def test_chunks_that_are_all_the_same_are_one_group(size):
    passages, vectors = families([size])
    (group,) = group_passages(passages, [vectors[0]] * size)
    assert len(group.members) == size


def test_an_empty_scope_has_no_group():
    assert group_passages([], []) == []


@pytest.mark.requirement("189-explore-corpus", "FR-003")
@pytest.mark.parametrize("groups", [1, 101])
def test_a_number_of_groups_out_of_range_is_refused(groups):
    with pytest.raises(GroupingError, match="between 2 and 100"):
        group_passages(*families([4]), groups=groups)


@pytest.mark.requirement("189-explore-corpus", "FR-003")
@pytest.mark.parametrize(
    ("chunks", "expected"),
    [(1, 2), (10, 2), (100, 10), (1_000, 20), (10_000, 30), (100_000, 40)],
)
def test_the_default_number_of_groups_follows_the_logarithm(chunks, expected):
    assert default_groups(chunks) == expected


def test_a_word_of_most_documents_is_not_a_term():
    groups = group_passages(*families([9, 6, 4]), groups=3)
    assert all("shared" not in group.terms for group in groups)


@pytest.mark.requirement("189-explore-corpus", "FR-001")
def test_families_are_not_chained_through_the_chunks_between():
    """Each chunk is close to the next one, from one family to the other."""
    passages, vectors = families([6, 6])
    for step in range(1, 10):
        passages.append(passage(f"x{step}"))
        share = step / 10
        vectors.append(near(SUBJECTS[0] * (1 - share), SUBJECTS[1] * share, noise=0.01))
    groups = group_passages(passages, vectors, groups=3)
    assert any("f0" in names(group) for group in groups)
    assert any("f1" in names(group) for group in groups)
    assert not any({"f0", "f1"} <= names(group) for group in groups)
