"""The question workflow, in order: from ``generate-questions`` to ``score-audit``.

Each command reads and extends ``validation.json`` in the work folder. Steps are
never chained, so the cost of model calls stays explicit; a command that lacks an
input fails with the command that produces it.
"""

from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    NO_BATCH_OPTION,
    OUTPUT_OPTION,
    PREFIX_FIELDS_OPTION,
    SUFFIX_FIELDS_OPTION,
    WORK_OPTION,
    OutputFormat,
    annotation_model,
    batch_queue_for,
    chunking_of,
    emit,
    exit_with,
    manifest_prompt,
    pages_of,
    say,
    settings_for,
    state_of,
    usage_errors,
    work_of,
)

MODEL_OPTION = typer.Option(None, "--model", help="Generation model: provider:model.")


def _load(ctx: typer.Context, work: str | None, needed: str | None = None):
    """The validation set of the work folder, with what ``needed`` requires."""
    from duckdb_vectors.evaluation.validation import load_set

    folder = work_of(ctx, work)
    corpus = pages_of(ctx).name if state_of(ctx).manifest() else folder.name
    validation = load_set(folder, corpus=corpus)
    if needed == "questions" and not validation.items:
        raise typer.BadParameter(
            "no questions yet: run `duckdb-vectors generate-questions` or "
            "`duckdb-vectors import-questions FILE` first"
        )
    if needed == "pooled" and not any(item.pooled for item in validation.items):
        raise typer.BadParameter(
            "no pooled passages yet: run `duckdb-vectors pool-passages` first"
        )
    if needed == "judged" and not any(item.grades for item in validation.items):
        raise typer.BadParameter(
            "no judged passages yet: run `duckdb-vectors judge-passages` first"
        )
    return folder, validation


@app.command("generate-questions")
def generate_questions(
    ctx: typer.Context,
    local: int = typer.Option(
        0, "--local", help="Questions from single passages (a control stratum)."
    ),
    contextual: int = typer.Option(
        0,
        "--contextual",
        help="Questions from near-identical passages of different pages.",
    ),
    footnote: int = typer.Option(
        0,
        "--footnote",
        help="Questions from a passage and the footnote that it calls.",
    ),
    min_words: int = typer.Option(
        60, "--min-words", help="Shortest passage to write a question from."
    ),
    per_chunk: int = typer.Option(2, "--per-chunk", help="Questions per passage."),
    seed: int = typer.Option(0, "--seed", help="Seed of the sampling."),
    embeddings: str | None = typer.Option(
        None, "--embeddings", help="Embeddings model that mines contextual pairs."
    ),
    model: str | None = MODEL_OPTION,
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Write test questions with reference answers, from the pages.

    --local N writes questions from single passages; --contextual N from
    near-identical passages of different pages, so that only the page context
    tells them apart; --footnote N from a passage and the footnote that it
    calls. Build the questions before you write any tag or context.
    """
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.evaluation.support import chunk_folder
    from duckdb_vectors.generation import AnswerCache, Model

    if not local and not contextual and not footnote:
        raise typer.BadParameter("give --local N, --contextual N or --footnote N")
    spec, attributes = annotation_model(ctx, model)
    settings = settings_for(ctx, embeddings=embeddings)
    folder, validation = _load(ctx, work)
    pages = pages_of(ctx)
    manifest = state_of(ctx).manifest()
    v.set_min_words(min_words)
    with usage_errors():
        chunking = chunking_of(ctx)
        chunks = chunk_folder(pages, chunking.spec())
        generator = Model(spec, attributes=attributes)
        cache = AnswerCache(folder / "cache" / "validation", generator.usage)
        reports = {}
        if local:
            reports["local"] = v.generate_local(
                validation,
                chunks,
                generator,
                cache,
                local,
                per_chunk,
                seed,
                prompt=manifest_prompt(manifest, "generate-local-questions"),
            )
        if contextual:
            reports["contextual"] = v.generate_contextual(
                validation,
                pages,
                chunks,
                generator,
                cache,
                contextual,
                settings.backend,
                seed,
                prompt=manifest_prompt(manifest, "generate-contextual-questions"),
            )
        if footnote:
            reports["footnote"] = v.generate_footnote(
                validation,
                pages,
                chunks,
                generator,
                cache,
                footnote,
                seed,
                prompt=manifest_prompt(manifest, "generate-footnote-questions"),
            )
        reports["usage"] = generator.report()
        v.save_set(folder, validation)
    emit(reports, output)


@app.command("import-questions")
def import_questions(
    ctx: typer.Context,
    file: Path | None = typer.Argument(
        None, help="Text file with one question per line."
    ),
    source: Path | None = typer.Option(
        None,
        "--from",
        help="Work folder whose questions and split are copied, for another chunking.",
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Add real questions, one per line, from a text file.

    With --from WORK, copy instead the questions and the frozen split of another
    work folder into an empty one, without their pool, grades or golden passages,
    so that they are pooled and judged again for another chunking. Its cached
    answers are copied too, so a passage shared by both chunkings is judged once.
    """
    from duckdb_vectors.evaluation import validation as v

    folder, validation = _load(ctx, work)
    if (file is None) == (source is None):
        raise typer.BadParameter("give a FILE of questions or --from WORK")
    if source is not None:
        if not (source / "validation.json").is_file():
            raise typer.BadParameter(f"{source}: no validation.json")
        with usage_errors():
            report = v.import_set(validation, v.load_set(source))
        report["cached_answers"] = v.copy_cache(source, folder)
        v.save_set(folder, validation)
        emit(report, output)
        return
    assert file is not None
    if not file.is_file():
        raise typer.BadParameter(f"{file}: not a file")
    lines = file.read_text(encoding="utf-8").splitlines()
    report = v.import_queries(validation, lines)
    v.save_set(folder, validation)
    emit(report, output)


@app.command("split-questions")
def split_questions(
    ctx: typer.Context,
    dev_share: float = typer.Option(0.3, "--dev-share", help="Share of pages in dev."),
    seed: int = typer.Option(0, "--seed", help="Seed of the assignment."),
    force: bool = typer.Option(
        False, "--force", help="Change a frozen split; voids earlier test results."
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Freeze a dev/test split by page, with a digest."""
    from duckdb_vectors.evaluation import validation as v

    folder, validation = _load(ctx, work, "questions")
    with usage_errors():
        report = v.freeze_split(validation, dev_share, seed, force)
    v.save_set(folder, validation)
    emit(report, output)


@app.command("pool-passages")
def pool_passages(
    ctx: typer.Context,
    system: list[str] | None = typer.Option(
        None,
        "--system",
        help="Embeddings model of a search system. Repeat for several.",
    ),
    prefix_fields: list[str] | None = PREFIX_FIELDS_OPTION,
    suffix_fields: list[str] | None = SUFFIX_FIELDS_OPTION,
    depth: int = typer.Option(20, "--depth", help="Passages collected per system."),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Collect the top passages of several search systems for every question."""
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.evaluation.support import chunk_folder

    folder, validation = _load(ctx, work, "questions")
    settings = settings_for(
        ctx, prefix_fields=prefix_fields, suffix_fields=suffix_fields
    )
    systems = list(system or []) or (
        [settings.backend] if state_of(ctx).manifest() else list(v.DEFAULT_BACKENDS)
    )
    with usage_errors():
        chunks = chunk_folder(pages_of(ctx), chunking_of(ctx).spec())
        report = v.pool(
            validation,
            chunks,
            systems,
            settings.prefix_fields,
            depth,
            settings.suffix_fields,
        )
    v.save_set(folder, validation)
    emit(report, output)


@app.command("judge-passages")
def judge_passages(
    ctx: typer.Context,
    workers: int = typer.Option(8, "--workers", help="Parallel requests."),
    no_batch: bool = NO_BATCH_OPTION,
    model: str | None = MODEL_OPTION,
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Have the generation model grade every pooled passage 0, 1 or 2.

    The judge never sees a tag or a context. With a `batch` section and a
    bedrock: model, the requests run as batch jobs and the command exits with
    status 3 until they are done: run it again.
    """
    from duckdb_vectors.batch import Deferred, run_batched
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.evaluation.support import chunk_folder
    from duckdb_vectors.generation import AnswerCache, Model

    spec, attributes = annotation_model(ctx, model)
    folder, validation = _load(ctx, work, "pooled")
    chunks = chunk_folder(pages_of(ctx), chunking_of(ctx).spec())
    queue = batch_queue_for(ctx, spec, no_batch, folder)
    prompt = manifest_prompt(state_of(ctx).manifest(), "judge-passage-relevance")

    def run(active) -> dict:
        judge_model = Model(spec, batch=active, attributes=attributes)
        cache = AnswerCache(folder / "cache" / "validation", judge_model.usage)
        report = v.judge(validation, chunks, judge_model, cache, workers, prompt=prompt)
        if active is not None and active.deferred:
            raise Deferred("judge")
        report["usage"] = judge_model.report()
        return report

    with usage_errors():
        if queue is None:
            report: dict | None = run(None)
        else:
            manifest = state_of(ctx).manifest()
            batch = manifest.require_batch() if manifest else None
            assert batch is not None
            report, code = run_batched(
                queue,
                batch,
                run,
                default_region=attributes.get("region", "eu-central-1"),
            )
    if report is None:
        exit_with(code)
        return
    v.save_set(folder, validation)
    emit(report, output)


@app.command("audit-judge")
def audit_judge(
    ctx: typer.Context,
    size: int = typer.Option(200, "--size", help="Questions on the sheet."),
    seed: int = typer.Option(0, "--seed", help="Seed of the sample."),
    sheet: Path | None = typer.Option(None, "--sheet", help="Where to write it."),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Write a blind sheet of graded passages for a person to grade.

    The grades of the judge go to a key file next to the sheet: do not open it
    before grading.
    """
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.evaluation.support import chunk_folder, write_sheet

    folder, validation = _load(ctx, work, "judged")
    path = sheet or folder / "audit.yaml"
    key_file = path.with_name(path.stem + "-judge.yaml")
    chunks = chunk_folder(pages_of(ctx), chunking_of(ctx).spec())
    rows = v.audit_rows(validation, chunks, size, seed=seed)
    write_sheet(path, v.audit_sheet(rows), v.AUDIT_HEADER, v.AUDIT_HINTS)
    write_sheet(
        key_file,
        [{k: row[k] for k in ("item", "chunk", "judge_grade")} for row in rows],
        "The judge's grades of audit.yaml: do not open before grading.",
    )
    say(f"{len(rows)} rows written to {path} (key: {key_file})")
    emit({"rows": len(rows), "sheet": str(path), "key": str(key_file)}, output)


@app.command("score-audit")
def score_audit(
    ctx: typer.Context,
    sheet: Path | None = typer.Option(None, "--sheet", help="The graded sheet."),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Measure the agreement of the person with the judge (Cohen's kappa)."""
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.evaluation.support import read_sheet

    folder, validation = _load(ctx, work)
    path = sheet or folder / "audit.yaml"
    key_file = path.with_name(path.stem + "-judge.yaml")
    if not path.is_file() or not key_file.is_file():
        raise typer.BadParameter(
            f"{path} or {key_file} is missing: run `duckdb-vectors audit-judge` first"
        )
    graded = v.sheet_rows(read_sheet(path))
    judged = {(r["item"], r["chunk"]): r["judge_grade"] for r in read_sheet(key_file)}
    for row in graded:
        row["judge_grade"] = judged[(row["item"], row["chunk"])]
    report = v.agreement(graded)
    validation.log("kappa", **report)
    v.save_set(folder, validation)
    emit(report, output)
