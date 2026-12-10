"""``sql`` runs SQL over a knowledge base, with no ``duckdb`` binary needed.

It runs a statement given on the command line, or one named after a file of the
``.sql`` folder of the pages, else of the reference statements. ``--check``
turns the ``check-*`` statements into quality gates for a CI pipeline: each row
is a finding, and any finding exits 1. The database is opened read-only.
"""

import csv
import json
import sys
from enum import StrEnum
from pathlib import Path

import typer
import yaml

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import DATABASE_OPTION, say, state_of, usage_errors
from duckdb_vectors.config import resolve_setting

_CELL_WIDTH = 80


class SqlFormat(StrEnum):
    """Output formats of ``sql``: a Markdown table by default."""

    table = "table"
    csv = "csv"
    json = "json"
    yaml = "yaml"


def _folder_of(ctx: typer.Context, folder: str | None) -> Path:
    """The ``.sql`` folder: the flag, else the pages of the manifest, else here."""
    from duckdb_vectors.statements import SQL_FOLDER_NAME

    if folder:
        return Path(folder).expanduser()
    manifest = state_of(ctx).manifest()
    root = manifest.vocabulary_folder if manifest is not None else Path.cwd()
    return root / SQL_FOLDER_NAME


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    text = " ".join(text.split()).replace("|", "\\|")
    return text if len(text) <= _CELL_WIDTH else text[: _CELL_WIDTH - 1] + "…"


def _table(columns: list[str], rows: list[list]) -> str:
    lines = [
        "| " + " | ".join(_cell(c) for c in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _plain(data: object) -> object:
    """Dates, decimals and other values as JSON and YAML can write them."""
    return json.loads(json.dumps(data, default=str))


def _records(columns: list[str], rows: list[list]) -> list[dict]:
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _print(data: object, output: SqlFormat) -> None:
    if output is SqlFormat.yaml:
        typer.echo(
            yaml.safe_dump(_plain(data), sort_keys=False, allow_unicode=True).rstrip()
        )
    else:
        typer.echo(json.dumps(_plain(data), indent=2, ensure_ascii=False))


def _show(columns: list[str], rows: list[list], output: SqlFormat) -> None:
    if output is SqlFormat.table:
        if columns:
            typer.echo(_table(columns, rows))
        say(f"({_count(len(rows), 'row')})")
    elif output is SqlFormat.csv:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)
    else:
        _print(_records(columns, rows), output)


@app.command("sql")
def sql(
    ctx: typer.Context,
    statement: str | None = typer.Argument(
        None,
        help="SQL text, or the name of a statement of the .sql folder or of the "
        "reference statements, such as documents or check-empty-chunks.",
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Run as quality gates: the named statement, else every check-* "
        "statement. A row is a finding; any finding exits 1.",
    ),
    list_: bool = typer.Option(
        False, "--list", help="List the statements, local and reference."
    ),
    init: bool = typer.Option(
        False, "--init", help="Copy the reference statements into the .sql folder."
    ),
    force: bool = typer.Option(
        False, "--force", help="With --init, overwrite the files already there."
    ),
    folder: str | None = typer.Option(
        None,
        "--folder",
        help="The folder of local statements (default: .sql at the root of "
        "the pages, else in this folder).",
    ),
    database: str | None = DATABASE_OPTION,
    output: SqlFormat = typer.Option(
        SqlFormat.table, "--format", help="table (Markdown), csv, json or yaml."
    ),
) -> None:
    """Run SQL over the knowledge base, read-only.

    Query the kb_* views (kb_chunks, kb_documents, kb_annotations, kb_topics,
    kb_subjects, kb_projection) or the tables. With --check, the statements
    become quality gates for a CI pipeline.
    """
    from duckdb_vectors import statements as sql_statements

    local = _folder_of(ctx, folder)
    if init:
        try:
            written = sql_statements.copy_references(local, force=force)
        except FileNotFoundError as error:
            say(f"error: {error}")
            raise typer.Exit(2) from error
        say(f"wrote {len(written)} statements to {local}")
        return
    known = sql_statements.available(local)
    if list_:
        listing = [
            {
                "name": s.name,
                "check": s.check,
                "origin": s.origin,
                "description": s.description,
            }
            for s in known.values()
        ]
        if output in (SqlFormat.json, SqlFormat.yaml):
            _print(listing, output)
        else:
            columns = ["name", "check", "origin", "description"]
            _show(columns, [[item[c] for c in columns] for item in listing], output)
        return

    if statement is not None and sql_statements.is_name(statement):
        if statement not in known:
            say(f"error: no statement named {statement!r}; known: {', '.join(known)}")
            raise typer.Exit(2)
        chosen = [known[statement]]
    elif statement is not None:
        chosen = []
    elif check:
        chosen = sql_statements.checks(local)
    else:
        raise typer.BadParameter("give a statement, or use --list, --check or --init")

    with usage_errors():
        manifest = state_of(ctx).manifest()
    db_path = str(resolve_setting("database", database, manifest).value)
    try:
        con = sql_statements.connect(db_path)
    except (FileNotFoundError, OSError) as error:
        say(f"error: {error}")
        raise typer.Exit(2) from error
    except Exception as error:  # duckdb.Error, such as a lock held by a writer
        say(f"error: cannot open {db_path}: {error}")
        raise typer.Exit(2) from error
    try:
        if check:
            _run_checks(con, chosen, output)
        else:
            text = chosen[0].text if chosen else str(statement)
            result = _run_one(con, text)
            _show(result.columns, result.rows, output)
    finally:
        con.close()


def _run_one(con, text: str):
    import duckdb

    from duckdb_vectors.statements import run

    try:
        return run(con, text)
    except duckdb.Error as error:
        say(f"error: {error}")
        raise typer.Exit(2) from error


def _run_checks(con, chosen: list, output: SqlFormat) -> None:
    report = []
    for statement in chosen:
        result = _run_one(con, statement.text)
        passed = not result.rows
        say(
            f"PASS {statement.name}"
            if passed
            else f"FAIL {statement.name}: {_count(len(result.rows), 'finding')}"
            f" - {statement.description}"
        )
        report.append(
            {
                "name": statement.name,
                "description": statement.description,
                "origin": statement.origin,
                "passed": passed,
                "findings": len(result.rows),
                "rows": _records(result.columns, result.rows),
            }
        )
        if not passed and output is SqlFormat.table:
            typer.echo(f"\n{statement.name}: {statement.description}\n")
            typer.echo(_table(result.columns, result.rows))
    failed = sum(1 for item in report if not item["passed"])
    say(f"{len(report) - failed} passed, {failed} failed")
    if output in (SqlFormat.json, SqlFormat.yaml):
        _print(report, output)
    elif output is SqlFormat.csv:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["name", "passed", "findings", "description"])
        writer.writerows(
            [i["name"], i["passed"], i["findings"], i["description"]] for i in report
        )
    if failed:
        raise typer.Exit(1)
