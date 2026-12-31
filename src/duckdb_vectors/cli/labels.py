"""``assign-labels``: give an approved label to sections or documents."""

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    DATABASE_OPTION,
    EMBEDDINGS_OPTION,
    OUTPUT_OPTION,
    OutputFormat,
    emit,
    say,
    settings_for,
    usage_errors,
)


@app.command("assign-labels")
def assign_labels(
    ctx: typer.Context,
    label: str = typer.Argument(
        ..., help="A topic, or the id of a concept, of the vocabulary."
    ),
    group: str | None = typer.Option(
        None, "--group", help="A cluster of explore, such as corpus/3."
    ),
    targets: list[str] | None = typer.Option(
        None,
        "--target",
        help="A document, such as file://leave.md, or a section of it, "
        "locator#section_path. Repeat it; give this or --group.",
    ),
    exclude: list[str] | None = typer.Option(
        None, "--exclude", help="A member to leave out, written as --target. Repeat it."
    ),
    share: float | None = typer.Option(
        None,
        "--share",
        help="Part of the group to label, the sections that fit best (default 0.25).",
    ),
    remove: bool = typer.Option(
        False, "--remove", help="Take the label away; only one given by this command."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would change, and write nothing."
    ),
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Give a label of the vocabulary to a cluster, documents or sections.

    The label is written next to the documents, which do not change, and filters
    see it after the next index. Start with --dry-run: it shows examples, down to
    the weakest section. Then run the same command without it, since another
    share or another exclusion selects other sections.
    """
    from duckdb_vectors.labelling import assign_labels as assign
    from duckdb_vectors.store import VectorStore

    settings = settings_for(ctx, database, embeddings)
    with usage_errors(), VectorStore(settings=settings) as store:
        answer = assign(
            store,
            label,
            group=group,
            targets=targets or None,
            exclude=exclude or None,
            share=share,
            remove=remove,
            dry_run=dry_run,
        )
    if answer.written:
        say("run duckdb-vectors index: filters do not see this change yet")
    emit(answer.model_dump(), output)
