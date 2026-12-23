"""Choose the sections of a group that fit a label best.

Grouping puts every section in some group, even one that fits none. A person who
approves the name of a group of sections has seen its best members, not the
others. So only the strongest sections get the label.

Two signals agree more often on the right sections than each alone: closeness to
the centre of the group, and closeness to the name and description of the label.
They have no common scale, so their ranks are added.
"""

import math
from collections.abc import Sequence
from typing import Any

import duckdb
from pydantic import BaseModel

from duckdb_vectors.filters import section_key
from duckdb_vectors.labels import LabelError, Target, read_members

# In the trial of #170, 37% of the sections of a group fitted its label, and 75%
# of the best quarter.
SHARE = 0.25
_SHOWN = 6
_CHARACTERS = 120


class Selection(BaseModel):
    """The sections that get a label, the strongest first."""

    kept: list[Target]
    left_out: int = 0
    examples: list[dict[str, Any]] = []


def is_cut(con: duckdb.DuckDBPyConnection, group: str) -> bool:
    """Whether ``group`` holds sections, of which only the strongest are kept."""
    draft = group.rsplit("/", 1)[0]
    row = con.execute(
        "SELECT kind FROM cluster_drafts WHERE name = ?", [draft]
    ).fetchone()
    return row is not None and row[0] == "facets"


def _closeness(
    con: duckdb.DuckDBPyConnection, group: str, label: Sequence[float]
) -> dict[tuple[str, str], float]:
    """The similarity of each section of ``group`` with ``label``."""
    draft, number = group.rsplit("/", 1)
    rows = con.execute(
        f"SELECT m.locator, m.section, max(list_cosine_similarity("
        f"c.embedding::FLOAT[], $3::FLOAT[])) FROM cluster_members m JOIN chunks c "
        f"ON c.locator = m.locator AND {section_key('c')} = m.section "
        "WHERE m.draft = $1 AND m.number = $2 GROUP BY ALL",
        [draft, int(number), list(label)],
    ).fetchall()
    return {(locator, section): round(value, 6) for locator, section, value in rows}


def _ranks(values: Sequence[float]) -> list[int]:
    """The rank of each value, the largest first; equal values share a rank."""
    first: dict[float, int] = {}
    for place, value in enumerate(sorted(values, reverse=True)):
        first.setdefault(value, place)
    return [first[value] for value in values]


def _spread(size: int, shown: int) -> list[int]:
    """Places at regular intervals, with the first and the last."""
    if size <= shown or shown < 2:
        return list(range(min(size, shown)))
    return [round(at * (size - 1) / (shown - 1)) for at in range(shown)]


def select(
    con: duckdb.DuckDBPyConnection,
    group: str,
    label: Sequence[float],
    share: float = SHARE,
    shown: int = _SHOWN,
) -> Selection:
    """The part ``share`` of a group of sections that fits ``label`` best.

    ``label`` is the vector of the name and description of the label.

    Raises:
        LabelError: no draft has this group, or the index has other vectors.
    """
    members = read_members(con, group)
    if not members:
        return Selection(kept=[])
    row = con.execute("SELECT len(embedding) FROM chunks LIMIT 1").fetchone()
    if row and row[0] != len(label):
        raise LabelError("the index was built with another embedding model: run index")
    close = _closeness(con, group, label)
    keys = [(target.locator, target.section or "") for target in members]
    # A section that left the index has no vector: it comes last.
    named = _ranks([close.get(key, -2.0) for key in keys])
    # The members in no group have no centre.
    central = not group.endswith("/0")
    scores = [name + (at if central else 0) for at, name in enumerate(named)]
    order = sorted(range(len(members)), key=lambda at: (scores[at], at))
    kept = [members[at] for at in order[: max(1, math.ceil(share * len(members)))]]
    return Selection(
        kept=kept,
        left_out=len(members) - len(kept),
        examples=_examples(con, [t for t in kept if _key(t) in close], shown),
    )


def _key(target: Target) -> tuple[str, str]:
    return target.locator, target.section or ""


def _examples(
    con: duckdb.DuckDBPyConnection, kept: list[Target], shown: int
) -> list[dict[str, Any]]:
    """The start of some sections, from the strongest to the weakest."""
    found = []
    for at in _spread(len(kept), shown):
        row = con.execute(
            f"SELECT c.text FROM chunks c WHERE c.locator = ? AND {section_key('c')} "
            "= ? ORDER BY c.position LIMIT 1",
            list(_key(kept[at])),
        ).fetchone()
        text = " ".join(str(row[0]).split()) if row else ""
        if len(text) > _CHARACTERS:
            text = text[: _CHARACTERS - 1] + "…"
        found.append({"target": str(kept[at]), "text": text})
    return found
