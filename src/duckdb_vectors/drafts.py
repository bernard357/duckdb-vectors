"""Named drafts of groups, saved in the database.

A draft holds the groups of :mod:`duckdb_vectors.grouping` for one part of the
knowledge base, until somebody deletes it or makes it again. It changes no
document and no chunk. Other tools select the members of a group with the
filter ``cluster_group`` and an id such as ``categories/3``.

The text of the scope is hashed when the draft is made. A draft is outdated
when the hash is no longer the same, which a label alone does not cause.

:func:`cluster_documents` and :func:`describe_clusters` are the public surface.
They mirror the MCP tools of the same names: the same arguments, defaults and
reasons of errors, and ``model_dump()`` of an answer is what the tool returns. The
other functions take a connection, and both surfaces share them.
"""

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, Literal, overload

import duckdb
import numpy as np
from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

from duckdb_vectors.catalog import (
    CatalogError,
    _has_table,
    _where,
    require_index,
    utc_text,
)
from duckdb_vectors.filters import FilterError, closest, section_key
from duckdb_vectors.grouping import (
    KINDS,
    MAX_CHUNKS,
    MAX_REVISION_DOCUMENTS,
    Grouping,
    GroupingError,
    Kind,
    Passage,
    group_passages,
)
from duckdb_vectors.store import VectorStore

DEFAULT_SHOWN = 10
MAX_SHOWN = 20
NAME_TO_DELETE = "give the name of the draft to delete"
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_NAME_CHARACTERS = 50
_PASSAGE_CHARACTERS = 120
# A section path is long, and the passages of a facet already locate it.
_CENTRAL_MEMBERS = {"categories": 3, "facets": 1, "revisions": 3}
_LABELS = 4
_LABEL_PATHS = {
    "topics": ("$.topics", "$.topics[*]"),
    "concepts": ("$.skos.subject", "$.skos.subject[*]"),
}
_SCHEMA = """
    CREATE TABLE IF NOT EXISTS cluster_drafts (
        name VARCHAR PRIMARY KEY,
        kind VARCHAR NOT NULL,
        created_at TIMESTAMP NOT NULL,
        request JSON NOT NULL,
        fingerprint VARCHAR NOT NULL,
        evidence JSON NOT NULL
    );
    CREATE TABLE IF NOT EXISTS cluster_members (
        draft VARCHAR NOT NULL,
        number INTEGER NOT NULL,
        locator VARCHAR NOT NULL,
        section VARCHAR,
        rank INTEGER NOT NULL
    );
"""


class Draft(BaseModel):
    """The groups found for one request, saved or not."""

    name: str
    kind: Kind
    filters: dict[str, Any] | None = None
    groups: int | None = None
    fingerprint: str
    grouping: Grouping


State = Literal["current", "outdated"]


class _Answer(BaseModel):
    """An answer of both surfaces: a field that does not apply is left out."""

    # No return type: it would replace the fields in the JSON schema.
    @model_serializer(mode="wrap")
    def _only_what_applies(self, handler: SerializerFunctionWrapHandler):
        return {
            name: value for name, value in handler(self).items() if value is not None
        }


class ClusterSummary(_Answer):
    """One group of a :class:`ClusterDraft`. ``sections`` is for facets only."""

    id: str
    documents: int
    sections: int | None = None
    terms: list[str]


class ClusterDraft(_Answer):
    """The groups that were found, saved under ``name`` or not."""

    saved: bool
    replaced: bool | None = None
    name: str
    kind: Kind
    members: int
    ungrouped: int
    groups: list[ClusterSummary]


class ClusterDeletion(_Answer):
    """The draft that was deleted, or would be without ``dry_run``."""

    name: str
    deleted: bool


class ClusterPassage(_Answer):
    """The start of a typical passage of a group."""

    chunk_id: str
    text: str


class ClusterEvidence(ClusterSummary):
    """What tells the subject of a group, to name it.

    ``topics`` and ``concepts`` are those that the members have now, with the
    share of the members that have them.
    """

    headings: list[str]
    passages: list[ClusterPassage]
    topics: dict[str, float]
    concepts: dict[str, float]
    members: list[str]


class _Header(_Answer):
    name: str
    kind: Kind
    created_at: str
    state: State


class ClusterDescription(_Header):
    """The evidence about the groups of a draft; ``more`` were not asked."""

    request: dict[str, Any]
    ungrouped: int
    groups: list[ClusterEvidence]
    more: int


class SavedDraft(_Header):
    """One line of the list of drafts, with its number of groups."""

    groups: int


class ClusterDrafts(_Answer):
    """The saved drafts, the latest first."""

    drafts: list[SavedDraft]


def _check_name(name: str) -> None:
    if not _NAME.fullmatch(name) or len(name) > _NAME_CHARACTERS:
        raise CatalogError(
            f"invalid name {name!r}: use small letters, digits and dashes, "
            f"at most {_NAME_CHARACTERS} characters"
        )


def _fingerprint(con: duckdb.DuckDBPyConnection, where: str) -> str:
    """A hash of the text of the scope, and of where it stands."""
    row = con.execute(
        "SELECT md5(string_agg(md5(concat_ws(chr(31), c.locator, "
        f"{section_key('c')}, c.text)), '' ORDER BY c.locator, c.position, "
        f"c.chunk_id)) FROM (SELECT * FROM chunks{where}) AS c"
    ).fetchone()
    return str(row[0]) if row else ""


def _own_groups(filters: Mapping[str, Any] | None) -> Iterator[str]:
    """The group ids that ``filters`` names."""
    condition = (filters or {}).get("cluster_group", {})
    values = condition.values() if isinstance(condition, Mapping) else [condition]
    for value in values:
        yield from value if isinstance(value, list) else [str(value)]


def make(
    con: duckdb.DuckDBPyConnection,
    kind: Kind,
    filters: Mapping[str, Any] | None = None,
    groups: int | None = None,
    name: str | None = None,
) -> Draft:
    """Group the documents that match ``filters``, without saving anything.

    Raises:
        CatalogError: an invalid request, or a scope that is empty or too large.
        FilterError: an invalid filter.
    """
    if kind not in KINDS:
        raise CatalogError(f"unknown kind {kind!r}; valid kinds: {', '.join(KINDS)}")
    name = name or kind
    _check_name(name)
    if any(str(group).startswith(f"{name}/") for group in _own_groups(filters)):
        raise CatalogError(
            f"the filter uses a group of the draft {name!r}, which this request "
            "would replace: give another name"
        )
    where = _where(con, filters, "document")
    counted = con.execute(
        f"SELECT count(*), count(DISTINCT locator) FROM chunks{where}"
    ).fetchone()
    chunks, documents = counted or (0, 0)
    if not chunks:
        raise CatalogError("no document matches the filters")
    size, limit, unit = chunks, MAX_CHUNKS, "chunks"
    if kind == "revisions" and documents > MAX_REVISION_DOCUMENTS:
        size, limit, unit = documents, MAX_REVISION_DOCUMENTS, "documents"
    if size > limit:
        raise CatalogError(
            f"{size} {unit} to group, above the limit of {limit}: "
            "select fewer documents with filters"
        )
    fingerprint = _fingerprint(con, where)
    columns = con.execute(
        f"SELECT c.chunk_id, c.locator, {section_key('c')} AS section, "
        f"coalesce(c.title, '') AS title, c.text, c.embedding "
        f"FROM (SELECT * FROM chunks{where}) AS c "
        "ORDER BY c.locator, c.position, c.chunk_id"
    ).fetchnumpy()
    names = ("chunk_id", "locator", "section", "title", "text")
    passages = [
        Passage(**dict(zip(names, row, strict=True)))
        for row in zip(*(columns[name].tolist() for name in names), strict=True)
    ]
    try:
        grouping = group_passages(
            passages, np.stack(list(columns["embedding"])), kind, groups
        )
    except GroupingError as error:
        raise CatalogError(str(error)) from error
    return Draft(
        name=name,
        kind=kind,
        filters=dict(filters) if filters is not None else None,
        groups=groups,
        fingerprint=fingerprint,
        grouping=grouping,
    )


def summary(draft: Draft, saved: bool, replaced: bool | None = None) -> ClusterDraft:
    """What a request to group answers."""
    found = draft.grouping
    members = sum(len(group.members) for group in found.groups)
    return ClusterDraft(
        saved=saved,
        replaced=replaced,
        name=draft.name,
        kind=draft.kind,
        members=members + len(found.ungrouped),
        ungrouped=len(found.ungrouped),
        groups=[
            ClusterSummary(
                id=f"{draft.name}/{number}",
                documents=group.documents,
                sections=len(group.members) if draft.kind == "facets" else None,
                terms=group.terms,
            )
            for number, group in enumerate(found.groups, start=1)
        ],
    )


def save(con: duckdb.DuckDBPyConnection, draft: Draft) -> bool:
    """Save ``draft`` on a writable connection; tells if it replaced another."""
    con.execute(_SCHEMA)
    whole = draft.kind != "facets"
    numbered = [(0, draft.grouping.ungrouped)] + [
        (number, group.members)
        for number, group in enumerate(draft.grouping.groups, start=1)
    ]
    rows = [
        (draft.name, number, locator, None if whole else section, rank)
        for number, members in numbered
        for rank, (locator, section) in enumerate(members, start=1)
    ]
    evidence = [
        group.model_dump(include={"terms", "headings", "passages"})
        for group in draft.grouping.groups
    ]
    con.execute("BEGIN TRANSACTION")
    try:
        replaced = _remove(con, draft.name)
        con.execute(
            "INSERT INTO cluster_drafts VALUES (?, ?, ?, ?, ?, ?)",
            [
                draft.name,
                draft.kind,
                datetime.now(UTC).replace(tzinfo=None),
                json.dumps({"filters": draft.filters, "groups": draft.groups}),
                draft.fingerprint,
                json.dumps(evidence),
            ],
        )
        con.execute(
            "INSERT INTO cluster_members SELECT unnest($1::VARCHAR[]), "
            "unnest($2::INTEGER[]), unnest($3::VARCHAR[]), unnest($4::VARCHAR[]), "
            "unnest($5::INTEGER[])",
            [list(column) for column in zip(*rows, strict=True)],
        )
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return replaced


def _remove(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    con.execute("DELETE FROM cluster_members WHERE draft = ?", [name])
    found = con.execute(
        "DELETE FROM cluster_drafts WHERE name = ? RETURNING name", [name]
    ).fetchall()
    return bool(found)


def delete_draft(con: duckdb.DuckDBPyConnection, name: str) -> None:
    """Delete the draft ``name`` on a writable connection.

    Raises:
        CatalogError: there is no draft with this name.
    """
    _stored(con, name)
    con.execute("BEGIN TRANSACTION")
    try:
        _remove(con, name)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def _rows(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    """The saved drafts by name, the latest first."""
    if not _has_table(con, "cluster_drafts"):
        return {}
    rows = con.execute(
        "SELECT name, kind, created_at, request, fingerprint, evidence "
        "FROM cluster_drafts ORDER BY created_at DESC, name"
    ).fetchall()
    return {
        name: {
            "kind": kind,
            "created_at": utc_text(created_at),
            "request": json.loads(request),
            "fingerprint": fingerprint,
            "evidence": json.loads(evidence),
        }
        for name, kind, created_at, request, fingerprint, evidence in rows
    }


def _stored(con: duckdb.DuckDBPyConnection, name: str) -> dict[str, Any]:
    """The saved draft ``name``.

    Raises:
        CatalogError: there is no draft with this name.
    """
    rows = _rows(con)
    if name not in rows:
        raise CatalogError(
            f"unknown draft {name!r}; saved drafts: {closest(name, rows)}"
            if rows
            else "there is no draft yet: call cluster_documents first"
        )
    return rows[name]


def _state(con: duckdb.DuckDBPyConnection, row: Mapping[str, Any]) -> State:
    """``current``, or ``outdated`` when the text of the scope changed."""
    try:
        where = _where(con, row["request"]["filters"], "document")
    except FilterError:
        return "outdated"
    same = _fingerprint(con, where) == row["fingerprint"]
    return "current" if same else "outdated"


def _header(
    con: duckdb.DuckDBPyConnection, name: str, row: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "name": name,
        "kind": row["kind"],
        "created_at": row["created_at"],
        "state": _state(con, row),
    }


def listing(con: duckdb.DuckDBPyConnection) -> ClusterDrafts:
    """The saved drafts, the latest first."""
    return ClusterDrafts(
        drafts=[
            SavedDraft(**_header(con, name, row), groups=len(row["evidence"]))
            for name, row in _rows(con).items()
        ]
    )


def _numbers(name: str, groups: Iterable[str | int] | None, count: int) -> list[int]:
    """The numbers of the requested groups, or of the largest ones."""
    if groups is None:
        return list(range(1, min(count, DEFAULT_SHOWN) + 1))
    numbers = []
    for group in groups:
        text = str(group).removeprefix(f"{name}/")
        if not text.isdecimal() or not 1 <= int(text) <= count:
            raise CatalogError(
                f"unknown group {group!r}; {name!r} has the groups "
                f"{name}/1 to {name}/{count}"
                if count
                else f"{name!r} has no group"
            )
        numbers.append(int(text))
    return list(dict.fromkeys(numbers))


def _labels(
    con: duckdb.DuckDBPyConnection, name: str, numbers: list[int], sizes: dict[int, int]
) -> dict[int, dict[str, dict[str, float]]]:
    """The topics and concepts that the members have now, with their share."""
    found: dict[int, dict[str, dict[str, float]]] = {
        number: {key: {} for key in _LABEL_PATHS} for number in numbers
    }
    for key, paths in _LABEL_PATHS.items():
        rows = con.execute(
            f"""
            SELECT m.number, a.value, count(DISTINCT m.rank) AS members
            FROM cluster_members AS m
            JOIN chunks AS c ON c.locator = m.locator
             AND (m.section IS NULL OR m.section = {section_key("c")})
            JOIN chunk_attributes AS a USING (chunk_id)
            WHERE m.draft = ? AND m.number IN (SELECT unnest(?))
              AND a.path IN (SELECT unnest(?)) AND a.value <> ''
            GROUP BY m.number, a.value
            QUALIFY row_number() OVER (
                PARTITION BY m.number ORDER BY members DESC, a.value) <= ?
            ORDER BY m.number, members DESC, a.value
            """,
            [name, numbers, list(paths), _LABELS],
        ).fetchall()
        for number, value, members in rows:
            found[number][key][value] = round(members / sizes[number], 2)
    return found


def _cut(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= _PASSAGE_CHARACTERS:
        return text
    return text[: _PASSAGE_CHARACTERS - 1] + "…"


def describe(
    con: duckdb.DuckDBPyConnection,
    name: str,
    groups: Iterable[str | int] | None = None,
) -> ClusterDescription:
    """The evidence about the groups of a draft, the ten largest by default.

    Raises:
        CatalogError: an unknown draft or group.
    """
    row = _stored(con, name)
    evidence = row["evidence"]
    numbers = _numbers(name, groups, len(evidence))
    counted = con.execute(
        "SELECT number, count(*), count(DISTINCT locator) FROM cluster_members "
        "WHERE draft = ? GROUP BY number",
        [name],
    ).fetchall()
    members = {number: count for number, count, _ in counted}
    documents = {number: count for number, _, count in counted}
    labels = _labels(con, name, numbers, members)
    central: dict[int, list[str]] = {number: [] for number in numbers}
    for number, locator, section in con.execute(
        "SELECT number, locator, section FROM cluster_members WHERE draft = ? "
        "AND rank <= ? ORDER BY number, rank",
        [name, _CENTRAL_MEMBERS[row["kind"]]],
    ).fetchall():
        if number in central:
            central[number].append(f"{locator}#{section}" if section else locator)
    wanted = [chunk for number in numbers for chunk in evidence[number - 1]["passages"]]
    texts = {
        chunk_id: text
        for chunk_id, text in con.execute(
            "SELECT chunk_id, text FROM chunks WHERE chunk_id IN (SELECT unnest(?))",
            [wanted],
        ).fetchall()
    }
    described = []
    for number in numbers:
        held = evidence[number - 1]
        described.append(
            ClusterEvidence(
                id=f"{name}/{number}",
                documents=documents[number],
                sections=members[number] if row["kind"] == "facets" else None,
                terms=held["terms"],
                headings=held["headings"],
                passages=[
                    ClusterPassage(chunk_id=chunk_id, text=_cut(texts[chunk_id]))
                    for chunk_id in held["passages"]
                    if chunk_id in texts
                ],
                topics=labels[number]["topics"],
                concepts=labels[number]["concepts"],
                members=central[number],
            )
        )
    return ClusterDescription(
        **_header(con, name, row),
        request={k: v for k, v in row["request"].items() if v is not None},
        ungrouped=members.get(0, 0),
        groups=described,
        more=len(evidence) - len(numbers),
    )


@overload
def cluster_documents(
    store: VectorStore,
    kind: Kind = "categories",
    filters: Mapping[str, Any] | None = None,
    groups: int | None = None,
    name: str | None = None,
    dry_run: bool = False,
    delete: Literal[False] = False,
) -> ClusterDraft: ...


@overload
def cluster_documents(
    store: VectorStore,
    kind: Kind = "categories",
    filters: Mapping[str, Any] | None = None,
    groups: int | None = None,
    name: str | None = None,
    dry_run: bool = False,
    *,
    delete: Literal[True],
) -> ClusterDeletion: ...


@overload
def cluster_documents(
    store: VectorStore,
    kind: Kind = "categories",
    filters: Mapping[str, Any] | None = None,
    groups: int | None = None,
    name: str | None = None,
    dry_run: bool = False,
    delete: bool = False,
) -> ClusterDraft | ClusterDeletion: ...


def cluster_documents(
    store: VectorStore,
    kind: Kind = "categories",
    filters: Mapping[str, Any] | None = None,
    groups: int | None = None,
    name: str | None = None,
    dry_run: bool = False,
    delete: bool = False,
) -> ClusterDraft | ClusterDeletion:
    """Group similar documents into a named draft, as the MCP tool does.

    The draft changes no document. Read it with :func:`describe_clusters`, and
    select a group in any filter with ``{"cluster_group": {"eq": id}}``, where
    number 0 is for the members in no group. ``filters`` has the syntax of the MCP
    tools, built-in fields included. ``name`` is ``kind`` by default, and a draft
    of the same name is replaced. With ``delete``, the draft ``name`` is deleted
    instead.

    Raises:
        CatalogError: an invalid request, an empty index, an unknown draft, or
            a scope that is empty or too large.
        FilterError: an invalid filter.
        ReadOnlyDatabaseError: the file cannot be written, without ``dry_run``.
    """
    if delete:
        if name is None:
            raise CatalogError(NAME_TO_DELETE)
        if dry_run:
            require_index(store._con)
            _stored(store._con, name)
        else:
            with store.writing():
                delete_draft(store._con, name)
        return ClusterDeletion(name=name, deleted=not dry_run)
    if not dry_run:
        store.require_writable()
    require_index(store._con)
    draft = make(store._con, kind, filters, groups, name)
    if dry_run:
        return summary(draft, saved=False)
    with store.writing():
        replaced = save(store._con, draft)
    return summary(draft, saved=True, replaced=replaced)


@overload
def describe_clusters(
    store: VectorStore, name: None = None, groups: Iterable[str | int] | None = None
) -> ClusterDrafts: ...


@overload
def describe_clusters(
    store: VectorStore, name: str, groups: Iterable[str | int] | None = None
) -> ClusterDescription: ...


def describe_clusters(
    store: VectorStore,
    name: str | None = None,
    groups: Iterable[str | int] | None = None,
) -> ClusterDrafts | ClusterDescription:
    """Learn what each group of a draft is about, as the MCP tool does.

    Without ``name``: the saved drafts. With it, the evidence about ``groups``,
    or about the ten largest groups.

    Raises:
        CatalogError: an empty index, or an unknown draft or group.
    """
    require_index(store._con)
    if name is None:
        return listing(store._con)
    return describe(store._con, name, groups)
