"""Group documents, or their sections, by the similarity of their vectors.

Three kinds of grouping answer three questions. ``categories`` finds families
of documents, ``facets`` finds the subjects that recur in sections of many
documents, and ``revisions`` finds the versions of one document.

``categories`` and ``facets`` use k-means on unit vectors. All the documents of
a knowledge base look alike, so the mean of all of them is subtracted first;
for ``facets`` it is the mean of the document of each section, which leaves what
the section says beyond the subject of its document. ``revisions`` links the
documents that are almost the same, step by step.

There is no random choice: the same vectors give the same groups.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from duckdb_vectors.clustering import _components

Kind = Literal["categories", "facets", "revisions"]
KINDS: tuple[Kind, ...] = ("categories", "facets", "revisions")
# What one grouping accepts: chunks to read, and documents to compare in pairs.
MAX_CHUNKS = 100_000
MAX_REVISION_DOCUMENTS = 5_000
MIN_GROUPS = 2
MAX_DEFAULT_GROUPS = 30
MAX_GROUPS = 100
# A label is worth a word of the vocabulary from three documents.
MIN_DOCUMENTS = {"categories": 3, "facets": 3, "revisions": 2}
# Versions of a document are close, and share most of their words: the vectors
# alone also bring together two pages on the same subject.
REVISION_DISTANCE = 0.1
REVISION_WORDS = 0.6
# More starts find better groups, and cost as much time each.
_STARTS = 8
_MANY = 2_000
_STARTS_FOR_MANY = 2
_ROUNDS = 60
_TERMS = 8
_MUCH_MORE = 3
_HEADINGS = 4
_PASSAGES = 2
_WORD = re.compile(r"[^\W\d_][\w-]{2,}")
_ANCHOR = re.compile(r"\s*\{#[^}]*\}\s*$")


class GroupingError(ValueError):
    """The grouping cannot run; the message says why."""


class Passage(BaseModel):
    """One chunk of the scope, without its vector."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    locator: str
    section: str
    title: str
    text: str


class Group(BaseModel):
    """One group: its members, the most central first, and its evidence."""

    members: list[tuple[str, str]]
    terms: list[str] = []
    headings: list[str] = []
    passages: list[str] = []

    @property
    def documents(self) -> int:
        return len({locator for locator, _ in self.members})


class Grouping(BaseModel):
    """The groups, the largest first, and the members that are in none."""

    groups: list[Group]
    ungrouped: list[tuple[str, str]]


def default_groups(members: int) -> int:
    """A number of groups that a person can review."""
    return max(MIN_GROUPS, min(MAX_DEFAULT_GROUPS, round(math.sqrt(members / 2))))


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def _sums(vectors: np.ndarray, owner: np.ndarray, count: int) -> np.ndarray:
    """The sum of the vectors of each owner."""
    columns = [np.bincount(owner, column, minlength=count) for column in vectors.T]
    return np.stack(columns, axis=1)


def _means(vectors: np.ndarray, owner: np.ndarray, count: int) -> np.ndarray:
    """The mean of the vectors of each owner."""
    return _sums(vectors, owner, count) / np.bincount(owner, minlength=count)[:, None]


def k_means(vectors: np.ndarray, count: int, starts: list[int]) -> np.ndarray:
    """The group of each unit vector, for at most ``count`` groups.

    Of the results from each of ``starts``, the one with the closest members
    wins, then the first.
    """
    results = [_k_means(vectors, count, first) for first in starts]
    return max(results, key=lambda result: round(result[0], 6))[1]


def _k_means(vectors: np.ndarray, count: int, first: int) -> tuple[float, np.ndarray]:
    """The closeness of the members to their centre, and their groups.

    The centres start from ``first``, then each time from the vector that is the
    farthest from those chosen. Ties go to the first vector.
    """
    chosen = [first]
    nearest = np.round(vectors @ vectors[first], 6)
    while len(chosen) < min(count, len(vectors)):
        following = int(np.argmin(nearest))
        if nearest[following] >= 1.0 - 1e-6:
            break  # every vector equals a centre
        chosen.append(following)
        nearest = np.maximum(nearest, np.round(vectors @ vectors[following], 6))
    centres = vectors[chosen]
    found = np.zeros(len(vectors), dtype=int)
    for _ in range(_ROUNDS):
        found = np.argmax(np.round(vectors @ centres.T, 6), axis=1)
        sums = _sums(vectors, found, len(centres))
        empty = np.bincount(found, minlength=len(centres)) == 0
        sums[empty] = centres[empty]
        moved = _unit(sums)
        if np.allclose(moved, centres, atol=1e-6):
            break
        centres = moved
    return float((vectors @ centres.T).max(axis=1).mean()), found


def _versions(
    vectors: np.ndarray, names: list[str], words: list[set[str]]
) -> list[list[int]]:
    """The documents linked by steps from one version to a close one."""
    distances = 1.0 - vectors @ vectors.T
    left, right = np.nonzero(np.triu(distances <= REVISION_DISTANCE, k=1))
    edges = [
        (names[a], names[b], 0.0)
        for a, b in zip(left.tolist(), right.tolist(), strict=True)
        if len(words[a] & words[b]) >= REVISION_WORDS * len(words[a] | words[b])
    ]
    index = {name: number for number, name in enumerate(names)}
    return [[index[name] for name in group] for group in _components(names, edges)]


def _terms_of(
    uses: list[Counter[str]], documents: list[str]
) -> Callable[[list[int]], list[str]]:
    """What ranks the words that many members of a group have, and few others.

    A word that most documents contain names nothing, in any language, unless it
    is much more frequent in the group: the subject of a section in each document.
    In a small group many words tie: those that its members use most come first.
    """
    words = [set(found) for found in uses]
    by_document: dict[str, set[str]] = defaultdict(set)
    for found, document in zip(words, documents, strict=True):
        by_document[document] |= found
    common = Counter(word for found in by_document.values() for word in found)
    spread = Counter(word for found in words for word in found)
    total = len(words)

    def rank(group: list[int]) -> list[str]:
        held = Counter(word for number in group for word in words[number])
        scores = {
            word: count
            / len(group)
            * math.log(count / len(group) * total / spread[word])
            for word, count in held.items()
            if count > 1
            and (
                common[word] * 2 <= len(by_document)
                or count * total >= _MUCH_MORE * len(group) * spread[word]
            )
        }
        times: Counter[str] = Counter()
        for number in group:
            times.update(uses[number])
        ranked = sorted(scores, key=lambda word: (-scores[word], -times[word], word))
        return [word for word in ranked if scores[word] > 0][:_TERMS]

    return rank


def _headings_of(group: list[int], titles: list[set[str]]) -> list[str]:
    """The headings that most members have, the most frequent first."""
    held = Counter(title for number in group for title in titles[number])
    return sorted(held, key=lambda title: (-held[title], title))[:_HEADINGS]


def group_passages(
    passages: Sequence[Passage],
    vectors: Any,
    kind: Kind,
    groups: int | None = None,
) -> Grouping:
    """Group the documents, or the sections, that ``passages`` belong to.

    ``vectors`` has the embedding of each passage, in the same order.

    Raises:
        GroupingError: a number of groups that does not apply.
    """
    if groups is not None and kind == "revisions":
        raise GroupingError("revisions finds its own number of groups: omit groups")
    if groups is not None and not MIN_GROUPS <= groups <= MAX_GROUPS:
        raise GroupingError(f"groups must be between {MIN_GROUPS} and {MAX_GROUPS}")
    if not passages:
        return Grouping(groups=[], ungrouped=[])
    raw = _unit(np.asarray(vectors, dtype=np.float32))
    documents = sorted({passage.locator for passage in passages})
    number = {locator: index for index, locator in enumerate(documents)}
    document_of = np.array([number[passage.locator] for passage in passages])
    centres = _means(raw, document_of, len(documents))

    if kind == "facets":
        members = sorted({(item.locator, item.section) for item in passages})
        place = {member: index for index, member in enumerate(members)}
        owner = np.array([place[(item.locator, item.section)] for item in passages])
        base = centres[[number[locator] for locator, _ in members]]
    else:
        members = [(locator, "") for locator in documents]
        owner = document_of
        middle = centres.mean(axis=0) if kind == "categories" else 0.0 * centres[0]
        base = np.broadcast_to(middle, centres.shape)
    spread = _means(raw, owner, len(members)) - base
    uses: list[Counter[str]] = [Counter() for _ in members]
    titles: list[set[str]] = [set() for _ in members]
    chunks: dict[int, list[int]] = defaultdict(list)
    for index, passage in enumerate(passages):
        uses[owner[index]].update(_WORD.findall(passage.text.lower()))
        titles[owner[index]].add(_ANCHOR.sub("", passage.title))
        chunks[int(owner[index])].append(index)
    lengths = np.linalg.norm(spread, axis=1)
    # A member that is its own mean has no direction to compare.
    kept = np.nonzero(lengths > 1e-6)[0]
    if not len(kept):
        return Grouping(groups=[], ungrouped=members)
    units = _unit(spread[kept])
    if kind == "revisions":
        found = _versions(
            units,
            [members[index][0] for index in kept],
            [set(uses[index]) for index in kept],
        )
    else:
        starts = _STARTS if len(kept) <= _MANY else _STARTS_FOR_MANY
        labels = k_means(
            units,
            groups or default_groups(len(kept)),
            np.argsort(-np.round(lengths[kept], 6), kind="stable")[:starts].tolist(),
        )
        found = [np.nonzero(labels == label)[0].tolist() for label in np.unique(labels)]

    terms_of = _terms_of(uses, [locator for locator, _ in members])

    result: list[Group] = []
    left_out = set(range(len(members)))
    for group in found:
        indices = [int(kept[position]) for position in group]
        if len({members[index][0] for index in indices}) < MIN_DOCUMENTS[kind]:
            continue
        centre = _unit(units[group].sum(axis=0)[None])[0]
        closeness = np.round(units[group] @ centre, 6).tolist()
        order = sorted(range(len(group)), key=lambda at: (-closeness[at], indices[at]))
        ranked = [indices[at] for at in order]
        central = [
            max(
                chunks[index],
                key=lambda at: (round(float((raw[at] - base[index]) @ centre), 6), -at),
            )
            for index in ranked[:_PASSAGES]
        ]
        left_out -= set(indices)
        result.append(
            Group(
                members=[members[index] for index in ranked],
                terms=terms_of(indices),
                headings=_headings_of(indices, titles),
                passages=[passages[at].chunk_id for at in central],
            )
        )
    result.sort(key=lambda group: (-len(group.members), min(group.members)))
    return Grouping(groups=result, ungrouped=[members[at] for at in sorted(left_out)])
