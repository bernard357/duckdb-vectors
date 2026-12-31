"""``annotate`` and the two ``move-tags-to-*`` commands."""

from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    DROP_REPEATED_LINES_OPTION,
    NO_BATCH_OPTION,
    OUTPUT_OPTION,
    SKOS_SCHEME_OPTION,
    WORK_OPTION,
    OutputFormat,
    annotation_model,
    batch_queue_for,
    chunking_of,
    emit,
    exit_with,
    manifest_prompt,
    not_annotated,
    pages_of,
    say,
    scheme_of,
    state_of,
    topics_of,
    usage_errors,
    vocabulary_of,
    walk_of,
    work_of,
)
from duckdb_vectors.config import resolve_setting
from duckdb_vectors.generation.prompts import Prompt
from duckdb_vectors.manifest import Manifest


@app.command()
def annotate(
    ctx: typer.Context,
    check: bool = typer.Option(
        False,
        "--check",
        help="List the pages whose crc is missing or stale, or whose breadcrumbs, "
        "notes, concept subjects or topics are out of date, with no model call. "
        "Exit 1 if there are any.",
    ),
    from_pack: Path | None = typer.Option(
        None,
        "--from-pack",
        help="Apply the contexts of an earlier run (a contexts.json, maybe "
        "gzipped) instead of calling the model.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Write the contexts to the work folder only."
    ),
    force: bool = typer.Option(
        False, "--force", help="Ignore the page crc and write every page again."
    ),
    no_batch: bool = NO_BATCH_OPTION,
    write_to: str | None = typer.Option(
        None,
        "--write-to",
        help="Where the contexts go: sidematter (default) or frontmatter.",
    ),
    model: str | None = typer.Option(
        None, "--model", help="Generation model, as provider:model."
    ),
    workers: int | None = typer.Option(None, "--workers", help="Parallel requests."),
    max_document_chars: int | None = typer.Option(
        None,
        "--max-document-chars",
        help="For longer pages, send the opening and the section's neighbours.",
    ),
    no_context: bool = typer.Option(
        False,
        "--no-context",
        help="Skip the section contexts and the model: refresh only the "
        "breadcrumbs, notes, concept subjects and topics.",
    ),
    skos_scheme: str | None = SKOS_SCHEME_OPTION,
    drop_repeated_lines: bool | None = DROP_REPEATED_LINES_OPTION,
    work: str | None = WORK_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Annotate every section of each page and every page of each PDF.

    The breadcrumbs and notes of every section, the concepts it is about with a
    SKOS scheme, and the topics it is about with a topic vocabulary, are
    refreshed on each run, with no model call. With annotation.model set, a
    model also reads each page once and writes the short context that situates
    each section within it; pages whose crc is current are skipped. Without a
    model, or with --no-context, the contexts are skipped and nothing is sent.
    With a `batch` section and a bedrock: model, the requests run as batch jobs
    and the command exits with status 3 until they are done: run it again.
    """
    from duckdb_vectors.annotation import annotate as annotation
    from duckdb_vectors.annotation.documents import TARGETS
    from duckdb_vectors.generation import Model

    manifest = state_of(ctx).manifest()
    folder = pages_of(ctx)
    work_folder = work_of(ctx, work)
    config = manifest.annotation if manifest else None
    target = write_to or (config.write_to if config else "sidematter")
    if target not in TARGETS:
        raise typer.BadParameter("--write-to takes sidematter or frontmatter")
    skip = not_annotated(ctx)
    walk = walk_of(ctx)
    scheme = scheme_of(ctx, skos_scheme)
    topics = topics_of(ctx)
    if no_context and (model or from_pack is not None):
        raise typer.BadParameter(
            "--no-context skips the model: drop --model and --from-pack"
        )
    contexts = not no_context and bool(
        resolve_setting("annotation_model", model, manifest).value
    )
    chunking = chunking_of(ctx, drop_repeated_lines)
    options = {
        **chunking.options(),
        "drop_repeated_lines": chunking.drop_repeated_lines,
    }
    if check:
        stale = set(
            annotation.stale_derived(
                folder, options, skip, scheme, topics, target, **walk
            )
        )
        if contexts:
            stale |= set(annotation.stale_pages(folder, target, skip, **walk))
        for name in sorted(stale):
            typer.echo(name)
        kinds = "a current crc, " if contexts else ""
        say(
            f"{len(stale)} pages without {kinds}current breadcrumbs, notes, "
            "subjects or topics, or with a context under retrieval.context"
        )
        exit_with(1 if stale else 0)
        return
    if from_pack is not None:
        with usage_errors():
            code = annotation.apply_pack(
                folder,
                work_folder,
                from_pack,
                dry_run,
                target,
                chunking=options,
                exclude=skip,
                scheme=scheme,
                topics=topics,
                **walk,
            )
        if not code and not dry_run:
            _record(ctx, folder, work_folder)
        exit_with(code)
        return
    if not contexts:
        reason = (
            "--no-context"
            if no_context
            else "no annotation.model is set; set one in .duckdb-vectors.yaml or "
            "pass --model to write them"
        )
        say(f"section contexts skipped: {reason}")
        derived = annotation.annotate_derived(
            folder,
            work_folder,
            options,
            skip,
            scheme,
            topics,
            dry_run,
            target,
            **walk,
        )
        if not dry_run:
            _record(ctx, folder, work_folder)
        emit(derived, output)
        return
    spec, attributes = annotation_model(ctx, model)
    prompt = section_context_prompt(manifest)
    chars = max_document_chars or (config.max_document_chars if config else None)
    count = workers or (config.workers if config else 8)
    queue = batch_queue_for(ctx, spec, no_batch, work_folder)

    def run(active) -> dict:
        with usage_errors():
            return annotation.annotate(
                folder,
                work_folder,
                Model(spec, batch=active, attributes=attributes),
                workers=count,
                max_document_chars=chars,
                force=force,
                write_to=target,
                dry_run=dry_run,
                exclude=skip,
                chunking=options,
                scheme=scheme,
                topics=topics,
                prompt=prompt,
                **walk,
            )

    if queue is None:
        report: dict | None = run(None)
    else:
        from duckdb_vectors.batch import run_batched

        with usage_errors():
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
    if not dry_run:
        _record(ctx, folder, work_folder)
    emit(report, output)


def _record(ctx: typer.Context, folder: Path, work: Path) -> None:
    """Keep what was annotated, for ``status``."""
    from duckdb_vectors.annotation.record import write_annotated

    write_annotated(
        folder, work, vocabulary_of(ctx), not_annotated(ctx), **walk_of(ctx)
    )


def section_context_prompt(manifest: Manifest | None) -> Prompt:
    """The prompt that writes section contexts: the manifest's, or the packaged one."""
    return manifest_prompt(manifest, "generate-section-context")


def _move(ctx: typer.Context, reverse: bool, dry_run: bool, output: OutputFormat):
    from duckdb_vectors.annotation.move_tags import migrate

    folder = pages_of(ctx)
    report = migrate(folder, reverse, dry_run, not_annotated(ctx), **walk_of(ctx))
    verb = "would move" if dry_run else "moved"
    for name, keys in report["moved"].items():
        say(f"{verb} {', '.join(keys)}: {name}")
    for name, found in report["collisions"].items():
        say(f"collision, page left unchanged: {name}: {', '.join(found)}")
    say(
        f"{len(report['moved'])} pages {verb.replace('would move', 'to move')}, "
        f"{len(report['collisions'])} collisions, {report['unchanged']} unchanged"
    )
    emit(report, output)
    exit_with(1 if report["collisions"] else 0)


@app.command("move-tags-to-sidematter")
def move_tags_to_sidematter(
    ctx: typer.Context,
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Report what would move, write nothing."
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Move generated keys from the front matter of each page into its sidematter.

    The keys are retrieval, sections and crc. A collision leaves that page
    unchanged and exits with status 1.
    """
    _move(ctx, False, dry_run, output)


@app.command("move-tags-to-frontmatter")
def move_tags_to_frontmatter(
    ctx: typer.Context,
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Report what would move, write nothing."
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Move generated keys from the sidematter of each page back into its front matter.

    A collision leaves that page unchanged and exits with status 1.
    """
    _move(ctx, True, dry_run, output)
