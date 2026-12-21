"""Document clustering: group documents by embedding similarity.

The command writes two attributes on every chunk of a document: ``$.cluster``,
a stable id such as ``c-7f3a2b1e`` or ``noise``, and ``$.cluster_label``, the
top terms of its group. They are ordinary metadata, so ``find``, ``count``,
``stat`` and ``schema`` expose them with no new MCP tool.

The grouping is single-linkage agglomerative clustering cut at a cosine
distance threshold. DuckDB computes the document centroids and the distances of
the pairs below the threshold from the stored embeddings; Python only turns the
edge list into components, picks an exemplar and labels each group. There is no
dependency, no seed and no k: the same index and threshold give the same
groups.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from duckdb_vectors.attribute_stats import rebuild
from duckdb_vectors.store import VectorStore

CLUSTER_KEY = "cluster"
LABEL_KEY = "cluster_label"
NOISE = "noise"
DEFAULT_THRESHOLD = 0.25
DEFAULT_MIN_SIZE = 3
MAX_TERMS = 3
STATE_KEY = "clusters"
RECORD_VERSION = 1
STATE_CURRENT = "current"
STATE_INVALIDATED = "invalidated"
STATE_UNKNOWN = "unknown"
_TOKEN = re.compile(r"[a-z0-9]+")

# Document centroids and the pairs closer than the threshold, in one statement.
# The cast to FLOAT[dimensions] is required: array_cosine_distance accepts a
# fixed-size ARRAY, not the LIST that array_agg returns.
_EDGES = """
    WITH dims AS (
        SELECT locator, unnest(embedding) AS x,
               generate_subscripts(embedding, 1) AS i
        FROM chunks
    ), means AS (
        SELECT locator, i, avg(x) AS x FROM dims GROUP BY locator, i
    ), centroids AS (
        SELECT locator, array_agg(x ORDER BY i)::FLOAT[{dimensions}] AS centroid
        FROM means GROUP BY locator
    )
    SELECT a.locator, b.locator,
           array_cosine_distance(a.centroid, b.centroid) AS distance
    FROM centroids AS a
    JOIN centroids AS b ON a.locator < b.locator
    WHERE array_cosine_distance(a.centroid, b.centroid) <= ?
    ORDER BY distance, a.locator, b.locator
"""


class ClusteringError(ValueError):
    """The clustering cannot run; the message says why."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClusterGroup(_Strict):
    """One group of documents, as reported and stored."""

    id: str
    label: str
    medoid: str
    documents: int
    chunks: int


class ClusterReport(_Strict):
    """The outcome of one clustering run."""

    threshold: float
    min_size: int
    documents: int
    chunks: int
    clustered_documents: int
    noise_documents: int
    noise_chunks: int
    skipped: list[str] = Field(default_factory=list)
    clusters: list[ClusterGroup] = Field(default_factory=list)
    written: bool = False


class ClusterParameters(_Strict):
    """What one clustering run was asked for, and what it saw."""

    threshold: float
    min_size: int
    generated_at: str
    documents: int
    noise_documents: int


class ClusterState(_Strict):
    """The persisted state of the clustering of one database.

    One record lives under ``clusters`` in ``index_state``. ``unknown`` is the
    state of a record written before the record carried one, or of no record
    at all. ``assignments`` maps a document locator to the group id of the
    latest run and survives an invalidation, so a value can still be told from
    one set by hand; ``medoids`` names the representative document of each
    group, which the id alone cannot recover.
    """

    version: int = RECORD_VERSION
    state: str = STATE_UNKNOWN
    parameters: ClusterParameters | None = None
    invalidated_at: str | None = None
    assignments: dict[str, str] = Field(default_factory=dict)
    medoids: dict[str, str] = Field(default_factory=dict)


def _documents(con: Any) -> list[str]:
    rows = con.execute(
        "SELECT DISTINCT locator FROM chunks ORDER BY locator"
    ).fetchall()
    return [row[0] for row in rows]


def _chunk_counts(con: Any) -> dict[str, int]:
    rows = con.execute(
        "SELECT locator, count(*) FROM chunks GROUP BY locator"
    ).fetchall()
    return {locator: count for locator, count in rows}


def _texts(con: Any) -> dict[str, str]:
    rows = con.execute(
        "SELECT locator, string_agg(text, chr(10) ORDER BY position) "
        "FROM chunks GROUP BY locator"
    ).fetchall()
    return {locator: text for locator, text in rows}


def _chunk_ids(con: Any) -> list[tuple[str, str]]:
    rows = con.execute("SELECT chunk_id, locator FROM chunks").fetchall()
    return [(chunk_id, locator) for chunk_id, locator in rows]


def _stored_clusters(con: Any) -> dict[str, str | None]:
    rows = con.execute(
        "SELECT locator, any_value(json_extract_string(metadata, '$.cluster')) "
        "FROM chunks GROUP BY locator"
    ).fetchall()
    return {locator: value for locator, value in rows}


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat()


def parse_state(raw: str | None) -> ClusterState:
    """Read the ``clusters`` record; a missing, legacy or broken one is unknown.

    A record written before this feature carries ``threshold``, ``min_size``,
    ``generated_at`` and ``assignments`` at the top level: its parameters are
    recovered, and its state stays ``unknown`` because an index may have run
    since it was written.
    """
    if not raw:
        return ClusterState()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return ClusterState()
    if not isinstance(data, dict):
        return ClusterState()
    assignments = data.get("assignments")
    assignments = (
        {str(key): str(value) for key, value in assignments.items()}
        if isinstance(assignments, dict)
        else {}
    )
    state = data.get("state")
    if state not in (STATE_CURRENT, STATE_INVALIDATED):
        state = STATE_UNKNOWN
    raw_parameters = data.get("parameters")
    if not isinstance(raw_parameters, dict) and "threshold" in data:
        raw_parameters = {
            "threshold": data.get("threshold"),
            "min_size": data.get("min_size"),
            "generated_at": data.get("generated_at") or "",
            "documents": len(assignments),
            "noise_documents": sum(
                1 for value in assignments.values() if value == NOISE
            ),
        }
    parameters = None
    if isinstance(raw_parameters, dict):
        try:
            parameters = ClusterParameters(**raw_parameters)
        except (ValidationError, TypeError):
            parameters = None
    try:
        version = int(data.get("version") or 0)
    except (TypeError, ValueError):
        version = 0
    medoids = data.get("medoids")
    invalidated_at = data.get("invalidated_at")
    return ClusterState(
        version=version,
        state=state,
        parameters=parameters,
        invalidated_at=invalidated_at if isinstance(invalidated_at, str) else None,
        assignments=assignments,
        medoids=(
            {str(key): str(value) for key, value in medoids.items()}
            if isinstance(medoids, dict)
            else {}
        ),
    )


def state_of(store: VectorStore) -> ClusterState:
    """The clustering state of ``store``, unknown when nothing is recorded."""
    return parse_state(store.read_state(STATE_KEY))


def _write_state(store: VectorStore, state: ClusterState) -> None:
    store.write_state(STATE_KEY, state.model_dump_json())


def group_rows(
    con: Any,
    prefix: str = "",
    limit: int | None = None,
    cluster: str | None = None,
) -> list[dict[str, Any]]:
    """The groups of ``kb_clusters``, noise excluded, largest first.

    ``prefix`` filters the group id, ``cluster`` selects one exact id, and
    ``limit`` bounds the rows (one more than asked is fetched when a limit is
    given, so the caller can tell a truncated answer).
    """
    sql = (
        "SELECT cluster, label, documents, chunks FROM kb_clusters "
        "WHERE cluster <> ? AND starts_with(cluster, ?) "
    )
    parameters: list[Any] = [NOISE, prefix]
    if cluster is not None:
        sql += "AND cluster = ? "
        parameters.append(cluster)
    sql += "ORDER BY documents DESC, cluster"
    if limit is not None:
        sql += " LIMIT ?"
        parameters.append(limit + 1)
    rows = con.execute(sql, parameters).fetchall()
    return [
        {
            "id": cluster_id,
            "label": label or "",
            "documents": documents,
            "chunks": chunks,
        }
        for cluster_id, label, documents, chunks in rows
    ]


def has_groups(con: Any) -> bool:
    """Whether ``kb_clusters`` holds at least one group besides noise."""
    row = con.execute(
        "SELECT 1 FROM kb_clusters WHERE cluster <> ? LIMIT 1", [NOISE]
    ).fetchone()
    return row is not None


def _components(
    locators: list[str], edges: list[tuple[str, str, float]]
) -> list[list[str]]:
    """The connected components of the threshold graph, singletons included."""
    parent = {locator: locator for locator in locators}

    def find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for left, right, _ in edges:
        root_left, root_right = find(left), find(right)
        if root_left == root_right:
            continue
        low, high = sorted((root_left, root_right))
        parent[high] = low

    groups: dict[str, list[str]] = defaultdict(list)
    for locator in sorted(locators):
        groups[find(locator)].append(locator)
    return sorted(groups.values(), key=lambda group: (-len(group), group[0]))


def _medoid(members: list[str], edges: list[tuple[str, str, float]]) -> str:
    """The member most similar to its group: highest sum of ``1 - distance``.

    An exemplar names the group in a stable way while its edges do not change,
    and a singleton is its own exemplar. Ties go to the smallest path.
    """
    if len(members) == 1:
        return members[0]
    inside = set(members)
    weight: dict[str, float] = defaultdict(float)
    for left, right, distance in edges:
        if left in inside and right in inside:
            weight[left] += 1.0 - distance
            weight[right] += 1.0 - distance
    return min(members, key=lambda member: (-weight[member], member))


def _cluster_id(medoid: str) -> str:
    digest = hashlib.sha256(medoid.encode("utf-8")).hexdigest()
    return f"c-{digest[:8]}"


def _tokens(text: str) -> list[str]:
    return [token for token in _TOKEN.findall(text.lower()) if len(token) > 1]


def _labels(
    groups: list[list[str]],
    tokens: dict[str, list[str]],
    total: int,
) -> list[str]:
    """The top TF-IDF terms of each group, in the order of the groups."""
    frequency: Counter[str] = Counter()
    for values in tokens.values():
        frequency.update(set(values))
    labels = []
    for group in groups:
        counts: Counter[str] = Counter()
        for member in group:
            counts.update(tokens[member])
        scored = sorted(
            counts,
            key=lambda term: (
                -(counts[term] * (math.log((1 + total) / (1 + frequency[term])) + 1.0)),
                term,
            ),
        )
        labels.append(", ".join(scored[:MAX_TERMS]))
    return labels


def run(
    store: VectorStore,
    threshold: float = DEFAULT_THRESHOLD,
    min_size: int = DEFAULT_MIN_SIZE,
    force: bool = False,
    dry_run: bool = False,
    scheme: Any | None = None,
) -> ClusterReport:
    """Group documents, write the cluster attributes, refresh the statistics.

    A document whose ``$.cluster`` differs from the one this command wrote last
    time is treated as set by a person, skipped and listed, unless ``force``.
    With ``dry_run`` nothing is written, not even the run state.
    """
    if not 0.0 <= threshold <= 2.0:
        raise ClusteringError(
            f"threshold {threshold} is outside [0, 2]: it is a cosine distance"
        )
    if min_size < 1:
        raise ClusteringError(f"min-size {min_size} must be at least 1")
    con = store._con
    locators = _documents(con)
    counts = _chunk_counts(con)
    report = ClusterReport(
        threshold=threshold,
        min_size=min_size,
        documents=len(locators),
        chunks=sum(counts.values()),
        clustered_documents=0,
        noise_documents=0,
        noise_chunks=0,
    )
    if not locators:
        return report

    stored = _stored_clusters(con)
    previous = state_of(store).assignments
    skipped = {
        locator
        for locator in locators
        if not force
        and stored.get(locator) is not None
        and stored[locator] != previous.get(locator)
    }
    report.skipped = sorted(skipped)
    active = [locator for locator in locators if locator not in skipped]

    edges = con.execute(
        _EDGES.format(dimensions=int(store.dimensions)), [threshold]
    ).fetchall()
    groups = _components(active, edges)

    texts = _texts(con)
    tokens = {locator: _tokens(text) for locator, text in texts.items()}
    big = [group for group in groups if len(group) >= min_size]
    labels = iter(_labels(big, tokens, len(active)))
    assignments: dict[str, tuple[str, str | None]] = {}
    for group in groups:
        if len(group) < min_size:
            for locator in group:
                assignments[locator] = (NOISE, None)
                report.noise_documents += 1
                report.noise_chunks += counts[locator]
            continue
        medoid = _medoid(group, edges)
        group_id = _cluster_id(medoid)
        label = next(labels) or group_id
        report.clusters.append(
            ClusterGroup(
                id=group_id,
                label=label,
                medoid=medoid,
                documents=len(group),
                chunks=sum(counts[locator] for locator in group),
            )
        )
        report.clustered_documents += len(group)
        for locator in group:
            assignments[locator] = (group_id, label)

    report.clusters.sort(key=lambda cluster: (-cluster.documents, cluster.id))

    if dry_run:
        return report

    updates = {
        chunk_id: {
            CLUSTER_KEY: assignments[locator][0],
            LABEL_KEY: assignments[locator][1],
        }
        for chunk_id, locator in _chunk_ids(con)
        if locator in assignments and locator not in skipped
    }
    store.merge_metadata(updates)
    rebuild(store, scheme)
    _write_state(
        store,
        ClusterState(
            state=STATE_CURRENT,
            parameters=ClusterParameters(
                threshold=threshold,
                min_size=min_size,
                generated_at=_now(),
                documents=report.documents,
                noise_documents=report.noise_documents,
            ),
            assignments={
                locator: value[0]
                for locator, value in sorted(assignments.items())
                if locator not in skipped
            },
            medoids={group.id: group.medoid for group in report.clusters},
        ),
    )
    report.written = True
    return report


def invalidate(
    store: VectorStore, scheme: Any | None = None, refresh: bool = True
) -> list[str]:
    """Drop the derived cluster values after an index; return the pinned ones.

    A value is derived when it equals the assignment the latest run recorded
    for its document. A value that differs, or every value when no run is
    recorded, is kept: it was set by a person, in front matter, or by an older
    release whose record cannot be told apart. The state record becomes
    ``invalidated``, keeps its parameters, assignments and medoids, and the
    attribute statistics are rebuilt unless ``refresh`` is false, for a caller
    that rebuilds them itself. Calling it again changes nothing.
    """
    record = state_of(store)
    rows = store._con.execute(
        "SELECT chunk_id, locator, json_extract_string(metadata, '$.cluster') "
        "FROM chunks "
        "WHERE json_extract_string(metadata, '$.cluster') IS NOT NULL"
    ).fetchall()
    derived = [
        chunk_id
        for chunk_id, locator, value in rows
        if value == record.assignments.get(locator)
    ]
    pinned = sorted(
        {
            value
            for _, locator, value in rows
            if value != record.assignments.get(locator)
        }
    )
    if derived:
        store.merge_metadata(
            {chunk_id: {CLUSTER_KEY: None, LABEL_KEY: None} for chunk_id in derived}
        )
    if record.state == STATE_CURRENT or derived:
        _write_state(
            store,
            record.model_copy(
                update={
                    "version": RECORD_VERSION,
                    "state": STATE_INVALIDATED,
                    "invalidated_at": record.invalidated_at or _now(),
                }
            ),
        )
    if derived and refresh:
        rebuild(store, scheme)
    return pinned
