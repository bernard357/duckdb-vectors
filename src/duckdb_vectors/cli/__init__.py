"""The ``duckdb-vectors`` command line: one flat list of commands.

``app`` is the Typer application behind the console script. The commands are
registered in the order of the procedure that they serve, so that
``duckdb-vectors --help`` reads as the procedure itself. Heavy imports stay
inside the commands.
"""

from duckdb_vectors.cli._app import app

from duckdb_vectors.cli import manage  # isort: skip  # init, config
from duckdb_vectors.cli import assess  # isort: skip  # assess-skos, assess-topics
from duckdb_vectors.cli import knowledge  # isort: skip  # status, index, search...
from duckdb_vectors.cli import doctor  # isort: skip  # doctor
from duckdb_vectors.cli import sql  # isort: skip  # SQL and quality gates
from duckdb_vectors.cli import annotate  # isort: skip  # annotate, move-tags-to-*
from duckdb_vectors.cli import questions  # isort: skip  # the question workflow
from duckdb_vectors.cli import evaluate  # isort: skip  # evaluate-retrieval
from duckdb_vectors.cli import campaign  # isort: skip  # reference sets, campaigns


def main(prog_name: str | None = None) -> None:
    """Run the command line; a model missing in offline mode exits 1, plainly.

    The console script calls this rather than ``app`` so that the message of
    :class:`~duckdb_vectors.embedders.base.ModelNotAvailableError` reaches the
    user with no traceback, whichever command needed the model. A packaged
    install passes ``prog_name`` so that the help names the command it typed.
    """
    import typer

    from duckdb_vectors.embedders.base import ModelNotAvailableError

    try:
        app(prog_name=prog_name)
    except ModelNotAvailableError as error:
        typer.echo(f"error: {error}", err=True)
        raise SystemExit(1) from error


__all__ = [
    "annotate",
    "app",
    "assess",
    "campaign",
    "doctor",
    "evaluate",
    "knowledge",
    "main",
    "manage",
    "questions",
    "sql",
]
