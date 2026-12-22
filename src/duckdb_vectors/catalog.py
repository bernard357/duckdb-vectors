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
from collections.abc import Mapping
from typing import Any

import duckdb

from duckdb_vectors import locator as locators
from duckdb_vectors import provenance
from duckdb_vectors.attribute_stats import ATTRIBUTES_TABLE, STATS_KEY
from duckdb_vectors.clustering import STATE_KEY, parse_state
from duckdb_vectors.skos import Scheme
from duckdb_vectors.store import GRAPH_PREFIXES_KEY
from duckdb_vectors.views import PROJECTION_KEY

_CURSOR_VERSION = 3
_OVERVIEW_ITEMS = 10
_TITLE_CHARACTERS = 60


class CatalogError(ValueError):
    """A request that cannot be answered, with a message for the agent."""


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
        CatalogError: nothing was indexed.
    """
    if _has_table(con, "chunks"):
        if con.execute("SELECT 1 FROM chunks LIMIT 1").fetchone():
            return
    raise CatalogError("there is no index yet: no document was indexed")


def concept_iris(con: duckdb.DuckDBPyConnection) -> dict[str, str] | None:
    """Map each concept id, as chunks store it, to its IRI.

    ``None`` when the index has no scheme, or when an earlier release wrote it:
    the prefixes of the scheme come with the next indexing.
    """
    prefixes = json.loads(read_state(con, GRAPH_PREFIXES_KEY) or "{}")
    if not prefixes or not _has_table(con, "concepts"):
        return None
    scheme = Scheme(path="", prefixes=prefixes)
    rows = con.execute("SELECT iri FROM concepts ORDER BY iri").fetchall()
    return {scheme.compact(iri): iri for (iri,) in rows}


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
        "clustering": None,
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
    if raw := read_state(con, STATE_KEY):
        answer["clustering"] = parse_state(raw).state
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
) -> tuple[list[tuple], dict[str, Any]]:
    """One page of the rows of ``sql``, with ``returned``, ``total`` and cursor.

    ``order_by`` must be a total order of the rows. ``arguments`` are those that
    select or shape the rows. The cursor holds an offset, which stays exact
    because a change of the index, or of the request, makes the cursor stale.
    The queries share one transaction, so a job cannot write between them.
    """
    con.execute("BEGIN TRANSACTION")
    try:
        request = [
            _CURSOR_VERSION,
            tool,
            order,
            _digest(arguments),
            _index_identity(con),
        ]
        offset = 0 if cursor is None else _offset(cursor, request)
        counted = con.execute(f"SELECT count(*) FROM ({sql})").fetchone()
        rows = con.execute(
            f"SELECT * FROM ({sql}) ORDER BY {order_by} LIMIT ? OFFSET ?",
            [limit, offset],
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
