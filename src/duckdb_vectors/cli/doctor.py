"""The ``doctor`` command: check an installation and a knowledge base.

Every check is a probe that returns a :class:`Finding` and changes nothing:
the command opens an existing database read-only, never creates one, never
loads a model and never settles an index job. The findings print as a table,
or as JSON or YAML for agents, and the exit code is 1 only when one fails.
"""

import os
import platform
import shutil
import sys
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer
from pydantic import BaseModel

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    BACKEND_ALIAS,
    DATABASE_OPTION,
    DB_ALIAS,
    EMBEDDINGS_OPTION,
    OutputFormat,
    emit,
    exit_with,
    first,
    settings_for,
    state_of,
    work_of,
)
from duckdb_vectors.config import Settings, resolve_setting
from duckdb_vectors.manifest import Manifest, ManifestError

if TYPE_CHECKING:
    from duckdb_vectors.indexer import IndexJob

PROBE_TIMEOUT = 1.0
"""Seconds to wait for the database lock before calling it held."""

_LOCAL_PREFIXES = {"local", "huggingface"}


class Status(StrEnum):
    """The verdict of one check."""

    ok = "ok"
    warn = "warn"
    fail = "fail"


class Finding(BaseModel):
    """One check: a stable identifier, a verdict, the detail and the fix.

    ``check`` is a stable snake_case identifier that agents may match on;
    ``detail`` is a human sentence and may change; ``fix`` is the exact next
    command, or ``None`` when there is nothing to do.
    """

    check: str
    status: Status
    detail: str
    fix: str | None = None


class DoctorFormat(StrEnum):
    """The output formats of ``doctor --output`` (default table)."""

    table = "table"
    json = "json"
    yaml = "yaml"


OUTPUT_OPTION = typer.Option(
    DoctorFormat.table, "--output", help="Output format: table, json or yaml."
)


def _ok(check: str, detail: str) -> Finding:
    return Finding(check=check, status=Status.ok, detail=detail)


def _warn(check: str, detail: str, fix: str | None = None) -> Finding:
    return Finding(check=check, status=Status.warn, detail=detail, fix=fix)


def _fail(check: str, detail: str, fix: str | None = None) -> Finding:
    return Finding(check=check, status=Status.fail, detail=detail, fix=fix)


def render(findings: list[Finding]) -> str:
    """The findings as an aligned ``check | status | detail | fix`` table."""
    rows = [("check", "status", "detail", "fix")]
    rows += [(f.check, f.status.value, f.detail, f.fix or "-") for f in findings]
    widths = [max(len(row[index]) for row in rows) for index in range(4)]
    return "\n".join(
        "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        for row in rows
    )


def python_finding() -> Finding:
    """The interpreter version against the ``>=3.12`` of ``pyproject.toml``."""
    version = platform.python_version()
    if sys.version_info >= (3, 12):  # noqa: UP036 - doctor checks the runtime
        return _ok("python", version)
    return _fail("python", f"{version} is older than 3.12", "install Python 3.12+")


def duckdb_finding() -> Finding:
    """The DuckDB version, for a support report."""
    import duckdb

    return _ok("duckdb", duckdb.__version__)


def extensions_finding() -> Finding:
    """The extensions of :data:`duckdb_vectors.extensions.EXTENSIONS`.

    An extension that is not installed is a warning: the first command that
    needs it installs it, unless the machine has no network. ``LOAD`` is tried
    when it is installed, so a broken installation is a failure.
    """
    from duckdb_vectors.extensions import EXTENSIONS, connect

    try:
        connection = connect()
    except Exception as error:  # noqa: BLE001 - any open failure is a finding
        return _fail("extensions", f"cannot open DuckDB: {error}", "reinstall duckdb")
    try:
        missing: list[str] = []
        broken: list[str] = []
        for name, _repository in EXTENSIONS:
            row = connection.execute(
                "SELECT installed FROM duckdb_extensions() WHERE extension_name = ?",
                [name],
            ).fetchone()
            if not row or not row[0]:
                missing.append(name)
                continue
            try:
                connection.execute(f"LOAD {name}")
            except Exception as error:  # noqa: BLE001 - report the load failure
                broken.append(f"{name}: {error}")
        if broken:
            return _fail(
                "extensions",
                "; ".join(broken),
                "reinstall duckdb, or the bundled extensions",
            )
        if missing:
            return _warn(
                "extensions",
                f"not installed: {', '.join(missing)}",
                "duckdb-vectors index (installs them on first use)",
            )
        return _ok("extensions", ", ".join(name for name, _ in EXTENSIONS))
    finally:
        connection.close()


def _fetch_fix(settings: Settings, folder: str | None) -> str:
    model = settings.backend.partition(":")[2] or "MODEL"
    target = folder or "DIR"
    return f"duckdb-vectors fetch-models {model} --to {target}"


def embedder_finding(settings: Settings) -> Finding:
    """The embeddings model, and its files when it is local and offline."""
    from duckdb_vectors.embedders.base import ModelLocation, files_under
    from duckdb_vectors.embedders.registry import canonical_embeddings, resolve_embedder

    try:
        resolve_embedder(settings.backend, settings.embedder_attributes)
    except Exception as error:  # noqa: BLE001 - an unknown provider is a finding
        return _fail(
            "embedder",
            str(error),
            "fix embeddings.model, or `uv sync --extra <provider>`",
        )
    location = ModelLocation.resolve(settings.embedder_attributes)
    name = canonical_embeddings(settings.backend).partition(":")[0]
    if name not in _LOCAL_PREFIXES:
        return _ok("embedder", settings.backend)
    if not location.folder:
        if location.offline:
            return _warn(
                "embedder",
                f"{settings.backend}: offline without a model folder",
                "set embeddings.models_folder",
            )
        return _ok("embedder", f"{settings.backend}, offline model folder not set")
    if files_under(location.folder):
        return _ok("embedder", f"{settings.backend}, model files present")
    if location.offline:
        return _fail(
            "embedder",
            f"{settings.backend}: no model files under {location.folder}",
            _fetch_fix(settings, location.folder),
        )
    return _warn(
        "embedder",
        f"{settings.backend}: model folder {location.folder} is empty",
        _fetch_fix(settings, location.folder),
    )


class _ReadOnlyState:
    """The ``read_state`` of a read-only connection, for ``read_index_job``."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def read_state(self, key: str) -> str | None:
        import duckdb

        try:
            row = self._connection.execute(
                "SELECT value FROM index_state WHERE key = ?", [key]
            ).fetchone()
        except duckdb.Error:
            return None
        return None if row is None else str(row[0])


def _configured_embedder(settings: Settings) -> Any | None:
    """The configured embedder, not loaded, or ``None`` when it does not resolve."""
    from duckdb_vectors.embedders.registry import resolve_embedder

    try:
        return resolve_embedder(settings.backend, settings.embedder_attributes)
    except Exception:  # noqa: BLE001 - the embedder finding reports the error
        return None


def _job_finding(job: "IndexJob") -> Finding:
    """The last index job: only a failed or stale record deserves a warning."""
    error = f": {job.error}" if job.error else ""
    if job.status in {"succeeded", "cancelled"}:
        return _ok("index_job", job.status)
    if job.status == "running":
        return _warn(
            "index_job",
            f"running{error}",
            "wait, or re-run `duckdb-vectors index` if no process is running",
        )
    return _warn(
        "index_job",
        f"{job.status}{error}",
        "duckdb-vectors index",
    )


def database_findings(settings: Settings) -> tuple[Finding, Finding]:
    """The database file, schema, dimensions and lock, and the index job."""
    import duckdb

    from duckdb_vectors import provenance, schema
    from duckdb_vectors.extensions import connect
    from duckdb_vectors.indexer import read_index_job
    from duckdb_vectors.store import DatabaseLockedError, open_when_free

    path = Path(settings.db_path).expanduser()
    if not path.exists():
        return (
            _warn("database", f"{path} does not exist yet", "duckdb-vectors index"),
            _ok("index_job", "no database yet"),
        )
    try:
        connection = open_when_free(
            lambda: connect(str(path), read_only=True),
            str(path),
            PROBE_TIMEOUT,
            read_only=True,
        )
    except DatabaseLockedError:
        return (
            _warn(
                "database",
                f"{path} is locked by another process",
                "close the other process, or raise lock_timeout",
            ),
            _warn("index_job", "not read: the database is locked"),
        )
    except Exception as error:  # noqa: BLE001 - an unreadable file is a finding
        return (
            _fail("database", f"{path}: {error}", "check the file, then re-index"),
            _fail("index_job", "not read: the database failed to open"),
        )
    try:
        try:
            schema.require_supported(connection, str(path))
        except schema.NewerSchemaError as error:
            return (
                _fail("database", str(error), "upgrade duckdb-vectors"),
                _fail("index_job", "not read: the database is newer"),
            )
        try:
            counted = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()
            chunks = int(counted[0]) if counted else 0
            stored = provenance.stored_dimensions(connection)
            record = provenance.read(connection)
        except duckdb.Error as error:
            return (
                _fail(
                    "database",
                    f"{path}: not a duckdb-vectors database ({error})",
                    "duckdb-vectors index",
                ),
                _ok("index_job", "not read: no schema"),
            )
        embedder = _configured_embedder(settings)
        configured = getattr(embedder, "known_dimensions", None)
        difference = (
            provenance.mismatch(record, stored, embedder.model_identifier, configured)
            if embedder is not None and chunks  # an empty file fits any model
            else None
        )
        if difference is not None:
            same_width = configured is None or stored == configured
            database = _fail(
                "database",
                f"{path}: {difference}",
                "set the embeddings to the model that built it, or "
                + ("" if same_width else "delete the file and ")
                + "run `duckdb-vectors index`",
            )
        elif stored is None or configured is None:
            database = _ok(
                "database",
                f"{path}, {chunks} chunks, dimensions not verified",
            )
        else:
            database = _ok("database", f"{path}, {chunks} chunks, {stored} dimensions")
        job = read_index_job(_ReadOnlyState(connection))
        job_finding = (
            _ok("index_job", "no job recorded") if job is None else _job_finding(job)
        )
        return database, job_finding
    finally:
        connection.close()


def manifest_finding(manifest: Manifest | None, error: str | None) -> Finding:
    """The manifest, its parse, and the paths it resolves."""
    if error is not None:
        return _fail(
            "manifest", error, "fix .duckdb-vectors.yaml, or `duckdb-vectors init`"
        )
    if manifest is None:
        return _warn(
            "manifest",
            "none found; settings come from flags, environment and defaults",
            "duckdb-vectors init",
        )
    try:
        manifest.require_batch()
    except ManifestError as batch_error:
        return _fail("manifest", str(batch_error), "set the variable, or drop batch")
    missing: list[str] = []
    for label, value in (
        ("pages", manifest.pages),
        ("database", manifest.database),
        ("work", manifest.work),
    ):
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = manifest.folder / path
        if label == "pages" and not path.is_dir():
            missing.append(f"pages {path}")
        elif label != "pages" and not path.parent.is_dir():
            missing.append(f"{label} parent {path.parent}")
    if missing:
        return _fail(
            "manifest",
            f"{manifest.path}: missing {', '.join(missing)}",
            "fix its paths",
        )
    return _ok("manifest", str(manifest.path))


def work_finding(work: Path) -> Finding:
    """The work folder: writable, or creatable by its parent."""
    if work.is_dir():
        if os.access(work, os.W_OK):
            return _ok("work", f"{work} is writable")
        return _fail("work", f"{work} is not writable", f"chmod u+w {work}")
    parent = work.parent
    if parent.is_dir() and os.access(parent, os.W_OK):
        return _warn("work", f"{work} does not exist yet", "it is created on first use")
    return _fail("work", f"{parent} is missing or not writable", f"mkdir -p {parent}")


def annotations_finding(
    ctx: typer.Context, settings: Settings, manifest: Manifest | None
) -> Finding:
    """The pages with a missing or stale annotation."""
    if manifest is None:
        return _warn("annotations", "no manifest; no pages to inspect")
    from duckdb_vectors.annotation.annotate import stale_pages
    from duckdb_vectors.cli._common import not_annotated

    folder = Path(resolve_setting("pages", None, manifest).value).expanduser()
    if not folder.is_dir():
        return _fail("annotations", f"{folder}: pages folder not found", "fix pages")
    try:
        stale = stale_pages(folder, exclude=not_annotated(ctx, settings))
    except Exception as error:  # noqa: BLE001 - an unreadable page is a finding
        return _fail("annotations", str(error), "check the pages folder")
    if stale:
        pages = "page" if len(stale) == 1 else "pages"
        return _warn(
            "annotations",
            f"{len(stale)} {pages} with missing or stale annotations",
            "duckdb-vectors annotate",
        )
    return _ok("annotations", "up to date")


def memory_findings(manifest: Manifest | None) -> list[Finding]:
    """The notes of the memory, and the history of their files.

    Nothing when the manifest has no memory. The files are read, not the index.
    """
    if manifest is None or manifest.memory is None:
        return []
    from duckdb_vectors.memory import MemoryRefusedError, memory_place

    try:
        pages, folder = memory_place(manifest)
    except MemoryRefusedError as error:
        return [_fail("memory", str(error), "fix memory.folder, or the rule")]
    findings = [_notes_finding(pages, folder)]
    if manifest.memory.write:
        versioned = any((parent / ".git").exists() for parent in folder.parents)
        findings.append(
            _ok("memory_history", "under version control")
            if versioned
            else _warn(
                "memory_history",
                "agents write notes, and no change can be reviewed or undone: "
                f"{folder} is not under version control",
                f"git init {pages}",
            )
        )
    return findings


def _notes_finding(pages: Path, folder: Path) -> Finding:
    """What a person must repair in the notes."""
    from duckdb_vectors.chunkers.notes import NoteChunker
    from duckdb_vectors.indexing import list_files
    from duckdb_vectors.notes import InvalidNoteError, Note, read_note

    chunker = NoteChunker(folder)
    notes: dict[str, list[Note]] = {}
    problems: list[str] = []
    for path in list_files(folder) if folder.is_dir() else []:
        if not chunker.handles(path):
            continue
        name = path.relative_to(pages).as_posix()
        try:
            note = read_note(path, name).note
        except (InvalidNoteError, OSError) as error:
            problems.append(f"{name} is not a note ({error})")
            continue
        notes.setdefault(note.id, []).append(note)
    for note_id, held in notes.items():
        if len(held) > 1:
            files = " and ".join(note.locator for note in held)
            problems.append(f"the id {note_id} is in {files}")
        for note in held:
            for target in note.links.targets():
                if target not in notes:
                    problems.append(f"{note.locator} links to {target}, not found")
                elif target in note.links.supersedes and any(
                    old.status == "active" for old in notes[target]
                ):
                    problems.append(f"{target} is active, and {note_id} supersedes it")
    count = sum(len(held) for held in notes.values())
    if not problems:
        return _ok("memory", f"{count} notes in {folder}")
    shown = "; ".join(problems[:5])
    more = f"; and {len(problems) - 5} more" if len(problems) > 5 else ""
    return _warn(
        "memory", f"{count} notes, {shown}{more}", "correct these files, then index"
    )


def mcp_finding() -> Finding:
    """The executable that agents launch as ``duckdb-vectors mcp``."""
    found = shutil.which("duckdb-vectors") or shutil.which("dv")
    if found:
        return _ok("mcp", found)
    return _warn(
        "mcp",
        "duckdb-vectors is not on PATH",
        "uv sync (or pip install -e .) so agents can run `duckdb-vectors mcp`",
    )


@app.command()
def doctor(
    ctx: typer.Context,
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: DoctorFormat = OUTPUT_OPTION,
) -> None:
    """Check the installation and the knowledge base, and say what to fix.

    It probes the Python and DuckDB runtime, the extensions, the embedder and
    its model files, the database file, schema, dimensions and lock, the
    manifest and its paths, the work folder, the last index job, the
    annotations, the notes of the memory and the MCP command. Each finding
    carries a one-line fix, the command is read-only, and it exits 1 only when a
    check fails.
    """
    try:
        manifest: Manifest | None = state_of(ctx).manifest()
        manifest_error: str | None = None
    except ManifestError as error:
        manifest, manifest_error = None, str(error)
    if manifest_error is None:
        settings = settings_for(ctx, first(database, db), first(embeddings, backend))
        work = work_of(ctx)
    else:
        try:
            settings = Settings(
                db_path=first(database, db), embeddings=first(embeddings, backend)
            )
        except ValueError as error:
            raise typer.BadParameter(str(error)) from error
        work = Path(resolve_setting("work").value).expanduser()
    database_finding, job_finding = database_findings(settings)
    findings = [
        python_finding(),
        duckdb_finding(),
        extensions_finding(),
        embedder_finding(settings),
        database_finding,
        manifest_finding(manifest, manifest_error),
        work_finding(work),
        job_finding,
        annotations_finding(ctx, settings, manifest),
        *memory_findings(manifest),
        mcp_finding(),
    ]
    if output is DoctorFormat.table:
        typer.echo(render(findings))
    else:
        emit(
            [finding.model_dump(mode="json") for finding in findings],
            OutputFormat(output.value),
        )
    exit_with(1 if any(finding.status is Status.fail for finding in findings) else 0)
