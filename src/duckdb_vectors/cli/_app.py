"""The Typer application and its root callback."""

import importlib.metadata

import typer

from duckdb_vectors.cli._common import State

app = typer.Typer(
    help=(
        "One command line for a whole knowledge base: pages, database, "
        "annotations, questions and evaluation, driven by an optional "
        ".duckdb-vectors.yaml manifest."
    ),
    no_args_is_help=True,
    add_completion=False,
)


def _version() -> str:
    """Return the installed, tag-derived package version."""
    try:
        return importlib.metadata.version("duckdb-vectors")
    except importlib.metadata.PackageNotFoundError:
        return "0.0.0+unknown"


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(_version())
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    manifest: str | None = typer.Option(
        None,
        "--manifest",
        help=(
            "A manifest file, or a folder that holds .duckdb-vectors.yaml. "
            "Default: DUCKDB_VECTORS_MANIFEST, then a walk up from this folder."
        ),
    ),
    version: bool = typer.Option(
        None,
        "--version",
        is_eager=True,
        help="Show the version and exit.",
        callback=_version_callback,
    ),
) -> None:
    """One command line for a whole knowledge base."""
    ctx.obj = State(manifest_flag=manifest)
