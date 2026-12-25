"""SQL statements over a knowledge base: the reference set and the ``.sql`` folder.

A statement is one ``.sql`` file. Its first comment line describes it, and a
file named ``check-*.sql`` is a quality gate: each row it returns is a finding,
so a check passes when it returns no row.

The reference statements ship with the package. A collection keeps its own in
a ``.sql`` folder at the root of its pages, next to ``.skos.ttl`` and
``.topics.yaml``: a local statement replaces the reference statement of the
same name, so a team changes a threshold by editing a copy. The knowledge base
is always opened read-only; for an agent, the connection is locked down too.
"""

import re
import shutil
import threading
from importlib import resources
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel

from duckdb_vectors import extensions, schema
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.store import open_when_free
from duckdb_vectors.views import ensure_temporary_views

SQL_FOLDER_NAME = ".sql"
CHECK_PREFIX = "check-"
_NAME = re.compile(r"[A-Za-z0-9_.-]+")


class Statement(BaseModel):
    """One SQL file: its name, its description and where it comes from."""

    name: str
    description: str
    origin: Literal["local", "reference"]
    path: str
    text: str

    @property
    def check(self) -> bool:
        """True when the statement is a quality gate."""
        return self.name.startswith(CHECK_PREFIX)


class QueryResult(BaseModel):
    """The columns and rows of a statement; no columns for a statement such as
    ``SET`` that returns nothing."""

    columns: list[str]
    rows: list[list]


def reference_folder() -> Path | None:
    """The folder of the reference statements.

    An installed package carries them under ``duckdb_vectors/references/sql``.
    A checkout of the repository reads them from ``fixtures/sql``.
    """
    packaged = resources.files("duckdb_vectors") / "references" / "sql"
    if packaged.is_dir():
        return Path(str(packaged))
    checkout = Path(__file__).resolve().parents[2] / "fixtures" / "sql"
    return checkout if checkout.is_dir() else None


def local_folder(manifest: Manifest | None) -> Path:
    """The ``.sql`` folder of a collection: at the root of the pages of the
    manifest, else in the current folder."""
    root = manifest.vocabulary_folder if manifest is not None else Path.cwd()
    return root / SQL_FOLDER_NAME


def _description(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            return stripped.lstrip("-").strip()
        if stripped:
            break
    return ""


def load_folder(folder: Path, origin: Literal["local", "reference"]) -> list[Statement]:
    """Every ``*.sql`` file of ``folder``, sorted by name."""
    if not folder.is_dir():
        return []
    return [
        Statement(
            name=path.stem,
            description=_description(text),
            origin=origin,
            path=str(path),
            text=text,
        )
        for path in sorted(folder.glob("*.sql"))
        for text in [path.read_text(encoding="utf-8")]
    ]


def available(local: Path | None) -> dict[str, Statement]:
    """The reference statements, replaced by the local ones of the same name."""
    found: dict[str, Statement] = {}
    reference = reference_folder()
    if reference is not None:
        found.update({s.name: s for s in load_folder(reference, "reference")})
    if local is not None:
        found.update({s.name: s for s in load_folder(local, "local")})
    return dict(sorted(found.items()))


def checks(local: Path | None) -> list[Statement]:
    """The quality gates to run when none is named.

    A ``.sql`` folder decides: its checks only, so that a team removes a gate
    by deleting its file. Without one, the reference checks run.
    """
    if local is not None and local.is_dir():
        return [s for s in load_folder(local, "local") if s.check]
    return [s for s in available(None).values() if s.check]


def is_name(text: str) -> bool:
    """True when ``text`` names a statement rather than spelling one out."""
    return bool(_NAME.fullmatch(text.strip())) and not text.strip().endswith(";")


def copy_references(target: Path, force: bool = False) -> list[Path]:
    """Copy the reference statements into ``target``; return the files written.

    A file already there is kept unless ``force`` is set.
    """
    reference = reference_folder()
    if reference is None:
        raise FileNotFoundError("the reference statements are not installed")
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for path in sorted(reference.glob("*.sql")):
        destination = target / path.name
        if destination.exists() and not force:
            continue
        shutil.copyfile(path, destination)
        written.append(destination)
    return written


def connect(db_path: str) -> duckdb.DuckDBPyConnection:
    """Open the knowledge base read-only, with the current ``kb_*`` views.

    A file written by an older release has no views, or older ones: they are
    created as temporary views, which leave the file untouched.
    """
    if not Path(db_path).is_file():
        raise FileNotFoundError(f"{db_path}: no such database")
    con = extensions.connect(db_path, read_only=True)
    try:
        schema.require_supported(con, db_path)
        ensure_temporary_views(con)
    except BaseException:
        con.close()
        raise
    return con


# Set after the views are in place and before any statement of an agent runs.
# The first setting closes the file system and the network, so COPY ... TO,
# read_csv, ATTACH, INSTALL and LOAD fail; the second makes every setting
# final, so no statement can lift the first.
_LOCKDOWN = (
    "SET enable_external_access = false",
    "SET lock_configuration = true",
)
# Connections of one process to one file share their settings: two threads that
# lock them down together would each refuse the settings of the other.
_LOCKDOWN_GUARD = threading.Lock()


def _lock_down(con: duckdb.DuckDBPyConnection) -> None:
    """Apply the lockdown, unless an open connection to the file already did."""
    with _LOCKDOWN_GUARD:
        settings = con.execute(
            "SELECT current_setting('lock_configuration'), "
            "current_setting('enable_external_access')"
        ).fetchone()
        if settings == (True, False):
            return
        for setting in _LOCKDOWN:
            con.execute(setting)


def connect_locked(db_path: str, timeout: float) -> duckdb.DuckDBPyConnection:
    """Open the knowledge base read-only and locked down, for an agent.

    The connection reaches nothing but the database, and no statement can
    change a setting. DuckDB refuses a read-only connection while a writer
    holds the file, in this process or another, so opening waits for up to
    ``timeout`` seconds. It also lets a waiting writer of this process go
    first, so never call it while this thread holds a connection to the file.
    The settings die with the last connection to the file: close it as soon as
    the statement has run, so that writers get the file back.
    """
    con = open_when_free(lambda: connect(db_path), db_path, timeout, read_only=True)
    try:
        _lock_down(con)
    except Exception:
        con.close()
        raise
    return con


def run(con: duckdb.DuckDBPyConnection, sql: str) -> QueryResult:
    """Run ``sql``, one statement or several, and return the result of the last."""
    relation = con.sql(sql)
    if relation is None:
        return QueryResult(columns=[], rows=[])
    return QueryResult(
        columns=list(relation.columns),
        rows=[list(row) for row in relation.fetchall()],
    )
