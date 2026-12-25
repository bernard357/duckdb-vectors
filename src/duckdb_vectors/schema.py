"""The versions of a database file, which other releases and readers check.

A file is read by more than the release that wrote it: an older release on
another machine, or the TypeScript SDK (#175). Two versions protect them.

``SCHEMA_VERSION`` is about our tables. Raise it when a reader of the previous
version would fail on the file or, worse, give wrong answers without any error.
A new table, or a new column that a reader can ignore, does not need it. A file
without a version was written before it was recorded: its columns tell whether
it is current.

``STORAGE_VERSION`` is about the bytes, which DuckDB writes. Without it, a file
takes the version of the installed DuckDB, so an update of that dependency could
make files that the other readers cannot open. It is given when the file is
created, and DuckDB keeps it: as a connection option, it would refuse any other
connection of the process to the same file.
"""

import os

import duckdb

from duckdb_vectors import extensions

SCHEMA_KEY = "schema_version"
# 2: the documents are named by a ``locator`` with a scheme, not by a ``source``.
SCHEMA_VERSION = 2
STORAGE_VERSION = "v2.0.0"


class NewerSchemaError(ValueError):
    """A newer release wrote the database: this one could misread it."""


def recorded(con: duckdb.DuckDBPyConnection) -> str | None:
    """The schema version that a database records, or ``None`` without one."""
    try:
        # fetchall, not fetchone: a result left open blocks the next statement.
        rows = con.execute(
            "SELECT value FROM index_state WHERE key = ?", [SCHEMA_KEY]
        ).fetchall()
    except (duckdb.CatalogException, duckdb.BinderException):
        return None
    return str(rows[0][0]) if rows else None


def require_supported(con: duckdb.DuckDBPyConnection, path: str) -> None:
    """Refuse a database that a newer release wrote, before anything reads it.

    Raises:
        NewerSchemaError: the version is above ours, or is not a number.
    """
    version = recorded(con)
    if version is None:
        return
    if version.isdecimal() and int(version) <= SCHEMA_VERSION:
        return
    raise NewerSchemaError(
        f"{path} was written by a newer release (schema version {version}, and "
        f"this release reads up to {SCHEMA_VERSION}): upgrade duckdb-vectors, or "
        "index the folder into another database"
    )


def create_file(path: str) -> None:
    """Create an empty database with our storage version, unless it exists."""
    if path == ":memory:" or os.path.exists(path):
        return
    with extensions.connect() as con:
        quoted = path.replace("'", "''")
        con.execute(
            f"ATTACH '{quoted}' AS created (STORAGE_VERSION '{STORAGE_VERSION}')"
        )
