"""Reference sets and campaigns: ``import-reference-set``,
``export-reference-set`` and ``evaluate-campaign``."""

from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    OUTPUT_OPTION,
    WORK_OPTION,
    OutputFormat,
    emit,
    exit_with,
    pages_of,
    say,
    settings_for,
    state_of,
    usage_errors,
    work_of,
)


@app.command("export-reference-set")
def export_reference_set(
    ctx: typer.Context,
    file: Path = typer.Argument(..., help="The reference set to write (YAML)."),
    licence: str = typer.Option(
        ...,
        "--licence",
        help="The licence of the questions and answers, such as CC-BY-4.0.",
    ),
    force: bool = typer.Option(False, "--force", help="Replace an existing file."),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Write the judged and split questions of the work folder as a reference set.

    The reference set is the portable form of validation.json: each question
    with its answer, stratum, split, validity and graded evidence, under a
    licence, with a digest. A question that is valid but has no golden passage
    is refused: judge it, or mark it invalid, first.
    """
    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.validation import load_set

    folder = work_of(ctx, work)
    if not (folder / "validation.json").is_file():
        raise typer.BadParameter(f"{folder}: no validation.json to export")
    if file.exists() and not force:
        say(f"{file} exists; nothing written. Replace it with --force")
        exit_with(1)
        return
    with usage_errors():
        reference = r.from_validation(load_set(folder), licence=licence)
    r.dump_reference_set(reference, file)
    say(f"wrote {file}")
    emit({"file": str(file), **reference.summary()}, output)


@app.command("import-reference-set")
def import_reference_set(
    ctx: typer.Context,
    file: Path = typer.Argument(..., help="The reference set to read (YAML)."),
    force: bool = typer.Option(
        False, "--force", help="Replace the questions of the work folder."
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Make a reference set the questions of the work folder.

    The set is checked first: every question rated, golden evidence for every
    valid one, known strata, a dev or test split. Its frozen split is kept as it
    is, so evaluate-retrieval scores exactly the questions of the file. Existing
    questions are never replaced without --force.
    """
    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.validation import save_set

    with usage_errors():
        reference = r.load_reference_set(file)
    folder = work_of(ctx, work)
    if (folder / "validation.json").exists() and not force:
        say(
            f"{folder / 'validation.json'} exists; nothing imported. "
            "Replace it with --force"
        )
        exit_with(1)
        return
    folder.mkdir(parents=True, exist_ok=True)
    with usage_errors():
        validation = r.to_validation(reference)
    save_set(folder, validation)
    say(f"imported {len(reference.questions)} questions into {folder}")
    emit({"work": str(folder), **reference.summary()}, output)


@app.command("check-questions-and-answers")
def check_questions_and_answers(
    ctx: typer.Context,
    file: Path | None = typer.Argument(
        None,
        help="The questions to check (default: .questions-and-answers.yaml at the "
        "root of the pages).",
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """List the questions whose quotes are no longer in their pages.

    Every golden quote must still be in the text of its page, front matter
    aside, after case and whitespace are normalized. The pages are read from
    the folder of the file. Nothing is indexed and nothing is scored. Exits
    with status 1 when a question is stale, so that CI can catch an edit that
    breaks the questions.
    """
    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.quotes import FILE_NAME, stale_questions

    path = file or pages_of(ctx) / FILE_NAME
    with usage_errors():
        reference = r.load_reference_set(path)
        if reference.version != 2:
            raise ValueError(
                f"{path} is a version 1 reference set: it names chunk ids and "
                "has no quotes to check"
            )
    stale = stale_questions(reference, path.parent)
    valid = sum(1 for question in reference.questions if question.valid)
    say(f"{len(stale)} stale of {valid} valid questions in {path}")
    emit({"file": str(path), "questions": valid, "stale": stale}, output)
    if stale:
        exit_with(1)


@app.command("evaluate-campaign")
def evaluate_campaign(
    ctx: typer.Context,
    reference_set: Path | None = typer.Option(
        None,
        "--reference-set",
        help="The reference set every scenario is scored on (default: "
        ".questions-and-answers.yaml at the root of the pages).",
    ),
    scenarios: Path = typer.Option(
        ..., "--scenarios", help="Folder of scenario manifests (*.yaml)."
    ),
    baseline: Path | None = typer.Option(
        None,
        "--baseline",
        help="Manifest of the baseline (default: the manifest in use). It sets "
        "pages, work, embeddings, chunking and annotation for every scenario.",
    ),
    index_dir: Path | None = typer.Option(
        None, "--index-dir", help="Keep one index per model and condition here."
    ),
    split: str = typer.Option("test", "--split", help="dev, test or all."),
    k: int = typer.Option(10, "--k", help="The k of the primary test."),
    results: Path | None = typer.Option(
        None, "--results", help="Folder of the result files and campaign.json."
    ),
    time_embedding: bool = typer.Option(
        False, "--time-embedding", help="Record the uncached time to embed."
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Score a folder of scenarios against one baseline, on one reference set.

    The baseline is indexed once. Each scenario is scored on the same questions
    and chunks, and one Holm correction is applied across the scenarios. A
    scenario that sets pages, work, embeddings, chunking or annotation to
    another value than the baseline is refused before anything runs. The run
    writes one result file per scenario and campaign.json, with the
    reference-set digest, the manifest digests and the git state.
    """
    from duckdb_vectors.evaluation import campaign as c
    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.quotes import FILE_NAME
    from duckdb_vectors.manifest import load_manifest

    if split not in ("dev", "test", "all"):
        raise typer.BadParameter("--split takes dev, test or all")
    with usage_errors():
        base = load_manifest(baseline) if baseline else state_of(ctx).manifest()
        if base is None:
            raise ValueError(
                "no baseline: pass --baseline FILE or --manifest FILE, a manifest "
                "that sets pages and embeddings"
            )
        if reference_set is None:
            reference_set = Path(base.pages) / FILE_NAME
            if not reference_set.is_file():
                raise ValueError(
                    f"no questions: give --reference-set, or write {reference_set}"
                )
        reference = r.load_reference_set(reference_set)
        if work:
            base.work = str(Path(work).expanduser().resolve())
        fallback = settings_for(ctx).skos_scheme if not baseline else None
        entries = c.entries_of(base, c.scenario_paths(scenarios), fallback)
        campaign, folder = c.run_campaign(
            reference,
            base,
            entries,
            split=split,
            k=str(k),
            index_dir=index_dir,
            results=results,
            time_embedding=time_embedding,
            reference_path=reference_set,
        )
    say(c.summary(campaign))
    emit(
        {
            "results": str(folder),
            "scenarios": [row["name"] for row in campaign["scenarios"]],
            "queries": campaign["queries"],
            "reference_digest": campaign["reference_set"]["digest"],
            "tests": campaign["tests"],
        },
        output,
    )
