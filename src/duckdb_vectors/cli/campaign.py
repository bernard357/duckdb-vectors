"""Question files and campaigns: ``lint-questions`` and ``evaluate-campaign``."""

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
    walk_of,
)


@app.command("lint-questions")
def lint_questions(
    ctx: typer.Context,
    file: Path | None = typer.Option(
        None,
        "--file",
        help="The questions to check (default: .questions-and-answers.yaml at the "
        "root of the pages).",
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Report every question that needs a review pass.

    Checks the structure, the unique ids, the split, the hash alignment, the
    quotes still present in the knowledge base, the grades and the golden
    evidence. Nothing is indexed and nothing is scored. Exits with status 1
    when a question has a problem, so CI catches an edit that breaks the file.
    """
    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.quotes import FILE_NAME, stale_questions

    path = file or pages_of(ctx) / FILE_NAME
    try:
        reference = r.load_reference_set(path)
    except r.ReferenceError as error:
        say(str(error))
        emit({"file": str(path), "error": str(error)}, output)
        exit_with(1)
        return
    stale = stale_questions(reference, path.parent, **walk_of(ctx))
    stale_hashes = r.rehash_questions(path, check=True)
    problems: list[str] = []
    for question in reference.questions:
        where = f"question {question.id}" if question.id else "a question"
        if not question.id:
            problems.append(f"{where}: no id (run review-questions)")
        if not question.split:
            problems.append(f"{where}: no split (run review-questions)")
        for evidence in question.evidence:
            if not evidence.grades:
                problems.append(f"{where}: a quote has no grade (run review-questions)")
        if question.evidence and not question.golden_quotes():
            problems.append(f"{where}: no quote graded {r.GOLDEN_GRADE} or more")
    report = {
        "file": str(path),
        "questions": len(reference.questions),
        "stale": stale,
        "hashes": stale_hashes,
        "problems": problems,
    }
    say(
        f"{len(reference.questions)} questions, {len(stale)} stale, "
        f"{len(stale_hashes)} stale hashes, {len(problems)} problems in {path}"
    )
    for row in stale_hashes:
        hint = (
            "review-questions"
            if row["before"]
            else "review-questions or hash-questions"
        )
        say(
            f"  {row['id'] or 'a question'}: hash {row['before']!r} -> "
            f"{row['after']} ({hint})"
        )
    for problem in problems:
        say(f"  {problem}")
    emit(report, output)
    if stale or stale_hashes or problems:
        exit_with(1)


@app.command("evaluate-campaign")
def evaluate_campaign(
    ctx: typer.Context,
    reference_set: Path | None = typer.Option(
        None,
        "--reference-set",
        "--file",
        help="The questions every scenario is scored on (default: "
        ".questions-and-answers.yaml at the root of the pages).",
    ),
    scenarios: Path = typer.Option(
        ..., "--scenarios", help="Folder of scenario manifests (*.yaml)."
    ),
    baseline: Path | None = typer.Option(
        None,
        "--baseline",
        help="Manifest of the baseline (default: the manifest in use). It sets "
        "pages, work, embeddings, chunking, indexing, recursive and annotation for "
        "every scenario.",
    ),
    index_dir: Path | None = typer.Option(
        None, "--index-dir", help="Keep one index per model and condition here."
    ),
    split: str = typer.Option("test", "--split", help="dev, test or all."),
    k: int = typer.Option(10, "--k", help="The k of the primary test."),
    grades: str = typer.Option(
        "effective",
        "--grades",
        help="Grading channel: effective, human or agent.",
    ),
    results: Path | None = typer.Option(
        None, "--results", help="Folder of the result files and campaign.json."
    ),
    time_embedding: bool = typer.Option(
        False, "--time-embedding", help="Record the uncached time to embed."
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Score a folder of scenarios against one baseline, on one question file.

    The baseline is indexed once. Each scenario is scored on the same questions
    and chunks, and one Holm correction is applied across the scenarios. A
    scenario that sets pages, work, embeddings, chunking, indexing, recursive or
    annotation to another value than the baseline is refused before anything
    runs. The run
    writes one result file per scenario and campaign.json, with the question
    digest, the manifest digests and the git state.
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
            channel=grades,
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
