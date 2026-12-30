"""Group the chunks of a corpus by the similarity of their vectors.

A chunk is the unit that has an embedding, and a document can then be in several
groups. The method is k-means on unit vectors. All the chunks of a corpus look
alike, so their mean is subtracted first.

The number of groups follows the logarithm of the number of chunks: 10 groups
for 100 chunks, then 10 more each time the corpus is ten times larger.

There is no random choice: the same vectors give the same groups.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict

# What one grouping accepts.
MAX_CHUNKS = 100_000
MIN_GROUPS = 2
MAX_GROUPS = 100
# More starts find better groups, and cost as much time each.
_STARTS = 8
_MANY = 2_000
_STARTS_FOR_MANY = 2
_ROUNDS = 60
_TERMS = 8
_MUCH_MORE = 3
# With fewer documents, a word in most of them can still name a subject.
_FEW_DOCUMENTS = 3
_HEADINGS = 4
_PASSAGES = 2
_DOCUMENTS = 3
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
    """One group: its chunks, the most central first, and its evidence."""

    members: list[Passage]
    terms: list[str] = []
    headings: list[str] = []
    passages: list[str] = []
    main_documents: list[str] = []

    @property
    def documents(self) -> int:
        return len({member.locator for member in self.members})


def default_groups(chunks: int) -> int:
    """A number of groups that a person can read, for a corpus of any size."""
    return max(MIN_GROUPS, round(10 * math.log10(max(chunks, 1)) - 10))


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def _sums(vectors: np.ndarray, owner: np.ndarray, count: int) -> np.ndarray:
    """The sum of the vectors of each owner."""
    columns = [np.bincount(owner, column, minlength=count) for column in vectors.T]
    return np.stack(columns, axis=1)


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


def _terms_of(
    uses: list[Counter[str]], documents: list[str]
) -> Callable[[list[int]], list[str]]:
    """What ranks the words that many members of a group have, and few others.

    A word that most documents contain names nothing, in any language, unless it
    is much more frequent in the group: the subject of a section in each document.
    With one or two documents, the chunks are counted instead. In a small group
    many words tie: those that its members use most come first.
    """
    words = [set(found) for found in uses]
    by_document: dict[str, set[str]] = defaultdict(set)
    for found, document in zip(words, documents, strict=True):
        by_document[document] |= found
    spread = Counter(word for found in words for word in found)
    total = len(words)
    if len(by_document) < _FEW_DOCUMENTS:
        common, holders = spread, total
    else:
        common = Counter(word for found in by_document.values() for word in found)
        holders = len(by_document)

    def rank(group: list[int]) -> list[str]:
        held = Counter(word for number in group for word in words[number])
        scores = {
            word: count
            / len(group)
            * math.log(count / len(group) * total / spread[word])
            for word, count in held.items()
            if count > 1
            and (
                common[word] * 2 <= holders
                or count * total >= _MUCH_MORE * len(group) * spread[word]
            )
        }
        times: Counter[str] = Counter()
        for number in group:
            times.update(uses[number])
        ranked = sorted(scores, key=lambda word: (-scores[word], -times[word], word))
        return [word for word in ranked if scores[word] > 0][:_TERMS]

    return rank


def _headings_of(group: list[int], titles: list[str]) -> list[str]:
    """The headings that most members have, the most frequent first."""
    held = Counter(titles[number] for number in group if titles[number])
    return sorted(held, key=lambda title: (-held[title], title))[:_HEADINGS]


def group_passages(
    passages: Sequence[Passage], vectors: Any, groups: int | None = None
) -> list[Group]:
    """Group ``passages``, the largest group first; each one is in one group.

    ``vectors`` has the embedding of each passage, in the same order.

    Raises:
        GroupingError: a number of groups that does not apply.
    """
    if groups is not None and not MIN_GROUPS <= groups <= MAX_GROUPS:
        raise GroupingError(f"groups must be between {MIN_GROUPS} and {MAX_GROUPS}")
    if not passages:
        return []
    raw = _unit(np.asarray(vectors, dtype=np.float32))
    # Many small numbers are added: the sum needs the double precision.
    spread = raw - raw.mean(axis=0, dtype=np.float64).astype(np.float32)
    lengths = np.linalg.norm(spread, axis=1)
    # A chunk that is the mean has no direction: it is as far from every centre.
    units = np.where(lengths[:, None] > 1e-6, _unit(spread), 0.0).astype(np.float32)
    starts = _STARTS if len(passages) <= _MANY else _STARTS_FOR_MANY
    labels = k_means(
        units,
        groups or default_groups(len(passages)),
        np.argsort(-np.round(lengths, 6), kind="stable")[:starts].tolist(),
    )
    uses = [Counter(_WORD.findall(item.text.lower())) for item in passages]
    titles = [_ANCHOR.sub("", item.title) for item in passages]
    terms_of = _terms_of(uses, [item.locator for item in passages])

    result: list[Group] = []
    for label in np.unique(labels):
        group = np.nonzero(labels == label)[0]
        centre = _unit(units[group].sum(axis=0)[None])[0]
        closeness = np.round(units[group] @ centre, 6)
        ranked = group[np.argsort(-closeness, kind="stable")].tolist()
        held = Counter(passages[at].locator for at in ranked)
        result.append(
            Group(
                members=[passages[at] for at in ranked],
                terms=terms_of(ranked),
                headings=_headings_of(ranked, titles),
                passages=[passages[at].chunk_id for at in ranked[:_PASSAGES]],
                main_documents=sorted(held, key=lambda name: (-held[name], name))[
                    :_DOCUMENTS
                ],
            )
        )
    result.sort(key=lambda group: (-len(group.members), group.members[0].chunk_id))
    return result
