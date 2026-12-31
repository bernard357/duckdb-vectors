"""``status``: where the knowledge base stands in the cycle, and what comes next.

It writes nothing and calls no model. The facts are collected here, and
:mod:`duckdb_vectors.cycle` turns them into stages.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    BACKEND_ALIAS,
    DATABASE_OPTION,
    DB_ALIAS,
    EMBEDDINGS_OPTION,
    OUTPUT_OPTION,
    SKOS_SCHEME_OPTION,
    OutputFormat,
    chunking_of,
    emit,
    excluded,
    first,
    not_annotated,
    pages_of,
    settings_for,
    state_of,
    usage_errors,
    vocabulary_of,
    walk_of,
    work_of,
)
from duckdb_vectors.config import Settings, resolve_setting
from duckdb_vectors.cycle import Facts, Questions, next_of, ready_of, stages_of
from duckdb_vectors.freshness import Changes, Record, compare, read_record

FREE_MODELS = ("", "fake")


def _database(settings: Settings, with_documents: bool) -> tuple[dict, Record | None]:
    """The database block, and the record of its files; no file is created."""
    path = Path(settings.db_path)
    block: dict = {
        "path": settings.db_path,
        "embeddings": settings.backend,
        "exists": path.exists(),
    }
    if not path.exists():
        return block, None
    from duckdb_vectors.drafts import listing
    from duckdb_vectors.store import VectorStore

    store = VectorStore(settings=settings)
    try:
        locators = [
            locator
            for (locator,) in store._con.execute(
                "SELECT DISTINCT locator FROM chunks WHERE locator <> '' ORDER BY 1"
            ).fetchall()
        ]
        block |= {
            "dimensions": store.dimensions,
            "chunks": store.count(),
            "prefix_fields": settings.prefix_fields,
            "suffix_fields": settings.suffix_fields,
            "bm25": settings.bm25,
            "indexed_documents": len(locators),
        }
        if with_documents:
            block["documents"] = locators
        block["clusters"] = [draft.model_dump() for draft in listing(store._con).drafts]
        return block, read_record(store)
    finally:
        store.close()


def changes_of(
    ctx: typer.Context, settings: Settings, record: Record | None
) -> Changes | None:
    """What changed since the last indexing, under the rules of ``index``."""
    manifest = state_of(ctx).manifest()
    if manifest is None and record is None:
        return None
    from duckdb_vectors.chunkers.registry import resolve_chunker

    return compare(
        record,
        pages_of(ctx) if manifest else None,
        resolve_chunker(chunking_of(ctx).spec()),
        walk_of(ctx).get("rules"),
        manifest.recursive if manifest else None,
        excluded(ctx, settings),
    )


def _pages(
    ctx: typer.Context, settings: Settings, changes: Changes, indexed: bool
) -> dict:
    """The pages block: documents, what changed, and the stale contexts."""
    from duckdb_vectors.annotation.annotate import stale_pages

    manifest = state_of(ctx).manifest()
    block: dict = {"folder": changes.folder, "documents": changes.files}
    if resolve_setting("annotation_model", None, manifest).value:
        target = manifest.annotation.write_to if manifest else "sidematter"
        block["stale_annotations"] = stale_pages(
            pages_of(ctx), target, not_annotated(ctx, settings), **walk_of(ctx)
        )
    if indexed and not changes.checked:
        return {**block, "not_indexed": [], "not_compared": changes.reason}
    lists = ("modified", "deleted", "relabelled", "unreadable")
    return {
        **block,
        "not_indexed": changes.added,
        **{name: getattr(changes, name) for name in lists},
    }


def _work_questions(work: Path) -> dict | None:
    """The questions of the work folder."""
    path = work / "validation.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items", [])
    split = data.get("split") or {}
    return {
        "from": str(path),
        "questions": len(items),
        "strata": sorted({item.get("stratum", "") for item in items}),
        "split": split.get("digest"),
        "dev": split.get("dev", 0),
        "test": split.get("test", 0),
        "pooled": sum(1 for item in items if item.get("pooled")),
        "judged": sum(1 for item in items if item.get("grades")),
    }


def _questions(folder: Path | None, work: Path) -> dict | None:
    """The questions that ``evaluate-retrieval`` would read, or ``None``."""
    from duckdb_vectors.evaluation.evaluate import questions_file
    from duckdb_vectors.evaluation.reference import ReferenceError, load_reference_set

    path = questions_file(folder) if folder is not None else None
    if path is None:
        return _work_questions(work)
    try:
        reference = load_reference_set(path)
    except ReferenceError as error:
        return {"from": str(path), "questions": 0, "error": str(error)}
    asked = reference.questions
    return {
        "from": str(path),
        "questions": len(asked),
        "split": reference.digest(),
        "dev": sum(1 for question in asked if question.split == "dev"),
        "test": sum(1 for question in asked if question.split == "test"),
        "judged": sum(1 for question in asked if question.evidence),
    }


def _batch_status(work: Path) -> list[dict]:
    from duckdb_vectors.batch.jobs import load_jobs

    return [
        {key: job.get(key) for key in ("name", "status", "records", "kind", "fetched")}
        for job in load_jobs(work / "batch")
    ]


def results_of(work: Path) -> list[Path]:
    """The result files of the evaluations, the latest last."""
    folder = work / "results"
    if not folder.is_dir():
        return []
    return sorted(folder.glob("*.json"), key=lambda path: path.stat().st_mtime_ns)


def outdated_result(path: Path, questions: dict | None, record: Record | None) -> str:
    """Why the evaluation at ``path`` is outdated, or nothing."""
    written = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    if record is not None and written < datetime.fromisoformat(record.changed_at):
        return "the index changed after the last evaluation"
    if questions is None:
        return ""
    origin = json.loads(path.read_text(encoding="utf-8")).get("questions_from") or {}
    digest = origin.get("digest")
    source = Path(questions["from"])
    if digest is None:
        changed = source.stat().st_mtime_ns > path.stat().st_mtime_ns
    else:
        changed = digest != questions.get("split")
    return "the questions changed after the last evaluation" if changed else ""


def _skos_status(path: str | None) -> dict | None:
    """The scheme in use, its count of concepts and its findings, or ``None``."""
    if not path:
        return None
    from duckdb_vectors.skos import SkosError, load_scheme

    try:
        scheme = load_scheme(path)
    except SkosError as error:
        return {"scheme": path, "error": str(error)}
    return {
        "scheme": path,
        "concepts": len(scheme.concepts),
        "findings": [str(finding) for finding in scheme.check()],
    }


class Collected:
    """The facts of a knowledge base, and the blocks that ``status`` prints."""

    def __init__(
        self, ctx: typer.Context, settings: Settings, with_documents: bool = False
    ) -> None:
        from duckdb_vectors.annotation.record import read_annotated

        manifest = state_of(ctx).manifest()
        folder = pages_of(ctx) if manifest else None
        self.work = work_of(ctx)
        self.database, self.record = _database(settings, with_documents)
        self.changes = changes_of(ctx, settings, self.record)
        self.pages = (
            _pages(ctx, settings, self.changes, self.database["exists"])
            if manifest and self.changes
            else None
        )
        self.questions = _questions(folder, self.work)
        self.jobs = _batch_status(self.work)
        self.results = results_of(self.work)
        self.outdated = (
            outdated_result(self.results[-1], self.questions, self.record)
            if self.results
            else ""
        )
        self.vocabulary = vocabulary_of(ctx, settings)
        found = self.changes
        # A folder that could not be read has no count of documents.
        known = found is not None and (found.checked or Path(found.folder).is_dir())
        model = str(resolve_setting("annotation_model", None, manifest).value or "")
        self.facts = Facts(
            manifest=manifest is not None,
            folder=found.folder if found else None,
            documents=found.files if found and known else None,
            indexed=self.database["exists"],
            changes=found,
            index_model_paid=settings.backend.startswith("bedrock:"),
            language_model=bool(model),
            language_model_paid=model not in FREE_MODELS,
            questions=self._asked(),
            evaluated=bool(self.results),
            evaluation_outdated=self.outdated,
            clusters=[
                (item["name"], item["state"])
                for item in self.database.get("clusters", [])
            ],
            labels=self.vocabulary.size() if self.vocabulary else 0,
            vocabulary_problems=self.vocabulary.problems if self.vocabulary else [],
            annotated=(
                read_annotated(
                    pages_of(ctx),
                    self.work,
                    self.vocabulary,
                    not_annotated(ctx, settings),
                    **walk_of(ctx),
                )
                if manifest and known
                else None
            ),
            stale_contexts=(self.pages or {}).get("stale_annotations", []),
        )

    def _asked(self) -> Questions | None:
        """The questions, as the stage "evaluate" needs them."""
        found = self.questions
        if found is None:
            return None
        return Questions(
            count=found["questions"],
            split=bool(found.get("split")),
            pooled=bool(found.get("pooled", True)),
            judged=bool(found.get("judged")),
            dev=found.get("dev", 0),
            problem=found.get("error", ""),
        )


@app.command()
def status(
    ctx: typer.Context,
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    documents: bool = typer.Option(
        False, "--documents", "--sources", help="List the indexed documents."
    ),
    skos_scheme: str | None = SKOS_SCHEME_OPTION,
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Show where the knowledge base stands, and the next command to run.

    Six stages in order: file, index, evaluate, explore, structure and annotate,
    each with its state, the reason and a command. The files that were added,
    modified or deleted since the last indexing are named. After index, search
    is ready and the other stages are optional. Then come the SKOS scheme and
    its findings, the database, the questions, the batch jobs and the latest
    retrieval results. Nothing is written, and no model is called.
    """
    settings = settings_for(
        ctx, first(database, db), first(embeddings, backend), skos_scheme=skos_scheme
    )
    manifest = state_of(ctx).manifest()
    with usage_errors():
        found = Collected(ctx, settings, documents)
    stages = stages_of(found.facts)
    waiting = any(job["status"] not in ("Completed", "Failed") for job in found.jobs)
    payload = {
        "manifest": str(manifest.path) if manifest else None,
        "stages": [stage.model_dump() for stage in stages],
        "pages": found.pages,
        "skos": _skos_status(settings.skos_scheme),
        "database": found.database,
        "questions": found.questions,
        "batch": found.jobs,
        "results": [str(path) for path in found.results[-3:]],
        "ready": ready_of(stages),
        "next": (
            "run the command that queued the batch jobs again, later"
            if waiting
            else next_of(stages)
        ),
    }
    emit(payload, output)
