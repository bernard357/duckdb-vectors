"""Read-only queries over a knowledge base, for the MCP data surface.

The functions take an open connection and return plain data; the server keeps
the tools, with their arguments and descriptions. Every figure is computed from
the chunks, their attributes and the graph tables at the time of the call, so
it follows the filter of the caller.
"""

import base64
import datetime
import hashlib
import json
import re
from collections import deque
from collections.abc import Container, Iterable, Iterator, Mapping
from contextlib import contextmanager
from itertools import chain, groupby
from typing import Any, Literal

import duckdb

from duckdb_vectors import locator as locators
from duckdb_vectors import provenance
from duckdb_vectors.attribute_stats import (
    ATTRIBUTES_TABLE,
    STATS_KEY,
    VOCABULARY_TABLE,
    operators_for,
)
from duckdb_vectors.excerpts import excerpts_of_chunks
from duckdb_vectors.filters import FIELDS, FilterError, closest, compile_filters
from duckdb_vectors.fragments import chunk_ordinals, fragment_of, locator_slugs
from duckdb_vectors.skos import Scheme
from duckdb_vectors.store import GRAPH_PREFIXES_KEY
from duckdb_vectors.views import PROJECTION_KEY

DocumentOrder = Literal["locator", "title", "indexed_at"]
_DOCUMENT_ORDERS: dict[str, str] = {
    "locator": "locator",
    "title": "lower(title), locator",
    "indexed_at": "indexed_at DESC NULLS LAST, locator",
}
ChunkOrder = Literal["reading", "indexed_at"]
_CHUNK_ORDERS: dict[str, str] = {
    "reading": "locator, position, chunk_id",
    "indexed_at": "indexed_at DESC NULLS LAST, locator, position, chunk_id",
}
_CURSOR_VERSION = 3
_OVERVIEW_ITEMS = 10
_TITLE_CHARACTERS = 60
_ATTRIBUTES_PER_PAGE = 100
# A longer value is a text to read, not a category to choose from.
_CATEGORY_CHARACTERS = 100
_VALUE_CHARACTERS = 200
_VALUES_PER_ATTRIBUTE = 20
# Per document, and shared between the documents of one answer.
_OUTLINE_SECTIONS = 100
_FINDINGS = 20
_OUTLINE_SECTIONS_IN_ALL = 400
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class CatalogError(ValueError):
    """A request that cannot be answered, with a message for the agent."""


class EmptyIndexError(CatalogError):
    """Nothing was indexed yet."""

    def __init__(self) -> None:
        super().__init__("there is no index yet: no document was indexed")


def utc_text(stamp: datetime.datetime | None) -> str | None:
    """A stored time, which is in UTC without saying so, in ISO 8601."""
    return None if stamp is None else f"{stamp.isoformat()}Z"


def _has_table(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [name]
    ).fetchone()
    return bool(row and row[0])


def read_state(con: duckdb.DuckDBPyConnection, key: str) -> str | None:
    """The value of ``key`` in ``index_state``, or ``None``."""
    if not _has_table(con, "index_state"):
        return None
    row = con.execute("SELECT value FROM index_state WHERE key = ?", [key]).fetchone()
    return row[0] if row else None


def require_index(con: duckdb.DuckDBPyConnection) -> None:
    """Refuse a database that holds no chunk.

    Raises:
        EmptyIndexError: nothing was indexed.
    """
    if _has_table(con, "chunks"):
        if con.execute("SELECT 1 FROM chunks LIMIT 1").fetchone():
            return
    raise EmptyIndexError


def concept_iris(con: duckdb.DuckDBPyConnection) -> dict[str, str] | None:
    """Map each concept id, as chunks store it, to its IRI.

    ``None`` when the index has no scheme, or when an earlier release wrote it:
    the prefixes of the scheme come with the next indexing.
    """
    prefixes = read_state(con, GRAPH_PREFIXES_KEY)
    if prefixes is None or not _has_table(con, "concepts"):
        return None
    scheme = Scheme(path="", prefixes=json.loads(prefixes))
    rows = con.execute("SELECT iri FROM concepts ORDER BY iri").fetchall()
    return {scheme.compact(iri): iri for (iri,) in rows}


def count_active_notes(con: duckdb.DuckDBPyConnection, prefix: str) -> int:
    """The active notes of the memory whose locators start with ``prefix``."""
    row = con.execute(
        "SELECT count(*) FROM chunks WHERE starts_with(locator, ?) "
        "AND json_extract_string(metadata, '$.memory.status') = 'active'",
        [prefix],
    ).fetchone()
    return row[0] if row else 0


def has_drafts(con: duckdb.DuckDBPyConnection) -> bool:
    """Whether the file has the tables of the drafts, with groups of chunks.

    An earlier release wrote groups of documents, without the chunks.
    """
    row = con.execute(
        "SELECT count(*) FROM duckdb_columns() WHERE table_name = 'cluster_members' "
        "AND column_name = 'chunk_id' AND database_name = current_database()"
    ).fetchone()
    return bool(row and row[0])


def group_ids(con: duckdb.DuckDBPyConnection) -> set[str]:
    """The groups of the saved drafts, as ``cluster_group`` names them."""
    if not has_drafts(con):
        return set()
    rows = con.execute("SELECT DISTINCT draft, number FROM cluster_members")
    return {f"{draft}/{number}" for draft, number in rows.fetchall()}


def _largest(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    """The values of ``sql`` (value, locator) found in the most documents."""
    rows = con.execute(
        f"SELECT value, count(DISTINCT locator) AS documents FROM ({sql}) "
        "GROUP BY value ORDER BY documents DESC, value LIMIT ?",
        [_OVERVIEW_ITEMS],
    ).fetchall()
    return [{"value": value, "documents": documents} for value, documents in rows]


def _sample_titles(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Titles of documents spread over the index, the same at each call."""
    rows = con.execute(
        """
        SELECT picked.locator, any_value(a.value)
        FROM (SELECT DISTINCT locator FROM chunks ORDER BY md5(locator), locator
              LIMIT ?) AS picked
        JOIN chunks AS c USING (locator)
        LEFT JOIN chunk_attributes AS a
          ON a.chunk_id = c.chunk_id AND a.path = '$.document.title'
        GROUP BY picked.locator ORDER BY picked.locator
        """,
        [_OVERVIEW_ITEMS],
    ).fetchall()
    titles = [title or locators.local_path(name).split("/")[-1] for name, title in rows]
    return [
        title
        if len(title) <= _TITLE_CHARACTERS
        else title[: _TITLE_CHARACTERS - 1] + "…"
        for title in titles
    ]


def overview(con: duckdb.DuckDBPyConnection | None) -> dict[str, Any]:
    """What the index covers, in a size that does not grow with it.

    ``con`` is ``None`` when the database does not exist yet.
    """
    answer: dict[str, Any] = {
        "documents": 0,
        "chunks": 0,
        "indexed_at": None,
        "folders": [],
        "topics": [],
        "sample_titles": [],
        "attributes": 0,
        "concepts": 0,
        "embedding": None,
        "prefix_fields": [],
        "suffix_fields": [],
        "cluster_drafts": [],
    }
    if con is None or not _has_table(con, "chunks"):
        return answer
    row = con.execute(
        "SELECT count(DISTINCT locator), count(*), max(stamped_at) FROM chunks"
    ).fetchone()
    if row and row[1]:
        answer |= {
            "documents": row[0],
            "chunks": row[1],
            "indexed_at": utc_text(row[2]),
            "sample_titles": _sample_titles(con),
        }
    # A folder is written as the start of a locator, to use it as a prefix.
    answer["folders"] = _largest(
        con,
        "SELECT regexp_extract(locator, '^[a-z]+://(?:[^/]+/)?') AS value, locator "
        "FROM chunks",
    )
    answer["topics"] = _largest(
        con,
        "SELECT a.value, c.locator FROM chunk_attributes AS a "
        "JOIN chunks AS c USING (chunk_id) "
        "WHERE a.path IN ('$.topics', '$.topics[*]') AND a.value <> ''",
    )
    counted = con.execute(
        "SELECT count(DISTINCT replace(path, '[*]', '')) FROM chunk_attributes"
    ).fetchone()
    answer["attributes"] = counted[0] if counted else 0
    if _has_table(con, "concepts"):
        counted = con.execute("SELECT count(*) FROM concepts").fetchone()
        answer["concepts"] = counted[0] if counted else 0
    if record := provenance.read(con):
        answer["embedding"] = {"model": record.model, "dimensions": record.dimensions}
    projection = json.loads(read_state(con, PROJECTION_KEY) or "{}")
    for field in projection.get("fields", []):
        name = field["path"].removeprefix("$.").removesuffix("[*]")
        answer[f"{field['placement']}_fields"].append(name)
    if has_drafts(con):
        rows = con.execute("SELECT name FROM cluster_drafts ORDER BY name").fetchall()
        answer["cluster_drafts"] = [name for (name,) in rows]
    return answer


def _index_identity(con: duckdb.DuckDBPyConnection) -> str:
    """What changes with the index, including while a job writes chunks."""
    parts: list[Any] = [read_state(con, STATS_KEY)]
    if _has_table(con, ATTRIBUTES_TABLE):
        parts.append(
            con.execute(f"SELECT max(generated_at) FROM {ATTRIBUTES_TABLE}").fetchone()
        )
    parts.append(con.execute("SELECT count(*), max(stamped_at) FROM chunks").fetchone())
    return _digest(parts)


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _offset(cursor: str, expected: list[Any]) -> int:
    """The offset in ``cursor``, which must come from the ``expected`` request."""
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        *request, offset = payload
    except (ValueError, TypeError) as error:
        raise CatalogError(
            "invalid cursor: pass the next_cursor of the previous page as it is"
        ) from error
    if request != expected or not isinstance(offset, int) or offset < 0:
        raise CatalogError(
            "this cursor is stale, since the index or the request changed: "
            "start again without cursor"
        )
    return offset


def page(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    order_by: str,
    *,
    tool: str,
    order: str,
    arguments: Mapping[str, Any],
    limit: int,
    cursor: str | None,
    parameters: Iterable[Any] = (),
) -> tuple[list[tuple], dict[str, Any]]:
    """One page of the rows of ``sql``, with ``returned``, ``total`` and cursor.

    ``order_by`` must be a total order of the rows. ``arguments`` are those that
    select or shape the rows. The cursor holds an offset, which stays exact
    because a change of the index, or of the request, makes the cursor stale.
    The queries share one transaction, so a job cannot write between them.
    """
    bound = list(parameters)
    asked: list[Any] = [dict(arguments)]
    if "cluster_group" in (arguments.get("filters") or {}):
        # A new draft under the same name selects other rows.
        asked.append(
            con.execute(
                "SELECT name, created_at FROM cluster_drafts ORDER BY name"
            ).fetchall()
        )
    con.execute("BEGIN TRANSACTION")
    try:
        request = [
            _CURSOR_VERSION,
            tool,
            order,
            _digest(asked),
            _index_identity(con),
        ]
        offset = 0 if cursor is None else _offset(cursor, request)
        counted = con.execute(f"SELECT count(*) FROM ({sql})", bound).fetchone()
        rows = con.execute(
            f"SELECT * FROM ({sql}) ORDER BY {order_by} LIMIT ? OFFSET ?",
            [*bound, limit, offset],
        ).fetchall()
    finally:
        con.execute("ROLLBACK")
    total = counted[0] if counted else 0
    end = offset + len(rows)
    following = None
    if rows and end < total:
        raw = json.dumps([*request, end]).encode()
        following = base64.urlsafe_b64encode(raw).decode()
    return rows, {"returned": len(rows), "total": total, "next_cursor": following}


def _paths(con: duckdb.DuckDBPyConnection) -> list[str]:
    """The attribute paths that the chunks carry now."""
    rows = con.execute("SELECT DISTINCT path FROM chunk_attributes ORDER BY path")
    return [path for (path,) in rows.fetchall()]


def _where(
    con: duckdb.DuckDBPyConnection,
    filters: Mapping[str, Any] | None,
    unit: Literal["chunk", "document"],
) -> str:
    """The ``WHERE`` clause of ``filters`` on ``chunks``, or an empty string."""
    if filters is None:
        return ""
    predicate = compile_filters(
        filters,
        _paths(con),
        unit=unit,
        fields=True,
        concepts=concept_iris(con),
        groups=group_ids(con),
    )
    return f" WHERE {predicate}"


_IN_ANSWERS = (
    "each item that `search`, `list_documents` and `list_chunks` return has it"
)
# Where an agent finds each built-in field, since it is not an attribute.
_FIELD_ADVICE = {
    "text": "`search` and `list_chunks` return it",
    "locator": _IN_ANSWERS,
    "title": _IN_ANSWERS,
    "position": "`list_chunks` returns it",
    "indexed_at": "`list_documents` returns it",
    "cluster_group": "it only works in `filters`",
}


def _attribute_paths(known: Iterable[str], names: Iterable[str]) -> dict[str, str]:
    """Map the path of each requested attribute to the name that was asked.

    Raises:
        FilterError: a name that no chunk carries, or a built-in field.
    """
    stored: dict[str, list[str]] = {}
    for path in known:
        stored.setdefault(path.removeprefix("$.").removesuffix("[*]"), []).append(path)
    paths: dict[str, str] = {}
    for name in names:
        if name in FIELDS:
            message = f"{name!r} is a built-in field, not an attribute"
            message += f": {_FIELD_ADVICE[name]}"
            if name in stored:
                message += f"; write '$.{name}' for the attribute of that name"
            raise FilterError(message)
        bare = name.removeprefix("$.").removesuffix("[*]")
        if bare not in stored:
            raise FilterError(
                f"unknown attribute {name!r}; valid attributes: {closest(bare, stored)}"
            )
        paths |= dict.fromkeys(stored[bare], name)
    return paths


def _number(value: float) -> int | float:
    return int(value) if value.is_integer() else value


def _typed(kind: str, number: float, flag: bool, text: str) -> Any:
    """The value of a ``chunk_attributes`` row, in its own type."""
    if kind == "number":
        return _number(number)
    return flag if kind == "boolean" else text


def _attribute_values(
    con: duckdb.DuckDBPyConnection,
    paths: Mapping[str, str],
    owners: list[str],
    key: Literal["locator", "chunk_id"] = "locator",
) -> dict[str, dict[str, Any]]:
    """The typed values of the requested attributes, by document or by chunk.

    A list attribute is always a list. Another one is a list only when the
    chunks of the document disagree.
    """
    rows = con.execute(
        f"""
        SELECT c.{key}, a.path, a.type, a.num, a.flag, a.value
        FROM chunk_attributes AS a JOIN chunks AS c USING (chunk_id)
        WHERE a.path IN (SELECT unnest(?)) AND c.{key} IN (SELECT unnest(?))
        GROUP BY ALL
        ORDER BY c.{key}, a.path, a.type, a.num, a.flag, a.value
        """,
        [list(paths), owners],
    ).fetchall()
    # Keyed by type and text: one value may be stored alone and in a list.
    held: dict[str, dict[str, dict[tuple[str, str], Any]]] = {
        owner: {} for owner in owners
    }
    listed: set[tuple[str, str]] = set()
    for owner, path, kind, number, flag, text in rows:
        name = paths[path]
        value = _typed(kind, number, flag, text)
        held[owner].setdefault(name, {})[kind, text] = value
        if path.endswith("[*]"):
            listed.add((owner, name))
    found: dict[str, dict[str, Any]] = {}
    for owner, attributes in held.items():
        found[owner] = {}
        # The order of the request, not of the storage.
        for name in paths.values():
            if name in attributes:
                values = list(attributes[name].values())
                several = len(values) > 1 or (owner, name) in listed
                found[owner][name] = values if several else values[0]
    return found


def attributes_of_chunks(
    con: duckdb.DuckDBPyConnection, names: Iterable[str], chunk_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """The values of the named attributes, by chunk.

    Raises:
        FilterError: a name that no chunk carries, or a built-in field.
    """
    paths = _attribute_paths(_paths(con), names)
    return _attribute_values(con, paths, chunk_ids, "chunk_id")


def count_documents(
    con: duckdb.DuckDBPyConnection, filters: Mapping[str, Any] | None = None
) -> dict[str, int]:
    """The number of matching documents, and of all the chunks they hold."""
    row = con.execute(
        "SELECT count(DISTINCT locator), count(*) FROM chunks"
        + _where(con, filters, "document")
    ).fetchone()
    documents, chunks = row if row else (0, 0)
    return {"documents": documents, "chunks": chunks}


def list_documents(
    con: duckdb.DuckDBPyConnection,
    filters: Mapping[str, Any] | None = None,
    attributes: Iterable[str] = (),
    order: DocumentOrder = "locator",
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    """One page of the matching documents, with the requested attributes."""
    names = list(attributes)
    paths = _attribute_paths(_paths(con), names) if names else {}
    sql = f"""
        SELECT c.locator,
               coalesce(any_value(t.value), regexp_extract(c.locator, '[^/]+$'))
                   AS title,
               count(DISTINCT c.chunk_id) AS chunks,
               max(c.stamped_at) AS indexed_at
        FROM (SELECT chunk_id, locator, stamped_at FROM chunks
              {_where(con, filters, "document")}) AS c
        LEFT JOIN chunk_attributes AS t
          ON t.chunk_id = c.chunk_id AND t.path = '$.document.title'
        GROUP BY c.locator
    """
    rows, answer = page(
        con,
        sql,
        _DOCUMENT_ORDERS[order],
        tool="list_documents",
        order=order,
        arguments={"filters": filters, "attributes": names},
        limit=limit,
        cursor=cursor,
    )
    documents: list[dict[str, Any]] = [
        {
            "locator": locator,
            "title": title,
            "chunks": chunks,
            "indexed_at": utc_text(stamp),
        }
        for locator, title, chunks, stamp in rows
    ]
    if names:
        values = _attribute_values(con, paths, [item["locator"] for item in documents])
        for item in documents:
            item["attributes"] = values[item["locator"]]
    return {"documents": documents, **answer}


def _name(bare: str) -> str:
    """The name that a filter accepts: a built-in field owns the bare name."""
    return f"$.{bare}" if bare in FIELDS else bare


def _values_sql(where: str) -> str:
    """The values of the attribute paths bound to ``?``, with their counts."""
    return f"""
        SELECT a.type, any_value(a.num) AS num, any_value(a.flag) AS flag, a.value,
               count(DISTINCT c.locator) AS documents,
               count(DISTINCT c.chunk_id) AS chunks
        FROM chunk_attributes AS a
        JOIN (SELECT chunk_id, locator FROM chunks {where}) AS c USING (chunk_id)
        WHERE a.path IN (SELECT unnest(?))
        GROUP BY a.type, a.value
    """


def list_values(
    con: duckdb.DuckDBPyConnection,
    attribute: str,
    filters: Mapping[str, Any] | None = None,
    prefix: str = "",
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    """One page of the values of an attribute, the most frequent first."""
    paths = list(_attribute_paths(_paths(con), [attribute]))
    rows, answer = page(
        con,
        f"SELECT * FROM ({_values_sql(_where(con, filters, 'document'))}) "
        "WHERE starts_with(lower(value), lower(?))",
        "documents DESC, value, type",
        tool="list_values",
        order="documents",
        arguments={"attribute": attribute, "filters": filters, "prefix": prefix},
        limit=limit,
        cursor=cursor,
        parameters=[paths, prefix],
    )
    values = []
    for kind, number, flag, text, documents, chunks in rows:
        value = _typed(kind, number, flag, text)
        item = {"value": value, "documents": documents, "chunks": chunks}
        if isinstance(value, str) and len(value) > _VALUE_CHARACTERS:
            item |= {"value": value[:_VALUE_CHARACTERS], "truncated": True}
        values.append(item)
    return {"attribute": attribute, "values": values, **answer}


@contextmanager
def _held(
    con: duckdb.DuckDBPyConnection, where: str, paths: Iterable[str]
) -> Iterator[None]:
    """The chunks of ``where`` in ``matching``, their ``paths`` in ``held``.

    Describing an attribute takes several queries. These temporary tables, which
    a read-only connection accepts, save it from filtering and joining each time.
    """
    con.execute(
        "CREATE OR REPLACE TEMP TABLE matching AS "
        f"SELECT chunk_id, locator FROM chunks {where}"
    )
    try:
        con.execute(
            "CREATE OR REPLACE TEMP TABLE held AS "
            "SELECT c.locator, a.* FROM chunk_attributes AS a "
            "JOIN matching AS c USING (chunk_id) WHERE a.path IN (SELECT unnest(?))",
            [list(paths)],
        )
        yield
    finally:
        con.execute("DROP TABLE IF EXISTS temp.held")
        con.execute("DROP TABLE IF EXISTS temp.matching")


def _level(con: duckdb.DuckDBPyConnection, paths: list[str]) -> str:
    """``document`` when the chunks of each document all have the same values."""
    row = con.execute(
        """
        WITH carried AS (
            SELECT chunk_id, list(value ORDER BY type, value) AS items
            FROM temp.held WHERE path IN (SELECT unnest(?)) GROUP BY chunk_id
        )
        SELECT 1 FROM temp.matching AS c LEFT JOIN carried USING (chunk_id)
        GROUP BY c.locator
        HAVING count(DISTINCT carried.items) > 1
            OR (count(carried.items) > 0 AND count(carried.items) < count(*))
        LIMIT 1
        """,
        [paths],
    ).fetchone()
    return "section" if row else "document"


def _describe(
    con: duckdb.DuckDBPyConnection, bare: str, paths: list[str], total: int
) -> dict[str, Any]:
    """One attribute in detail, over the ``total`` documents of ``matching``."""
    figures = con.execute(
        """
        SELECT count(DISTINCT locator), count(DISTINCT (type, value)),
               list_sort(list(DISTINCT type)),
               min(num), median(num), max(num), min(value), max(value)
        FROM temp.held WHERE path IN (SELECT unnest(?))
        """,
        [paths],
    ).fetchone()
    assert figures is not None  # an aggregate always returns a row
    documents, distinct, kinds, low, middle, high, first, last = figures
    kind = kinds[0] if kinds and len(kinds) == 1 else "mixed"
    listed = any(path.endswith("[*]") for path in paths)
    operators = operators_for("array" if listed else "scalar", kind)
    shape: dict[str, Any] = {}
    if documents and kind == "number":
        shape = {"min": _number(low), "median": _number(middle), "max": _number(high)}
    elif documents and kind == "string":
        if _DATE.match(first) and _DATE.match(last):
            operators = sorted({*operators, "gt", "gte", "lt", "lte"})
        shape = {
            "first": first[:_CATEGORY_CHARACTERS],
            "last": last[:_CATEGORY_CHARACTERS],
        }
    rows = con.execute(
        "SELECT type, any_value(num), any_value(flag), value, "
        "count(DISTINCT locator) AS documents FROM temp.held "
        "WHERE path IN (SELECT unnest(?)) AND length(value) <= ? "
        "GROUP BY type, value ORDER BY documents DESC, value, type LIMIT ?",
        [paths, _CATEGORY_CHARACTERS, _OVERVIEW_ITEMS],
    ).fetchall()
    top = [{"value": _typed(*row[:4]), "documents": row[4]} for row in rows]
    name = _name(bare)
    example: dict[str, Any] = {"exists": True}
    if listed and len(top) > 1:
        example = {"in": [top[0]["value"], top[1]["value"]]}
    elif top:
        example = {"eq": top[0]["value"]}
    return {
        "name": name,
        "type": kind if documents else None,
        "list": listed,
        "level": _level(con, paths),
        "documents": documents,
        "missing": total - documents,
        "distinct": distinct,
        "shape": shape,
        "top_values": top,
        "operators": operators,
        "example": {name: example},
    }


def describe_attributes(
    con: duckdb.DuckDBPyConnection,
    names: Iterable[str] | None = None,
    filters: Mapping[str, Any] | None = None,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Every attribute in one line, or the named ones in detail."""
    where = _where(con, filters, "document")
    if names:
        total = count_documents(con, filters)["documents"]
        wanted: dict[str, list[str]] = {}
        for path, name in _attribute_paths(_paths(con), names).items():
            bare = name.removeprefix("$.").removesuffix("[*]")
            wanted.setdefault(bare, []).append(path)
        with _held(con, where, chain.from_iterable(wanted.values())):
            described = [
                _describe(con, bare, paths, total) for bare, paths in wanted.items()
            ]
        return {"attributes": described}
    rows, answer = page(
        con,
        f"""
        SELECT substr(regexp_replace(a.path, '\\[\\*\\]$', ''), 3) AS name,
               list_sort(list(DISTINCT a.type)) AS types,
               bool_or(ends_with(a.path, '[*]')) AS listed,
               count(DISTINCT c.locator) AS documents
        FROM chunk_attributes AS a
        JOIN (SELECT chunk_id, locator FROM chunks {where}) AS c USING (chunk_id)
        GROUP BY ALL
        """,
        "documents DESC, name",
        tool="describe_attributes",
        order="documents",
        arguments={"filters": filters},
        limit=_ATTRIBUTES_PER_PAGE,
        cursor=cursor,
    )
    attributes = [
        {
            "name": _name(bare),
            "type": kinds[0] if len(kinds) == 1 else "mixed",
            "list": listed,
            "documents": documents,
        }
        for bare, kinds, listed, documents in rows
    ]
    return {"attributes": attributes, **answer}


def _shortened(value: Any) -> Any:
    """``value`` within the bounds of an answer about several documents.

    A list keeps its first values, up to the length of one text: an attribute
    that changes with every section would fill the answer.
    """
    if isinstance(value, list):
        kept: list[Any] = []
        room = _VALUE_CHARACTERS
        for item in value[:_VALUES_PER_ATTRIBUTE]:
            short = _shortened(item)
            room -= len(str(short))
            if kept and room < 0:
                break
            kept.append(short)
        return kept
    return value[:_VALUE_CHARACTERS] if isinstance(value, str) else value


def _outline(rows: list[tuple]) -> list[dict[str, Any]]:
    """The sections of a document: consecutive chunks under one heading."""
    sections = []
    for (title, _), group in groupby(rows, key=lambda row: (row[1], row[2])):
        chunks = list(group)
        sections.append(
            {
                "title": _shortened(title),
                "position": chunks[0][0],
                "chunks": len(chunks),
            }
        )
    return sections


def describe_documents(
    con: duckdb.DuckDBPyConnection, locators_: Iterable[str]
) -> dict[str, Any]:
    """The attributes, size and outline of the named documents, without text.

    Raises:
        CatalogError: a locator that is not in the index.
    """
    # A path without scheme is a file, as an earlier release gave it.
    spelled = {locators.as_locator(name): name for name in locators_}
    asked = list(spelled)
    figures = {
        row[0]: row[1:]
        for row in con.execute(
            "SELECT locator, count(*), sum(length(text)), max(stamped_at) "
            "FROM chunks WHERE locator IN (SELECT unnest(?)) GROUP BY locator",
            [asked],
        ).fetchall()
    }
    for locator in asked:
        if locator not in figures:
            rows = con.execute("SELECT DISTINCT locator FROM chunks").fetchall()
            raise CatalogError(
                f"unknown locator {spelled[locator]!r}; valid locators: "
                + closest(locator, (row[0] for row in rows))
            )
    titles = dict(
        con.execute(
            "SELECT c.locator, any_value(a.value) FROM chunk_attributes AS a "
            "JOIN chunks AS c USING (chunk_id) WHERE a.path = '$.document.title' "
            "AND c.locator IN (SELECT unnest(?)) GROUP BY c.locator",
            [asked],
        ).fetchall()
    )
    names = {
        path: _name(path.removeprefix("$.").removesuffix("[*]")) for path in _paths(con)
    }
    attributes = _attribute_values(con, names, asked)
    sections = min(_OUTLINE_SECTIONS, _OUTLINE_SECTIONS_IN_ALL // max(len(asked), 1))
    documents = []
    for locator in asked:
        chunks, characters, stamp = figures[locator]
        outline = _outline(
            con.execute(
                "SELECT position, title, "
                "json_extract_string(metadata, '$.section_path') "
                "FROM chunks WHERE locator = ? ORDER BY position, chunk_id",
                [locator],
            ).fetchall()
        )
        values = attributes[locator]
        short = {name: _shortened(value) for name, value in values.items()}
        cut = [name for name, value in values.items() if short[name] != value]
        item = {
            "locator": locator,
            "title": titles.get(locator, locator.rpartition("/")[2]),
            "chunks": chunks,
            "characters": characters,
            "indexed_at": utc_text(stamp),
            "attributes": short,
            "outline": outline[:sections],
            "outline_truncated": len(outline) > sections,
        }
        if cut:
            item["attributes_truncated"] = cut
        documents.append(item)
    return {"documents": documents}


def list_chunks(
    con: duckdb.DuckDBPyConnection,
    filters: Mapping[str, Any] | None = None,
    attributes: Iterable[str] = (),
    order: ChunkOrder = "reading",
    limit: int = 20,
    cursor: str | None = None,
    excerpts: bool = False,
) -> dict[str, Any]:
    """One page of the matching chunks, with their text.

    With ``excerpts``, short parts around each match of the condition on
    ``text`` replace the text.
    """
    names = list(attributes)
    if names:
        _attribute_paths(_paths(con), names)  # refuse a wrong name before reading
    rows, answer = page(
        con,
        "SELECT chunk_id, locator, position, title, text, stamped_at AS indexed_at "
        "FROM chunks" + _where(con, filters, "chunk"),
        _CHUNK_ORDERS[order],
        tool="list_chunks",
        order=order,
        arguments={"filters": filters, "attributes": names, "excerpts": excerpts},
        limit=limit,
        cursor=cursor,
    )
    parts = {}
    if excerpts:
        parts = excerpts_of_chunks(con, filters, [row[0] for row in rows])
    slugs = locator_slugs(con)
    numbers = chunk_ordinals(con, {row[1] for row in rows})
    chunks: list[dict[str, Any]] = [
        {
            "chunk_id": chunk_id,
            "fragment": fragment_of(slugs[locator], numbers[chunk_id]),
            "locator": locator,
            "position": position,
            "title": title,
            **(parts[chunk_id] if excerpts else {"text": text}),
        }
        for chunk_id, locator, position, title, text, _ in rows
    ]
    if names:
        values = attributes_of_chunks(con, names, [row[0] for row in rows])
        for item in chunks:
            item["attributes"] = values[item["chunk_id"]]
    return {"chunks": chunks, **answer}


def _levels(starts: Iterable[str], narrower: Mapping[str, list[str]]) -> dict[str, int]:
    """The shortest distance to each concept under ``starts``, which are at 1."""
    levels = dict.fromkeys(starts, 1)
    pending = deque(levels)
    while pending:
        concept = pending.popleft()
        for child in narrower.get(concept, ()):
            if child not in levels:
                levels[child] = levels[concept] + 1
                pending.append(child)
    return levels


def _top_concepts(
    concepts: list[str],
    broader: Mapping[str, list[str]],
    narrower: Mapping[str, list[str]],
) -> list[str]:
    """The concepts without a parent, and one for each cycle that has none."""
    tops = [concept for concept in concepts if concept not in broader]
    reached = set(_levels(tops, narrower))
    for concept in concepts:
        if concept not in reached:
            tops.append(concept)
            reached |= set(_levels([concept], narrower))
    return tops


def _in_tree_order(
    starts: Iterable[str], narrower: Mapping[str, list[str]], kept: Container[str]
) -> list[str]:
    """The ``kept`` concepts, each one before those under it, and once."""
    ordered: dict[str, None] = {}
    pending = list(starts)[::-1]
    while pending:
        concept = pending.pop()
        if concept in kept and concept not in ordered:
            ordered[concept] = None
            pending.extend(reversed(narrower.get(concept, ())))
    return list(ordered)


def _documents_of_concepts(
    con: duckdb.DuckDBPyConnection, iris: list[str]
) -> dict[str, tuple[int, int]]:
    """The documents of each concept, alone and with everything narrower.

    ``UNION`` drops the pairs already seen, so a cycle ends.
    """
    rows = con.execute(
        """
        WITH RECURSIVE branch(root, iri) AS (
            SELECT unnest(?) AS root, root
            UNION
            SELECT branch.root, e.from_iri FROM concept_edges AS e
            JOIN branch ON e.to_iri = branch.iri WHERE e.kind = 'broader'
        )
        SELECT branch.root,
               count(DISTINCT c.locator) FILTER (branch.iri = branch.root),
               count(DISTINCT c.locator)
        FROM branch JOIN chunk_subjects AS s ON s.iri = branch.iri
        JOIN chunks AS c USING (chunk_id)
        GROUP BY branch.root
        """,
        [iris],
    ).fetchall()
    return {root: (own, under) for root, own, under in rows}


def list_concepts(
    con: duckdb.DuckDBPyConnection,
    root: str | None = None,
    depth: int = 2,
    limit: int = 50,
) -> dict[str, Any]:
    """The concepts under ``root``, or under the top ones, in tree order.

    ``depth`` counts the levels from the root, which is the first one. The
    level of a concept is its shortest path from a top concept.

    Raises:
        CatalogError: ``root`` is not a concept of the scheme.
    """
    known = concept_iris(con)
    labels: dict[str, str] = {}
    if _has_table(con, "concepts"):
        labels = dict(con.execute("SELECT iri, label FROM concepts").fetchall())
    if not labels:
        reason = "this knowledge base has no SKOS scheme"
        return {"available": False, "reason": reason}
    if known is None:
        reason = (
            "an earlier release wrote the concepts of this index: "
            "index the knowledge base again to read them"
        )
        return {"available": False, "reason": reason}
    ids = {iri: name for name, iri in known.items()}
    broader: dict[str, list[str]] = {}
    narrower: dict[str, list[str]] = {}
    edges = con.execute(
        "SELECT from_iri, to_iri FROM concept_edges WHERE kind = 'broader' "
        "ORDER BY from_iri, to_iri"
    ).fetchall()
    for child, parent in edges:
        broader.setdefault(child, []).append(parent)
        narrower.setdefault(parent, []).append(child)
    tops = _top_concepts(sorted(ids), broader, narrower)
    starts = tops
    if root is not None:
        iri = known.get(root, root if root in ids else None)
        if iri is None:
            raise CatalogError(
                f"unknown concept {root!r}; valid concepts: {closest(root, known)}"
            )
        starts = [iri]
    distances = _levels(starts, narrower)
    kept = {iri for iri, distance in distances.items() if distance <= depth}
    branch = _in_tree_order(starts, narrower, kept)
    shown = branch[:limit]
    levels = _levels(tops, narrower)
    counts = _documents_of_concepts(con, shown)
    concepts = []
    for iri in shown:
        own, under = counts.get(iri, (0, 0))
        concepts.append(
            {
                "id": ids[iri],
                "label": labels[iri],
                "level": levels[iri],
                "broader": [ids[parent] for parent in broader.get(iri, ())],
                "documents": own,
                "documents_under": under,
            }
        )
    findings = _findings(con)
    return {
        "available": True,
        "concepts": concepts,
        "returned": len(shown),
        "total": len(branch),
        "findings": findings[:_FINDINGS],
        "findings_total": len(findings),
    }


def _findings(con: duckdb.DuckDBPyConnection) -> list[dict[str, str]]:
    """What the policy check found in the scheme at the last indexing."""
    if not _has_table(con, VOCABULARY_TABLE):
        return []
    row = con.execute(f"SELECT validation FROM {VOCABULARY_TABLE} LIMIT 1").fetchone()
    return json.loads(row[0]) if row else []
