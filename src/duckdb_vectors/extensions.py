"""Where DuckDB finds the extensions that the package installs.

``INSTALL`` downloads an extension the first time, into the extension folder
of DuckDB, and does nothing once it is there. A machine with no internet access
needs the files in place beforehand: a packaged install, such as the Windows
MSI, ships them and calls :func:`use_bundled_extensions` at start-up (#118).
Every module opens DuckDB with :func:`connect`, so that each connection looks
in that folder.
"""

import os
from typing import Any

import duckdb

# Each extension that the package installs, with its repository. JSON, Parquet
# and ICU are built into the Python package of DuckDB.
EXTENSIONS: tuple[tuple[str, str], ...] = (("fts", "core"), ("markdown", "community"))

_folder: str | None = None


def use_bundled_extensions(folder: str | os.PathLike[str]) -> None:
    """Make ``folder`` the extension folder of every connection."""
    global _folder
    _folder = str(folder)


def connect(database: str = ":memory:", **kwargs: Any) -> duckdb.DuckDBPyConnection:
    """Open DuckDB as ``duckdb.connect`` does, with the bundled extensions."""
    config = dict(kwargs.pop("config", None) or {})
    if _folder is not None:
        config.setdefault("extension_directory", _folder)
    return duckdb.connect(database, config=config, **kwargs)
