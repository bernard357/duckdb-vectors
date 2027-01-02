"""Where DuckDB finds the extensions that the package installs.

``INSTALL`` downloads an extension the first time, into the extension folder
of DuckDB, and does nothing once it is there. A machine with no internet access
needs the files in place beforehand: a packaged install, such as the Windows
MSI, ships them and calls :func:`use_bundled_extensions` at start-up (#118).
Every module opens DuckDB with :func:`connect`, so that each connection looks
in that folder.
"""

import contextlib
import os
from collections.abc import Iterator
from typing import Any

import duckdb

# Each extension that the package installs, with its repository. JSON, Parquet
# and ICU are built into the Python package of DuckDB.
EXTENSIONS: tuple[tuple[str, str], ...] = (("fts", "core"), ("markdown", "community"))

_PREPARE = "https://bernard357.github.io/duckdb-vectors/setup-air-gapped-procedure"

_folder: str | None = None


class ExtensionNotAvailableError(RuntimeError):
    """An extension that DuckDB can neither find on the machine nor download.

    It concerns every document that needs the extension ``name``, so the walk
    stops on it rather than reporting each file as damaged.
    """

    def __init__(self, name: str, cause: str) -> None:
        self.name = name
        folder = _folder or "~/.duckdb/extensions"
        super().__init__(
            f"the DuckDB extension '{name}' is missing, and it cannot be installed "
            f"({cause}). Without a network, copy the extensions from a connected "
            f"machine to {folder}: see {_PREPARE}"
        )


@contextlib.contextmanager
def required(name: str) -> Iterator[None]:
    """Run the ``INSTALL`` and the ``LOAD`` of the extension ``name``.

    Raises:
        ExtensionNotAvailableError: DuckDB refuses one of them.
    """
    try:
        yield
    except duckdb.Error as error:
        cause = str(error).partition("\n")[0].strip()
        raise ExtensionNotAvailableError(name, cause) from error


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
