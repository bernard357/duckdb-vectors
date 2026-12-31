"""The gaps of a knowledge base: what is missing, why, and what repairs it.

The gaps are computed at each call from the files, the index, the vocabulary and
the last evaluation, with no call to a model, and nothing is stored. The same
knowledge base gives the same list, in the same order. A kind whose input is
missing or outdated is named in ``not_checked``, with the command that gives this
input: an empty list never hides a check that was not made.

The questions kept for the test are counted, never named: reading them to repair
a page would make the next evaluation look better than it is.
"""

from collections.abc import Iterable, Mapping
from typing import Any, Literal

import duckdb
from pydantic import BaseModel

from duckdb_vectors.cycle import StageName, reasons_of
from duckdb_vectors.freshness import Changes
from duckdb_vectors.locator import local_path
from duckdb_vectors.vocabulary import Vocabulary

type Kind = Literal[
    "question without answer",
    "cluster without label",
    "unused label",
    "page without label",
    "page not indexed",
    "stale annotation",
]

# A question has an answer when a relevant passage is in the first results.
DEPTH = 20
_TOPICS = ("$.topics", "$.topics[*]")


class Gap(BaseModel):
    """One gap: its subject, the evidence, and the stages that can repair it."""

    kind: Kind
    subject: str
    evidence: str
    stages: list[StageName]


class NotChecked(BaseModel):
    """A kind of gap that could not be computed, and the command to run first."""

    kind: Kind
    reason: str
    command: str


class Gaps(BaseModel):
    """The gaps, the kinds that were not checked, and the count of test failures."""

    gaps: list[Gap] = []
    not_checked: list[NotChecked] = []
    test_questions: dict[str, int] | None = None


class Asked(BaseModel):
    """A question, as the gaps need it."""

    text: str
    split: str = ""
    pages: list[str] = []


def unanswered(result: Mapping[str, Any]) -> list[str]:
    """The questions of a result file with no relevant passage in the hybrid search.

    The scenario counts, since it is what ``index`` embeds. A run that did not
    score 20 passages is read at its largest number.
    """
    conditions = result["conditions"]
    condition = conditions.get("scenario") or next(iter(conditions.values()))
    per_k = condition["hybrid"]["k"]
    depth = str(DEPTH) if str(DEPTH) in per_k else max(per_k, key=int)
    scores = per_k[depth]["scores"]
    return [
        item for item, score in zip(result["items"], scores, strict=True) if not score
    ]


def question_gaps(
    result: Mapping[str, Any], questions: Mapping[str, Asked]
) -> tuple[list[Gap], dict[str, int]]:
    """The development questions with no answer, and the count of the others."""
    failed = unanswered(result)
    found = []
    for name in sorted(failed):
        asked = questions.get(name)
        if asked is None or asked.split != "dev":
            continue
        where = f" in {', '.join(asked.pages)}" if asked.pages else ""
        found.append(
            Gap(
                kind="question without answer",
                subject=name,
                evidence=f"{asked.text} The passage that answers{where} is not in "
                f"the first {DEPTH} results. Check first that it does answer",
                stages=["evaluate", "file", "structure", "annotate"],
            )
        )
    test = {name for name, asked in questions.items() if asked.split == "test"}
    return found, {
        "evaluated": sum(1 for name in result["items"] if name in test),
        "without_answer": sum(1 for name in failed if name in test),
    }


def _labelled(con: duckdb.DuckDBPyConnection, vocabulary: Vocabulary) -> str:
    """Fill a temporary table with the chunks and their labels; gives its name."""
    topics = (
        [topic.label for topic in vocabulary.topics.topics]
        if (vocabulary.topics)
        else []
    )
    concepts = list(vocabulary.scheme.concepts) if vocabulary.scheme else []
    con.execute(
        "CREATE OR REPLACE TEMP TABLE gap_labels AS "
        "SELECT chunk_id, 'topic' AS kind, value AS label FROM chunk_attributes "
        "WHERE path IN (SELECT unnest($1)) AND value IN (SELECT unnest($2::VARCHAR[]))",
        [list(_TOPICS), topics],
    )
    found = con.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name = 'chunk_subjects'"
    ).fetchone()
    if found and concepts:
        con.execute(
            "INSERT INTO gap_labels SELECT chunk_id, 'concept', iri "
            "FROM chunk_subjects WHERE iri IN (SELECT unnest(?::VARCHAR[]))",
            [concepts],
        )
    return "gap_labels"


def label_gaps(
    con: duckdb.DuckDBPyConnection, vocabulary: Vocabulary, draft: str | None
) -> list[Gap]:
    """The clusters, the labels and the pages that the vocabulary leaves alone.

    ``draft`` names the current clusters; ``None`` skips them.
    """
    table = _labelled(con, vocabulary)
    try:
        found = [] if draft is None else _clusters(con, table, draft)
        return [*found, *_unused(con, table, vocabulary), *_pages(con, table)]
    finally:
        con.execute(f"DROP TABLE IF EXISTS {table}")


def _clusters(con: duckdb.DuckDBPyConnection, table: str, draft: str) -> list[Gap]:
    from duckdb_vectors.drafts import terms_of_groups

    terms = terms_of_groups(con, draft)
    rows = con.execute(
        f"SELECT number, count(*), count(DISTINCT locator) FROM cluster_members "
        f"WHERE draft = ? GROUP BY number HAVING count(*) FILTER "
        f"(WHERE chunk_id IN (SELECT chunk_id FROM {table})) = 0 ORDER BY number",
        [draft],
    ).fetchall()
    return [
        Gap(
            kind="cluster without label",
            subject=f"{draft}/{number}",
            evidence=f"passages: {chunks}, documents: {documents}, terms: "
            f"{', '.join(terms[number]) or 'none'}",
            stages=["structure"],
        )
        for number, chunks, documents in rows
    ]


def _unused(
    con: duckdb.DuckDBPyConnection, table: str, vocabulary: Vocabulary
) -> list[Gap]:
    used = {
        (kind, label)
        for kind, label in con.execute(
            f"SELECT DISTINCT kind, label FROM {table}"
        ).fetchall()
    }
    missing: list[tuple[str, str]] = []
    if vocabulary.topics:
        missing += [
            (topic.label, "topic")
            for topic in vocabulary.topics.topics
            if ("topic", topic.label) not in used
        ]
    if scheme := vocabulary.scheme:
        reached: set[str] = set()
        waiting = [label for kind, label in used if kind == "concept"]
        while waiting:
            iri = waiting.pop()
            if iri not in reached:
                reached.add(iri)
                if iri in scheme.concepts:
                    waiting += scheme.concepts[iri].broader
        missing += [
            (scheme.compact(iri), "concept")
            for iri in sorted(scheme.concepts)
            if iri not in reached
        ]
    return [
        Gap(
            kind="unused label",
            subject=name,
            evidence=f"no document has this {kind}"
            + (", or a narrower one" if kind == "concept" else ""),
            stages=["structure", "annotate"],
        )
        for name, kind in missing
    ]


def _pages(con: duckdb.DuckDBPyConnection, table: str) -> list[Gap]:
    rows = con.execute(
        f"SELECT locator, count(*) FROM chunks WHERE locator <> '' "
        f"GROUP BY locator HAVING count(*) FILTER "
        f"(WHERE chunk_id IN (SELECT chunk_id FROM {table})) = 0 ORDER BY locator"
    ).fetchall()
    return [
        Gap(
            kind="page without label",
            subject=local_path(locator),
            evidence="no topic and no concept of the vocabulary in its passages: "
            f"{chunks}",
            stages=["annotate"],
        )
        for locator, chunks in rows
    ]


def file_gaps(changes: Changes) -> list[Gap]:
    """The pages that the index does not have, or not in their last version."""

    def gaps(names: Iterable[str], evidence: str, stage: StageName) -> list[Gap]:
        return [
            Gap(
                kind="page not indexed", subject=name, evidence=evidence, stages=[stage]
            )
            for name in sorted(names)
        ]

    return [
        *gaps(changes.unreadable, "index could not read it", "file"),
        *gaps(changes.added, "new since the last indexing", "index"),
        *gaps(changes.modified, "modified since the last indexing", "index"),
    ]


def annotation_gaps(changes: Changes, stale_contexts: Iterable[str]) -> list[Gap]:
    """The pages that changed after their annotation."""
    reasons = dict.fromkeys(stale_contexts, "its context is missing or outdated")
    reasons |= dict.fromkeys(changes.added, "new since the last annotation")
    reasons |= dict.fromkeys(changes.modified, "modified since the last annotation")
    return [
        Gap(kind="stale annotation", subject=name, evidence=reason, stages=["annotate"])
        for name, reason in sorted(reasons.items())
    ]


def why_late(changes: Changes | None) -> str:
    """Why the labels of the index cannot be read as those of the files."""
    if changes is None:
        return "the folder of the documents is unknown"
    if not changes.checked:
        return changes.reason
    return f"the index is late: {reasons_of(changes)}" if changes.any else ""
