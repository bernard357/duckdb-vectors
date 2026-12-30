"""``evaluate-retrieval``: score one projection scenario against the baseline."""

from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    BM25_OPTION,
    EMBEDDINGS_OPTION,
    OUTPUT_OPTION,
    PREFIX_FIELDS_OPTION,
    SUFFIX_FIELDS_OPTION,
    WORK_OPTION,
    OutputFormat,
    chunking_of,
    emit,
    files_of,
    pages_of,
    say,
    settings_for,
    usage_errors,
    work_of,
)


def scenario_name(manifest: Path | None, flags: bool) -> str:
    """The name of a scenario: the manifest stem, ``+flags`` when flags change it.

    With no manifest the name is ``flags``. The leading dot of
    ``.duckdb-vectors.yaml`` is dropped.
    """
    if manifest is None:
        return "flags"
    stem = manifest.name.removesuffix(".yaml").removesuffix(".yml").lstrip(".")
    return f"{stem}+flags" if flags else stem


@app.command("evaluate-retrieval")
def evaluate_retrieval(
    ctx: typer.Context,
    embeddings: str | None = EMBEDDINGS_OPTION,
    prefix_fields: list[str] | None = PREFIX_FIELDS_OPTION,
    suffix_fields: list[str] | None = SUFFIX_FIELDS_OPTION,
    bm25: bool | None = BM25_OPTION,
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
    reference_set: Path | None = typer.Option(
        None,
        "--reference-set",
        "--file",
        help="The questions to score (default: .questions-and-answers.yaml at "
        "the root of the pages, else validation.json of the work folder).",
    ),
    grades: str = typer.Option(
        "effective",
        "--grades",
        help="Grading channel: effective, human or agent.",
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Score one scenario against the baseline, on the judged questions.

    The questions come from --reference-set, else from .questions-and-answers.yaml
    at the root of the pages, else from validation.json of the work folder.
    Questions whose quotes left their page (stale) or that no chunk can match
    (unreachable) are left out and listed in the result.

    A scenario is the projection that `index` would use: prefix.fields,
    suffix.fields and bm25, from the flags, the environment, then the manifest
    given with --manifest. The baseline projects nothing. The scenario is
    compared with it per stratum, with a 95% paired bootstrap interval. Results
    go to results/ in the work folder, named after the manifest; compare two
    scenarios with compare-results.
    """
    from duckdb_vectors.evaluation import evaluate as ev

    if split not in ("dev", "test", "all"):
        raise typer.BadParameter("--split takes dev, test or all")
    folder = work_of(ctx, work)
    pages = pages_of(ctx)
    if reference_set is None and not (
        (pages / ev.FILE_NAME).is_file() or (folder / "validation.json").exists()
    ):
        raise typer.BadParameter(
            f"no questions yet: write {pages / ev.FILE_NAME}, or run "
            "`duckdb-vectors generate-questions` or "
            "`duckdb-vectors import-questions FILE`, then `split-questions`, "
            "`pool-passages` and `judge-passages`"
        )
    settings = settings_for(
        ctx,
        embeddings=embeddings,
        prefix_fields=prefix_fields,
        suffix_fields=suffix_fields,
        bm25=bm25,
    )
    scenario = ev.Scenario(
        name=scenario_name(
            settings.manifest.path if settings.manifest else None,
            bool(prefix_fields or suffix_fields or bm25 is not None),
        ),
        prefix_fields=settings.prefix_fields,
        suffix_fields=settings.suffix_fields,
        bm25=settings.bm25,
        skos_scheme=settings.skos_scheme,
    )
    with usage_errors():
        report, path = ev.evaluate_retrieval(
            pages,
            folder,
            settings.backend,
            scenario=scenario,
            split=split,
            strata=list(strata) if strata else None,
            top_k=tuple(top_k) if top_k else ev.DEFAULT_KS,
            index_dir=index_dir,
            time_embedding=time_embedding,
            results=results,
            chunker_spec=chunking_of(ctx).spec(),
            reference_set=reference_set,
            grades=grades,
            **files_of(ctx, settings),
        )
    say(ev.summary(report))
    emit(
        {
            "results": str(path),
            "queries": report["queries"],
            "split": split,
            "scenario": scenario.name,
            "git": report["git"],
            "questions_from": report["questions_from"],
            "excluded": report["excluded"],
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
