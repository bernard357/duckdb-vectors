"""Indexing-time statistics about the attributes of the chunks.

``rebuild`` derives attribute coverage, distributions and vocabulary concepts
from the stored chunks and writes them to dedicated tables. Filters take
the known attributes from them, and the MCP tools the findings of the scheme:
none scans ``json_tree`` over the corpus. A rebuild is atomic; a failed one
leaves the previous generation in place and marks it stale in ``index_state``.
"""

from __future__ import annotations

import datetime
import json
import statistics
from collections import Counter, defaultdict
from typing import Any

from duckdb_vectors.filters import OPERATORS

ATTRIBUTES_TABLE = "kb_attribute_stats"
VOCABULARY_TABLE = "kb_vocabulary"
STATS_KEY = "attribute_stats"
VOCABULARY_KEY = "vocabulary"
STATS_VERSION = "1"

ATTRIBUTES_DDL = f"""
    CREATE TABLE IF NOT EXISTS {ATTRIBUTES_TABLE} (
        path TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        type TEXT NOT NULL,
        coverage INTEGER NOT NULL,
        total INTEGER NOT NULL,
        distinct_count INTEGER NOT NULL,
        filterable BOOLEAN NOT NULL,
        origin TEXT NOT NULL,
        operators TEXT NOT NULL,
        top_values TEXT NOT NULL,
        shape TEXT NOT NULL,
        sample TEXT NOT NULL,
        example TEXT NOT NULL,
        generated_at TEXT NOT NULL
    )
"""
VOCABULARY_DDL = f"""
    CREATE TABLE IF NOT EXISTS {VOCABULARY_TABLE} (
        iri TEXT PRIMARY KEY,
        label TEXT NOT NULL,
        level INTEGER NOT NULL,
        broader TEXT NOT NULL,
        narrower TEXT NOT NULL,
        chunks INTEGER NOT NULL,
        validation TEXT NOT NULL,
        source TEXT NOT NULL,
        source_hash TEXT NOT NULL,
        generated_at TEXT NOT NULL
    )
"""

# Attributes an indexer always attaches, as opposed to attributes a projection
# or a caller adds to the document frontmatter.
CORE_PATHS = frozenset(
    {
        "$.section_path",
        "$.document.title",
        "$.topics",
        "$.topics[*]",
        "$.tags",
        "$.skos.subject",
        "$.skos.subject[*]",
        "$.skos.labels",
        "$.skos.broader",
        "$.skos.narrower",
        "$.skos.related",
    }
)
_BASE_OPERATORS = ("eq", "ne", "in", "nin", "exists", "type", "caseInsensitive")


def operators_for(kind: str, type_name: str) -> list[str]:
    """The operators that apply to an attribute, for the caller to choose from."""
    result = list(_BASE_OPERATORS)
    if kind == "array":
        result.append("all")
    if type_name == "number":
        result.extend(("gt", "gte", "lt", "lte"))
    else:
        result.extend(("prefix", "contains", "matches"))
    return sorted(set(result) & (set(OPERATORS) - {"caseInsensitive"})) + [
        "caseInsensitive"
    ]


def _shape(type_name: str, values: list[Any]) -> dict[str, Any]:
    if type_name == "number":
        numbers = [float(value) for value in values]
        return {
            "min": min(numbers),
            "median": statistics.median(numbers),
            "max": max(numbers),
        }
    if type_name == "boolean":
        counts = Counter(str(value) for value in values)
        return {"true": counts["True"], "false": counts["False"]}
    return {"distinct": len(set(str(value) for value in values))}


def _example(path: str, kind: str, values: list[Any]) -> dict[str, Any]:
    key = path.removeprefix("$.")
    if kind == "array" and len(values) > 1:
        return {key: {"in": [values[0], values[1]]}}
    return {key: {"eq": values[0]}} if values else {key: {"exists": True}}


def rebuild(
    store: Any,
    scheme: Any | None = None,
    stamp: datetime.datetime | None = None,
) -> None:
    """Recompute both statistics tables from the current index.

    The two writes are one transaction. ``stamp`` is the indexing job's time;
    when omitted the current UTC time is used. A failed rebuild leaves the
    previous generation untouched but records the stale state.
    """
    generated = (stamp or datetime.datetime.now(datetime.UTC)).isoformat()
    try:
        rows = store._con.execute(
            "SELECT chunk_id, path, value, num, flag, type FROM chunk_attributes"
        ).fetchall()
        total = store.count()
        by_path: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"chunks": set(), "values": [], "types": set()}
        )
        for chunk_id, path, value, num, flag, type_name in rows:
            group = by_path[path]
            group["chunks"].add(chunk_id)
            group["values"].append(
                value
                if type_name == "string"
                else num
                if type_name == "number"
                else flag
            )
            group["types"].add(type_name)
        attributes = []
        for path, group in sorted(by_path.items()):
            values = group["values"]
            type_name = (
                sorted(group["types"])[0] if len(group["types"]) == 1 else "mixed"
            )
            kind = "array" if path.endswith("[*]") else "scalar"
            counts = Counter(str(value) for value in values)
            top = [
                {"value": value, "count": count}
                for value, count in counts.most_common(10)
            ]
            distinct = list(dict.fromkeys(str(value) for value in values))
            attributes.append(
                (
                    path,
                    kind,
                    type_name,
                    len(group["chunks"]),
                    total,
                    len(distinct),
                    True,
                    "core" if path in CORE_PATHS else "projected",
                    json.dumps(operators_for(kind, type_name)),
                    json.dumps(top),
                    json.dumps(_shape(type_name, values)),
                    json.dumps(distinct[:5]),
                    json.dumps(_example(path, kind, values)),
                    generated,
                )
            )
        vocabulary = _vocabulary_rows(store, scheme, generated)
        with store.writing():
            store._con.execute("BEGIN TRANSACTION")
            try:
                store._con.execute(f"DELETE FROM {ATTRIBUTES_TABLE}")
                if attributes:
                    store._con.executemany(
                        f"INSERT INTO {ATTRIBUTES_TABLE} "
                        f"VALUES ({', '.join(['?'] * 14)})",
                        attributes,
                    )
                store._con.execute(f"DELETE FROM {VOCABULARY_TABLE}")
                if vocabulary:
                    store._con.executemany(
                        f"INSERT INTO {VOCABULARY_TABLE} "
                        f"VALUES ({', '.join(['?'] * 10)})",
                        vocabulary,
                    )
                store._con.execute(
                    "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
                    [STATS_KEY, STATS_VERSION],
                )
                store._con.execute(
                    "INSERT OR REPLACE INTO index_state VALUES (?, ?)",
                    [VOCABULARY_KEY, scheme.fingerprint() if scheme else ""],
                )
                store._con.execute("COMMIT")
            except BaseException:
                store._con.execute("ROLLBACK")
                raise
    except BaseException:
        store.write_state(f"{STATS_KEY}_stale", generated)
        raise


def _vocabulary_rows(store: Any, scheme: Any | None, generated: str) -> list[tuple]:
    if scheme is None:
        return []
    counts = dict(
        store._con.execute(
            "SELECT iri, count(*) FROM chunk_subjects GROUP BY iri"
        ).fetchall()
    )
    findings = [
        {"severity": "warning", "concept": item.concept, "message": item.message}
        for item in scheme.check()
    ]
    validation = json.dumps(findings)
    source = str(scheme.path)
    source_hash = scheme.fingerprint()
    rows = []
    for iri, concept in sorted(scheme.concepts.items()):
        label = concept.pref[0].text if concept.pref else ""
        rows.append(
            (
                iri,
                label,
                _level(iri, scheme, set()),
                json.dumps(sorted(concept.broader)),
                json.dumps(sorted(concept.narrower)),
                counts.get(iri, 0),
                validation,
                source,
                source_hash,
                generated,
            )
        )
    return rows


def _level(iri: str, scheme: Any, seen: set[str]) -> int:
    if iri in seen:
        return 1
    concept = scheme.concepts.get(iri)
    if concept is None or not concept.broader:
        return 1
    return 1 + max(
        _level(parent, scheme, seen | {iri})
        for parent in concept.broader
        if parent in scheme.concepts
    )
