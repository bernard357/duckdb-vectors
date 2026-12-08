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
from duckdb_vectors.cli import annotate  # isort: skip  # annotate, move-tags-to-*
from duckdb_vectors.cli import questions  # isort: skip  # the question workflow
from duckdb_vectors.cli import evaluate  # isort: skip  # evaluate-retrieval
from duckdb_vectors.cli import campaign  # isort: skip  # reference sets, campaigns

__all__ = [
    "annotate",
    "app",
    "assess",
    "campaign",
    "evaluate",
    "knowledge",
    "manage",
    "questions",
]
