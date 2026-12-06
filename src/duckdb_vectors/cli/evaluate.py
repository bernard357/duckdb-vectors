"""``evaluate-retrieval``: score retrieval with and without the tags."""

from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    EMBEDDINGS_OPTION,
    OUTPUT_OPTION,
    WORK_OPTION,
    OutputFormat,
    chunking_of,
    emit,
    pages_of,
    say,
    settings_for,
    usage_errors,
    work_of,
)


@app.command("evaluate-retrieval")
def evaluate_retrieval(
    ctx: typer.Context,
    embeddings: str | None = EMBEDDINGS_OPTION,
    tags: list[str] | None = typer.Option(
        None, "--tags", help="An extra tag set, as NAME=spec;spec. Repeat."
    ),
    free_tags: bool = typer.Option(
        False,
        "--free-tags",
        help="Add the tag sets T, H, P, TH and TH<NAME> from the reserved keys.",
    ),
    placements: list[str] | None = typer.Option(
        None, "--placements", help="embedding, bm25 or both (default: all three)."
    ),
    index_dir: Path | None = typer.Option(
        None, "--index-dir", help="Keep one index per model and condition here."
    ),
    time_embedding: bool = typer.Option(
        False, "--time-embedding", help="Record the uncached time to embed."
    ),
    split: str = typer.Option("test", "--split", help="dev, test or all."),
    strata: list[str] | None = typer.Option(None, "--strata", help="Strata to score."),
    top_k: list[int] | None = typer.Option(None, "--top-k", help="Values of k."),
    results: Path | None = typer.Option(None, "--results", help="Result file."),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Score retrieval with and without the tags, on the judged questions.

    The baseline has no tags. Each tag set, and the tags.fields of the manifest,
    is measured in the embedding, in the keyword index and in both, and compared
    with the baseline per stratum, with a 95% paired bootstrap interval. Results
    go to results/ in the work folder.
    """
    from duckdb_vectors.evaluation import evaluate as ev

    if split not in ("dev", "test", "all"):
        raise typer.BadParameter("--split takes dev, test or all")
    folder = work_of(ctx, work)
    if not (folder / "validation.json").exists():
        raise typer.BadParameter(
            "no questions yet: run `duckdb-vectors generate-questions` or "
            "`duckdb-vectors import-questions FILE`, then `split-questions`, "
            "`pool-passages` and `judge-passages`"
        )
    settings = settings_for(ctx, embeddings=embeddings)
    chosen = tuple(placements or ev.PLACEMENTS)
    if not set(chosen) <= set(ev.PLACEMENTS):
        raise typer.BadParameter(f"--placements takes {', '.join(ev.PLACEMENTS)}")
    with usage_errors():
        report, path = ev.evaluate_retrieval(
            pages_of(ctx),
            folder,
            settings.backend,
            tag_specs=list(tags or []),
            free_tags=free_tags,
            split=split,
            strata=list(strata) if strata else None,
            top_k=tuple(top_k) if top_k else ev.DEFAULT_KS,
            placements=chosen,
            index_dir=index_dir,
            time_embedding=time_embedding,
            results=results,
            manifest_fields=settings.tag_fields,
            chunker_spec=chunking_of(ctx).spec(),
        )
    say(ev.summary(report))
    emit(
        {
            "results": str(path),
            "queries": report["queries"],
            "split": split,
            "git": report["git"],
        },
        output,
    )


@app.command("compare-results")
def compare_results(
    base: Path = typer.Argument(..., help="Result file of the reference run."),
    other: Path = typer.Argument(..., help="Result file of the other run."),
    k: str = typer.Option("10", "--k", help="The k of the summary."),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Compare two result files of evaluate-retrieval on the questions they share.

    Run evaluate-retrieval in two work folders that hold the same questions, for
    instance one per chunking, then compare the second with the first, per
    condition, mode, k and stratum, with a 95% paired bootstrap interval.
    """
    from duckdb_vectors.evaluation import evaluate as ev
    from duckdb_vectors.evaluation.support import read_json

    for path in (base, other):
        if not path.is_file():
            raise typer.BadParameter(f"{path}: not a file")
    with usage_errors():
        report = ev.compare_results(read_json(base), read_json(other))
    header = f"{'condition':24} {'mode':7} {'group':11} {'queries':>7}"
    lines = [f"{header} {'pass diff':>10}  95% interval"]
    for condition, modes in report["comparisons"].items():
        for mode, ks in modes.items():
            for group, row in ks.get(k, {}).items():
                low, high = row["pass"]["ci95"]
                lines.append(
                    f"{condition:24} {mode:7} {group:11} {row['queries']:7d} "
                    f"{row['pass']['difference']:10.3f}  [{low:.3f}, {high:.3f}]"
                )
    say("\n".join(lines))
    emit(report, output)
