"""The ``kb_*`` views: a stable SQL surface over a knowledge base.

The ``chunks`` table and its ``metadata`` JSON can change from one release to
the next; the views are the contract that a knowledge manager, a quality gate
or a CI pipeline writes its SQL against. They read the ``metadata`` column with
the JSON functions, which accept the JSON type and the TEXT of older files.

A writable store creates the views when their version changes. A reader of an
older file, opened read-only, gets the same views as temporary views.
"""

import duckdb

# Bump when a view changes, so that writers replace the stored definitions.
VIEWS_VERSION = "4"
VIEWS_KEY = "views"
PROJECTION_KEY = "projection"

# The path of a locator without its scheme: the ``source`` column that the views
# carried before the locator, deprecated and kept for one release.
_SOURCE = "regexp_replace(locator, '^(file|memory)://', '')"

# The path of a JSON leaf with every array index written ``[*]``, so that it
# reads like the paths of ``prefix.fields`` and ``suffix.fields``.
_PATH = r"regexp_replace(t.fullkey, '\[[0-9]+\]', '[*]', 'g')"

VIEWS: dict[str, str] = {
    "kb_chunks": f"""
        SELECT chunk_id, locator, position, title,
               json_extract_string(metadata, '$.section_path') AS section_path,
               json_extract_string(metadata, '$.document.title') AS document_title,
               CASE WHEN trim(text) = '' THEN 0
                    ELSE len(string_split_regex(trim(text), '\\s+')) END AS words,
               length(text) AS characters,
               text, tags, metadata, stamped_at,
               {_SOURCE} AS source
        FROM chunks
    """,
    "kb_documents": """
        SELECT locator,
               max(document_title) AS document_title,
               count(*) AS chunks,
               sum(words) AS words,
               max(stamped_at) AS stamped_at,
               any_value(source) AS source
        FROM kb_chunks
        GROUP BY locator
    """,
    "kb_annotations": f"""
        SELECT c.chunk_id, {_PATH} AS path,
               json_extract_string(t.value, '$') AS value, t.type
        FROM chunks AS c, json_tree(c.metadata) AS t
        WHERE t.type NOT IN ('OBJECT', 'ARRAY')
    """,
    "kb_topics": """
        SELECT chunk_id, value AS topic
        FROM kb_annotations
        WHERE path IN ('$.topics', '$.topics[*]') AND value <> ''
    """,
    "kb_subjects": """
        SELECT chunk_id, value AS subject
        FROM kb_annotations
        WHERE path IN ('$.skos.subject', '$.skos.subject[*]') AND value <> ''
    """,
    "kb_clusters": """
        SELECT a.value AS cluster,
               any_value(l.value) AS label,
               count(DISTINCT c.locator) AS documents,
               count(DISTINCT a.chunk_id) AS chunks
        FROM kb_annotations AS a
        JOIN kb_chunks AS c USING (chunk_id)
        LEFT JOIN kb_annotations AS l
          ON l.chunk_id = a.chunk_id AND l.path = '$.cluster_label'
        WHERE a.path = '$.cluster'
        GROUP BY a.value
        ORDER BY documents DESC, cluster
    """,
    "kb_projection": f"""
        SELECT json_extract_string(f.value, '$.placement') AS placement,
               json_extract_string(f.value, '$.label') AS label,
               json_extract_string(f.value, '$.path') AS path,
               CAST(json_extract(s.value, '$.bm25') AS BOOLEAN) AS bm25
        FROM index_state AS s, json_each(json_extract(s.value, '$.fields')) AS f
        WHERE s.key = '{PROJECTION_KEY}'
    """,
}


def install_views(con: duckdb.DuckDBPyConnection, temporary: bool = False) -> None:
    """Create or replace every ``kb_*`` view, in dependency order."""
    kind = "TEMPORARY VIEW" if temporary else "VIEW"
    for name, body in VIEWS.items():
        con.execute(f"CREATE OR REPLACE {kind} {name} AS {body}")


def views_version(con: duckdb.DuckDBPyConnection) -> str | None:
    """The version of the stored views, or ``None`` when none is recorded."""
    try:
        # fetchall, not fetchone: a result left open blocks the next statement.
        rows = con.execute(
            "SELECT value FROM index_state WHERE key = ?", [VIEWS_KEY]
        ).fetchall()
    except duckdb.CatalogException:
        return None
    return str(rows[0][0]) if rows else None


def ensure_temporary_views(con: duckdb.DuckDBPyConnection) -> None:
    """Give a read-only connection the current views, leaving the file as it is.

    A file written by an older release has no views, or older ones.
    """
    if not has_views(con) or views_version(con) != VIEWS_VERSION:
        install_views(con, temporary=True)


def remove_views(con: duckdb.DuckDBPyConnection) -> None:
    """Drop every ``kb_*`` view, in reverse dependency order."""
    for name in reversed(list(VIEWS)):
        con.execute(f"DROP VIEW IF EXISTS {name}")


def has_views(con: duckdb.DuckDBPyConnection) -> bool:
    """True when every ``kb_*`` view is defined, stored or temporary."""
    rows = con.execute(
        "SELECT count(DISTINCT view_name) FROM duckdb_views() "
        "WHERE view_name IN (SELECT unnest(?))",
        [list(VIEWS)],
    ).fetchall()
    return rows[0][0] == len(VIEWS)
