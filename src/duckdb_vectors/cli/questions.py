"""The question workflow, in order: from ``generate-questions`` to ``score-audit``.

Each command reads and extends ``validation.json`` in the work folder. Steps are
never chained, so the cost of model calls stays explicit; a command that lacks an
input fails with the command that produces it.
"""

from pathlib import Path

import typer

from duckdb_vectors import locator as locators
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
    files_of,
    manifest_prompt,
    pages_of,
    say,
    settings_for,
    state_of,
    usage_errors,
    walk_of,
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
    file: Path | None = typer.Option(
        None,
        "--file",
        help="Also append the new questions to this questions file.",
    ),
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Write test questions with reference answers, from the pages.

    --local N writes questions from single passages; --contextual N from
    near-identical passages of different pages, so that only the page context
    tells them apart; --footnote N from a passage and the footnote that it
    calls. Build the questions before you write any tag or context. With
    --file, the new questions are also appended to the questions file, quotes
    included, and a question already in the file is skipped.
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
    start = len(validation.items)
    with usage_errors():
        chunking = chunking_of(ctx)
        chunks = chunk_folder(pages, chunking.spec(), **files_of(ctx))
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
        if file is not None:
            reports["file"] = _append_generated(
                file, validation.items[start:], chunks, pages
            )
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
        chunks = chunk_folder(pages_of(ctx), chunking_of(ctx).spec(), **files_of(ctx))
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
    chunks = chunk_folder(pages_of(ctx), chunking_of(ctx).spec(), **files_of(ctx))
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
    chunks = chunk_folder(pages_of(ctx), chunking_of(ctx).spec(), **files_of(ctx))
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


FILE_OPTION = typer.Option(
    None,
    "--file",
    help="The questions file (default: .questions-and-answers.yaml of the pages).",
)


def _question_file(ctx: typer.Context, file: Path | None) -> Path:
    from duckdb_vectors.evaluation.quotes import FILE_NAME

    return file or pages_of(ctx) / FILE_NAME


def _open_search(ctx: typer.Context, pages: Path):
    """A temporary index of the pages, and the directory that owns it."""
    import tempfile

    from duckdb_vectors.embedders.registry import resolve_embedder
    from duckdb_vectors.evaluation.evaluate import Scenario, open_index

    settings = settings_for(ctx)
    directory = tempfile.TemporaryDirectory()
    store = open_index(
        pages,
        Path(directory.name) / "index.duckdb",
        settings.backend,
        Scenario(),
        resolve_embedder(settings.backend),
        chunking_of(ctx).spec(),
        **files_of(ctx, settings),
    )
    return directory, store


def _suggest(store, pages: Path, question, limit: int = 5) -> list:
    """Quotes of the best passages for a question, as evidence without grades.

    A quote that is not in the page text is dropped: a suggestion must be
    grounded, or it would come back as a stale question.
    """
    from duckdb_vectors.evaluation.quotes import best_quote, normalize, page_body
    from duckdb_vectors.evaluation.reference import Evidence

    bodies: dict[str, str] = {}
    found = []
    seen = set()
    for hit in store.query(question.question, top_k=limit):
        page = hit.chunk.locator
        if page not in bodies:
            bodies[page] = normalize(page_body(pages / locators.local_path(page)))
        quote, _ = best_quote(hit.chunk.text, question.answer, bodies[page])
        if quote and quote not in seen and normalize(quote) in bodies[page]:
            seen.add(quote)
            found.append(Evidence(page=page, quote=quote))
    return found


def _judge(ctx: typer.Context, model: str | None):
    from duckdb_vectors.generation import Model
    from duckdb_vectors.generation.prompts import prompt_for

    spec, attributes = annotation_model(ctx, model)
    judge = Model(spec, attributes=attributes)
    return judge, prompt_for("judge-passage-relevance", None)


def _grade_agent(judge, prompt, question) -> int:
    """Grade the ungraded evidence of a question with the agent channel."""
    from duckdb_vectors.evaluation.validation import JUDGE_TOKENS, judge_answer

    graded = 0
    for evidence in question.evidence:
        if "agent" in evidence.grades:
            continue
        values = {
            "question": question.question,
            "answer": question.answer,
            "page": evidence.page,
            "passage": evidence.quote,
        }
        raw = judge.text(prompt.system, prompt.render(**values), JUDGE_TOKENS)
        evidence.grades["agent"] = int(judge_answer(raw).get("grade", 0))
        graded += 1
    return graded


@app.command("review-questions")
def review_questions(
    ctx: typer.Context,
    file: Path | None = FILE_OPTION,
    dev_share: float = typer.Option(0.3, "--dev-share", help="Share of pages in dev."),
    seed: int = typer.Option(0, "--seed", help="Seed of the split."),
    drift: bool = typer.Option(
        False,
        "--stale",
        help=(
            "Drop the stale quotes, and recreate the evidence when no "
            "golden quote is left."
        ),
    ),
    model: str | None = MODEL_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Fill what is missing in the questions file; refresh stale evidence.

    A question whose hash no longer matches its text or quotes has its evidence
    recreated. A missing hash is computed without touching the evidence.
    Missing quotes, agent grades, ids and splits are added, never replaced.
    With --stale, a quote that left the pages is dropped, and a question left
    with no golden quote is recreated, so page drift does not leave dead
    evidence behind.
    """
    from uuid import uuid4

    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.validation import assign_split

    path = _question_file(ctx, file)
    with usage_errors():
        reference = r.load_reference_set(path)
    stale = []
    repaired: list[str] = []
    for question in reference.questions:
        wanted = r.content_hash(question.question, question.quotes)
        if not question.hash:
            question.hash = wanted
        elif question.hash != wanted:
            stale.append(question)
            question.evidence = []
            question.hash = wanted
    if drift:
        from duckdb_vectors.evaluation.quotes import Pages

        bodies = Pages(pages_of(ctx), **walk_of(ctx))
        for question in reference.questions:
            kept = [
                evidence
                for evidence in question.evidence
                if evidence.grade() < r.GOLDEN_GRADE or bodies.has(evidence)
            ]
            if len(kept) == len(question.evidence):
                continue
            question.evidence = kept
            if question.golden_quotes():
                repaired.append(question.id)
            else:
                question.evidence = []
                stale.append(question)
    directory = None
    store = None
    if stale or any(not question.evidence for question in reference.questions):
        try:
            directory, store = _open_search(ctx, pages_of(ctx))
        except Exception as error:  # no index or model: never guess
            if stale:
                raise typer.BadParameter(
                    f"{len(stale)} questions need evidence but no search index "
                    f"is available ({error}); run hash-questions for a cosmetic edit"
                ) from error
            say(f"no search index ({error}); evidence left empty")
        if store is not None:
            pages = pages_of(ctx)
            for question in reference.questions:
                if not question.evidence:
                    question.evidence = _suggest(store, pages, question)
        if directory is not None:
            directory.cleanup()
    judged = 0
    if any(
        "agent" not in evidence.grades
        for question in reference.questions
        for evidence in question.evidence
    ):
        with usage_errors():
            judge, prompt = _judge(ctx, model)
        for question in reference.questions:
            judged += _grade_agent(judge, prompt, question)
    for question in reference.questions:
        question.hash = r.content_hash(question.question, question.quotes)
        if not question.id:
            question.id = f"q-{uuid4().hex[:12]}"
        if not question.split:
            page = question.evidence[0].page if question.evidence else ""
            question.split = assign_split(page or question.id, dev_share, seed)
    r.dump_reference_set(reference, path)
    emit(
        {
            "file": str(path),
            "regenerated": [question.id for question in stale],
            "repaired": repaired,
            "judged": judged,
            **reference.summary(),
        },
        output,
    )


@app.command("hash-questions")
def hash_questions(
    ctx: typer.Context,
    file: Path | None = FILE_OPTION,
    check: bool = typer.Option(
        False, "--check", help="Write nothing; exit 1 when a hash is stale."
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Recompute the question hashes, after cosmetic edits only.

    The hash covers the question text and its quotes. After fixing typos, this
    re-blesses the text and keeps the evidence; after a change of meaning, run
    review-questions instead, so the evidence is recreated.
    """
    from duckdb_vectors.evaluation import reference as r

    path = _question_file(ctx, file)
    with usage_errors():
        changed = r.rehash_questions(path, check=check)
    for row in changed:
        say(
            f"{row['id'] or 'a question'}: {row['before'] or '(none)'} -> "
            f"{row['after']}  {row['question']}"
        )
    emit({"file": str(path), "changed": changed, "check": check}, output)
    if check and changed:
        exit_with(1)


def _append_generated(file: Path, items: list, chunks: list, pages: Path) -> dict:
    """Append new validation items to a questions file, quotes included."""
    from duckdb_vectors.evaluation import reference as r
    from duckdb_vectors.evaluation.quotes import best_quote, normalize, page_body

    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    path = Path(file)
    reference = r.load_reference_set(path) if path.is_file() else r.ReferenceSet()
    known = {normalize(question.question) for question in reference.questions}
    added = 0
    for item in items:
        if normalize(item.text) in known:
            continue
        bodies: dict[str, str] = {}
        evidence: list[r.Evidence] = []
        for chunk_id in item.pooled or item.origin:
            chunk = by_id.get(chunk_id)
            if chunk is None:
                continue
            if chunk.locator not in bodies:
                page_path = locators.local_path(chunk.locator)
                bodies[chunk.locator] = page_body(pages / page_path)
            quote, _ = best_quote(chunk.text, item.answer, bodies[chunk.locator])
            if quote and all(e.quote != quote for e in evidence):
                evidence.append(r.Evidence(page=chunk.locator, quote=quote))
        question = r.ReferenceQuestion(
            id=item.id,
            question=item.text,
            answer=item.answer,
            evidence=evidence,
        )
        question.hash = r.content_hash(question.question, question.quotes)
        reference.questions.append(question)
        known.add(normalize(item.text))
        added += 1
    r.dump_reference_set(reference, path)
    return {"path": str(path), "added": added}
