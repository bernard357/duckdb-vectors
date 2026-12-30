"""The commands of the database: status, index, search, tags, explore, graph
and mcp."""

import json
import sys
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    BACKEND_ALIAS,
    BM25_OPTION,
    DATABASE_OPTION,
    DB_ALIAS,
    DROP_REPEATED_LINES_OPTION,
    EMBEDDINGS_OPTION,
    NO_BATCH_OPTION,
    OUTPUT_OPTION,
    PREFIX_FIELDS_OPTION,
    SKOS_SCHEME_OPTION,
    SUFFIX_FIELDS_OPTION,
    OutputFormat,
    chunking_of,
    emit,
    excluded,
    exit_with,
    first,
    not_annotated,
    pages_of,
    require_pages,
    scheme_of,
    settings_for,
    state_of,
    usage_errors,
    walk_of,
    work_of,
)
from duckdb_vectors.config import Settings
from duckdb_vectors.formatting import color_enabled, render_results

if TYPE_CHECKING:
    from duckdb_vectors.drafts import ClusterDescription, ClusterDraft
    from duckdb_vectors.store import VectorStore

DOCUMENT_SUFFIXES = (".md", ".pdf")


def _database_status(settings: Settings, with_documents: bool) -> dict:
    """The database block of ``status``; the file is never created."""
    path = Path(settings.db_path)
    block: dict = {
        "path": settings.db_path,
        "embeddings": settings.backend,
        "exists": path.exists(),
    }
    if not path.exists():
        return block
    from duckdb_vectors.store import VectorStore

    store = VectorStore(settings=settings)
    try:
        chunks = store.list_vectors()
        locators = sorted({chunk.locator for chunk in chunks if chunk.locator})
        block.update(
            {
                "dimensions": store.dimensions,
                "chunks": len(chunks),
                "prefix_fields": settings.prefix_fields,
                "suffix_fields": settings.suffix_fields,
                "bm25": settings.bm25,
            }
        )
        block["indexed_documents"] = len(locators)
        if with_documents:
            block["documents"] = locators
        block["_documents"] = locators
        from duckdb_vectors.drafts import listing

        block["clusters"] = [draft.model_dump() for draft in listing(store._con).drafts]
    finally:
        store.close()
    return block


def _pages_status(ctx: typer.Context, settings: Settings, indexed: set[str]) -> dict:
    """The pages block of ``status``: documents, stale annotations, not indexed."""
    from duckdb_vectors.annotation.annotate import stale_pages
    from duckdb_vectors.annotation.documents import documents
    from duckdb_vectors.config import resolve_setting
    from duckdb_vectors.locator import local_path

    manifest = state_of(ctx).manifest()
    folder = pages_of(ctx)
    skip = excluded(ctx, settings)
    walk = walk_of(ctx)
    kept = documents(folder, skip, **walk)
    found = [path.relative_to(folder).as_posix() for path in kept]
    block: dict = {"folder": str(folder), "documents": len(found)}
    if resolve_setting("annotation_model", None, manifest).value:
        target = manifest.annotation.write_to if manifest else "sidematter"
        block["stale_annotations"] = stale_pages(
            folder, target, not_annotated(ctx, settings), **walk
        )
    block["not_indexed"] = [
        name for name in found if name not in {local_path(value) for value in indexed}
    ]
    return block


def _questions_status(work: Path) -> dict | None:
    path = work / "validation.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items", [])
    split = data.get("split") or {}
    return {
        "questions": len(items),
        "strata": sorted({item.get("stratum", "") for item in items}),
        "split": split.get("digest"),
        "pooled": sum(1 for item in items if item.get("pooled")),
        "judged": sum(1 for item in items if item.get("grades")),
    }


def _batch_status(work: Path) -> list[dict]:
    from duckdb_vectors.batch.jobs import load_jobs

    return [
        {key: job.get(key) for key in ("name", "status", "records", "kind", "fetched")}
        for job in load_jobs(work / "batch")
    ]


def _results_status(work: Path) -> list[str]:
    folder = work / "results"
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime)
    return [str(path) for path in files[-3:]]


def next_command(
    has_manifest: bool,
    database: dict,
    pages: dict | None,
    questions: dict | None,
    jobs: list[dict],
) -> str:
    """The command to run next, as ``git status`` suggests one."""
    if any(job["status"] not in ("Completed", "Failed") for job in jobs):
        return "run the command that queued the batch jobs again, later"
    if pages and pages.get("stale_annotations"):
        return "duckdb-vectors annotate"
    if not database.get("exists") or (pages and pages.get("not_indexed")):
        return "duckdb-vectors index" if has_manifest else "duckdb-vectors index FOLDER"
    if questions is None:
        if not database.get("clusters"):
            return "duckdb-vectors explore"
        return "duckdb-vectors search QUERY"
    if not questions["split"]:
        return "duckdb-vectors split-questions"
    if not questions["pooled"]:
        return "duckdb-vectors pool-passages"
    if not questions["judged"]:
        return "duckdb-vectors judge-passages"
    return "duckdb-vectors evaluate-retrieval"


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

    The manifest in use, the pages (with the annotations that are missing or
    stale), the SKOS scheme and its findings, the database, the questions and
    their split, the batch jobs and the latest retrieval results.
    """
    settings = settings_for(
        ctx, first(database, db), first(embeddings, backend), skos_scheme=skos_scheme
    )
    manifest = state_of(ctx).manifest()
    with usage_errors():
        block = _database_status(settings, documents)
        indexed = set(block.pop("_documents", []))
        pages = _pages_status(ctx, settings, indexed) if manifest else None
        work = work_of(ctx)
        questions = _questions_status(work)
        jobs = _batch_status(work)
    payload = {
        "manifest": str(manifest.path) if manifest else None,
        "pages": pages,
        "skos": _skos_status(settings.skos_scheme),
        "database": block,
        "questions": questions,
        "batch": jobs,
        "results": _results_status(work),
        "next": next_command(manifest is not None, block, pages, questions, jobs),
    }
    emit(payload, output)


@app.command()
def index(
    ctx: typer.Context,
    folder: str | None = typer.Argument(
        None, help="Folder of pages. Optional when the manifest names `pages`."
    ),
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    recursive: bool | None = typer.Option(
        None,
        "--recursive/--no-recursive",
        help="Recurse into sub-folders (default: the manifest, else on).",
    ),
    prefix_fields: list[str] | None = PREFIX_FIELDS_OPTION,
    suffix_fields: list[str] | None = SUFFIX_FIELDS_OPTION,
    bm25: bool | None = BM25_OPTION,
    skos_scheme: str | None = SKOS_SCHEME_OPTION,
    drop_repeated_lines: bool | None = DROP_REPEATED_LINES_OPTION,
    no_batch: bool = NO_BATCH_OPTION,
    workers: int = typer.Option(
        16,
        "--workers",
        min=1,
        help="Files read ahead of chunking, for network shares (default: 16).",
    ),
    allow_empty: bool = typer.Option(
        False,
        "--allow-empty",
        help="Accept a folder with nothing to index, and empty the index.",
    ),
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Index the pages into the database.

    Only what changed since the last run is embedded. With a `batch` section and
    a bedrock: embeddings model, the embeddings run as Bedrock batch jobs, and
    the command exits with status 3 until they are done.
    """
    from duckdb_vectors.chunkers.registry import resolve_chunker
    from duckdb_vectors.indexer import index_folder
    from duckdb_vectors.store import VectorStore

    settings = settings_for(
        ctx,
        first(database, db),
        first(embeddings, backend),
        prefix_fields,
        suffix_fields,
        bm25,
        skos_scheme=skos_scheme,
    )
    chunker = resolve_chunker(chunking_of(ctx, drop_repeated_lines).spec())
    manifest = state_of(ctx).manifest()
    pages = pages_of(ctx, folder)
    require_pages(pages)
    if recursive is None:
        recursive = manifest.recursive if manifest else True
    skip = excluded(ctx, settings)
    rules = manifest.walk_rules() if manifest is not None else None
    scheme_of(ctx, settings.skos_scheme)
    with usage_errors():
        store = VectorStore(settings=settings)
    try:
        batched = _batched_embedder(ctx, store, settings, no_batch)
        if batched is None:
            report = index_folder(
                store,
                pages,
                chunker=chunker,
                recursive=recursive,
                exclude=skip,
                rules=rules,
                workers=workers,
                allow_empty=allow_empty,
            )
        else:
            report, code = batched(
                lambda: index_folder(
                    store,
                    pages,
                    chunker=chunker,
                    recursive=recursive,
                    exclude=skip,
                    rules=rules,
                    workers=workers,
                    allow_empty=allow_empty,
                )
            )
            if report is None:
                exit_with(code)
    finally:
        store.close()
    emit(report.model_dump(), output)


def _batched_embedder(ctx, store, settings, no_batch):
    """A runner that batches the embeddings of ``store``, or ``None`` for online."""
    manifest = state_of(ctx).manifest()
    if no_batch or manifest is None or not settings.backend.startswith("bedrock:"):
        return None
    with usage_errors():
        config = manifest.require_batch()
    if config is None:
        return None
    from duckdb_vectors.batch import BatchQueue, run_batched
    from duckdb_vectors.batch.embeddings import BatchedEmbedder, EmbeddingCache

    inner = store.embedder
    work = work_of(ctx)
    queue = BatchQueue(work / "batch")
    cache = EmbeddingCache(work / "cache" / "embeddings", inner.model_identifier)
    region = settings.embedder_attributes.get("region")
    store.embedder = BatchedEmbedder(
        inner, queue, cache, getattr(inner, "model_id", ""), region
    )

    def run(task):
        with usage_errors():
            return run_batched(
                queue,
                config,
                lambda _queue: task(),
                default_region=region or "eu-central-1",
            )

    return run


class SearchFormat(StrEnum):
    """Output formats of ``search``: a snippet block on a terminal, else json."""

    snippet = "snippet"
    json = "json"
    yaml = "yaml"


def _is_tty() -> bool:
    """Whether stdout is a terminal."""
    return sys.stdout.isatty()


def _filter_of(text: str) -> dict:
    """The filter that ``--filter`` holds, as a JSON object."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise typer.BadParameter(
            f"not valid JSON: {error}. Got {text!r}: check the quotes of your shell",
            param_hint="'--filter'",
        ) from error
    if not isinstance(value, dict):
        raise typer.BadParameter(
            """expected a JSON object such as {"topics": "Runbooks"}""",
            param_hint="'--filter'",
        )
    return value


def _names_of(store: "VectorStore", wanted: dict) -> dict:
    """What a filter of the MCP tools may name, after a check of ``wanted``."""
    from duckdb_vectors.catalog import concept_iris, group_ids
    from duckdb_vectors.filters import FilterError, compile_filters

    names: dict = {
        "fields": True,
        "concepts": concept_iris(store._con),
        "groups": group_ids(store._con),
    }
    try:
        # An index without attributes has no valid name to give.
        compile_filters(wanted, store.attribute_paths() or None, **names)
    except FilterError as error:
        raise typer.BadParameter(str(error), param_hint="'--filter'") from error
    return names


@app.command()
def search(
    ctx: typer.Context,
    query: str = typer.Argument(..., help="Query text."),
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    top_k: int | None = typer.Option(
        None, "--top-k", help="Number of results (default 20)."
    ),
    filter_: str | None = typer.Option(
        None,
        "--filter",
        help="Keep the passages that match this JSON object, such as "
        '{"topics": "Runbooks"}. Same filters as the MCP tools.',
    ),
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: SearchFormat | None = typer.Option(
        None,
        "--output",
        help="Output format: snippet, json or yaml "
        "(default: snippet on a terminal, json otherwise).",
    ),
    full: bool = typer.Option(
        False, "--full", help="Print the whole chunk text instead of a snippet."
    ),
) -> None:
    """Hybrid search the index."""
    from duckdb_vectors.store import VectorStore

    settings = settings_for(
        ctx, first(database, db), first(embeddings, backend), top_k=top_k
    )
    wanted = None if filter_ is None else _filter_of(filter_)
    store = VectorStore(settings=settings)
    try:
        names = {} if wanted is None else _names_of(store, wanted)
        results = store.query(query, top_k=settings.top_k, filter=wanted, **names)
    finally:
        store.close()
    is_tty = _is_tty()
    chosen = output or (SearchFormat.snippet if is_tty else SearchFormat.json)
    if chosen is SearchFormat.snippet:
        block = render_results(results, query, full=full, color=color_enabled(is_tty))
        if block:
            typer.echo(block)
    else:
        emit(
            [result.model_dump() for result in results],
            OutputFormat(chosen.value),
        )


class GetFormat(StrEnum):
    """How ``get`` renders a document: numbered text, or a structured envelope."""

    text = "text"
    json = "json"
    yaml = "yaml"


@app.command()
def get(
    ctx: typer.Context,
    reference: str = typer.Argument(
        ...,
        help=(
            "Document reference: a source path, a slug, a fragment "
            "(getting-started#23) or a chunk id (getting-started.md:22)."
        ),
    ),
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    max_bytes: int | None = typer.Option(
        None,
        "--max-bytes",
        help="Byte cap of the returned text (default: the get_max_bytes setting).",
    ),
    max_lines: int | None = typer.Option(
        None, "--max-lines", help="Line cap of the returned text."
    ),
    from_line: int | None = typer.Option(
        None, "--from", help="First line to return, 1-based."
    ),
    line_numbers: bool = typer.Option(
        True,
        "--line-numbers/--no-line-numbers",
        help="Prefix each line with its number.",
    ),
    format: GetFormat = typer.Option(
        GetFormat.text, "--format", help="Output: text (default), json or yaml."
    ),
) -> None:
    """Read a document by reference, with line numbers and a cap.

    A reference is a source path (faq/billing.md), a slug (faq-billing), a
    fragment (faq-billing#3) or a chunk id (faq/billing.md:2). The text comes
    from the source file when it is still there, and from the stored chunks
    otherwise. It is cut at a line boundary under the byte and line caps, and
    the JSON form reports whether it was truncated.
    """
    from duckdb_vectors.store import VectorStore

    settings = settings_for(ctx, first(database, db), first(embeddings, backend))
    store = VectorStore(settings=settings)
    try:
        with usage_errors():
            document = store.get_document(
                reference,
                from_line=from_line,
                max_lines=max_lines,
                max_bytes=max_bytes,
                line_numbers=line_numbers,
            )
    finally:
        store.close()
    if format is GetFormat.text:
        typer.echo(document.text)
    else:
        emit(document.model_dump(), OutputFormat(format.value))


@app.command()
def tags(
    ctx: typer.Context,
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    prefix_fields: list[str] | None = PREFIX_FIELDS_OPTION,
    suffix_fields: list[str] | None = SUFFIX_FIELDS_OPTION,
    queries: str | None = typer.Option(
        None,
        "--queries",
        help="File of sample queries, one per line, to check against tag values.",
    ),
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Measure which frontmatter tags help search and which only add noise.

    Reports, for each tag, its coverage, cardinality, entropy, documents per
    value and embedding separation, with an effective or decorative verdict.
    With --queries the verdict also checks that queries use the tag's values.
    Tags come from --prefix-field and --suffix-field, the environment or the
    manifest.
    """

    from duckdb_vectors.store import VectorStore
    from duckdb_vectors.tag_stats import compute_tag_report

    sample = None
    if queries is not None:
        with open(queries, encoding="utf-8") as handle:
            sample = [line.strip() for line in handle if line.strip()]
    settings = settings_for(
        ctx,
        first(database, db),
        first(embeddings, backend),
        prefix_fields,
        suffix_fields,
    )
    store = VectorStore(settings=settings)
    try:
        result = compute_tag_report(store, queries=sample)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    finally:
        store.close()
    emit(result.model_dump(), output)


class ExploreFormat(StrEnum):
    """How ``explore`` prints the clusters: lines to read, or structured data."""

    text = "text"
    json = "json"
    yaml = "yaml"


def _cluster_lines(draft: "ClusterDraft") -> list[str]:
    """One line per cluster, then what to do next."""
    rows = [("CLUSTER", "CHUNKS", "DOCUMENTS", "TERMS")] + [
        (group.id, str(group.chunks), str(group.documents), ", ".join(group.terms))
        for group in draft.groups
    ]
    wide = max(len(row[0]) for row in rows)
    lines = [
        f"{name:<{wide}}  {chunks:>6}  {documents:>9}  {terms}".rstrip()
        for name, chunks, documents, terms in rows
    ]
    found = (
        f"{len(draft.groups)} clusters of {draft.chunks} chunks "
        f"from {draft.documents} documents."
    )
    following = (
        f"Look into one with: duckdb-vectors explore {draft.name}/1"
        if draft.saved
        else "Nothing was saved."
    )
    return [*lines, "", f"{found} {following}"]


def _evidence_lines(described: "ClusterDescription") -> list[str]:
    """What tells the subject of one cluster."""
    lines = []
    if described.state == "outdated":
        lines += ["The text has changed since: run explore again.", ""]
    for group in described.groups:
        lines += [
            f"{group.id}: {group.chunks} chunks from {group.documents} documents",
            f"Terms: {', '.join(group.terms)}",
        ]
        for title, labels in (("Topics", group.topics), ("Concepts", group.concepts)):
            if labels:
                shares = [f"{name} ({share:.0%})" for name, share in labels.items()]
                lines.append(f"{title}: {', '.join(shares)}")
        for title, items in (
            ("Headings", group.headings),
            ("Main documents", group.main_documents),
            ("Passages", [f"{at.chunk_id}: {at.text}" for at in group.passages]),
        ):
            if items:
                lines += ["", f"{title}:", *(f"  {item}" for item in items)]
    return lines


@app.command()
def explore(
    ctx: typer.Context,
    cluster: str | None = typer.Argument(
        None, help="A cluster to look into, such as corpus/3; all of them by default."
    ),
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    groups: int | None = typer.Option(
        None,
        "--groups",
        help="Maximum number of clusters, from 2 to 100; it follows the size of "
        "the corpus by default.",
    ),
    filter_: str | None = typer.Option(
        None,
        "--filter",
        help="Explore the passages that match this JSON object only. Same filters "
        "as the MCP tools.",
    ),
    name: str | None = typer.Option(
        None, "--name", help="Name of the saved clusters (default corpus)."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the clusters and save nothing."
    ),
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: ExploreFormat = typer.Option(
        ExploreFormat.text, "--output", help="Output: text (default), json or yaml."
    ),
) -> None:
    """Show what the corpus contains, as clusters of similar passages.

    Each cluster has its distinctive terms, and a document can be in several.
    They are saved in the database, where search --filter, an agent or a Python
    program can use them. No document changes, and no language model is called.
    """
    from duckdb_vectors.drafts import cluster_chunks, describe_clusters
    from duckdb_vectors.store import VectorStore

    settings = settings_for(ctx, first(database, db), first(embeddings, backend))
    if not Path(settings.db_path).exists():
        raise typer.BadParameter(
            f"there is no database at {settings.db_path}: run duckdb-vectors index"
        )
    wanted = None if filter_ is None else _filter_of(filter_)
    if cluster is not None:
        if groups is not None or wanted is not None or name is not None or dry_run:
            raise typer.BadParameter(
                "--groups, --filter, --name and --dry-run make clusters: give them "
                "without the name of a cluster",
                param_hint="CLUSTER",
            )
        if "/" not in cluster:
            raise typer.BadParameter(
                f"expected a cluster such as corpus/3, not {cluster!r}",
                param_hint="CLUSTER",
            )
    store = VectorStore(settings=settings)
    try:
        with usage_errors():
            if cluster is None:
                draft = cluster_chunks(store, wanted, groups, name, dry_run)
                payload, lines = draft.model_dump(), _cluster_lines(draft)
            else:
                described = describe_clusters(store, cluster.split("/")[0], [cluster])
                payload, lines = described.model_dump(), _evidence_lines(described)
    finally:
        store.close()
    if output is ExploreFormat.text:
        typer.echo("\n".join(lines))
    else:
        emit(payload, OutputFormat(output.value))


class GraphFormat(StrEnum):
    """Output formats of ``graph``."""

    mermaid = "mermaid"
    turtle = "turtle"


@app.command()
def graph(
    ctx: typer.Context,
    format: GraphFormat = typer.Option(
        GraphFormat.mermaid, "--format", help="Output format: mermaid or turtle."
    ),
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
) -> None:
    """Print the concept tree and the pages linked to each concept.

    It reads the graph tables that `index` writes when a SKOS scheme is set:
    Mermaid draws the tree, Turtle exports it with a dct:subject per page and
    concept.
    """
    from duckdb_vectors.locator import local_path
    from duckdb_vectors.skos import to_mermaid, to_turtle
    from duckdb_vectors.store import VectorStore

    settings = settings_for(ctx, database, embeddings)
    with usage_errors():
        store = VectorStore(settings=settings)
    try:
        namespace = store.graph_namespace()
        if namespace is None:
            raise typer.BadParameter(
                "the database holds no graph: set skos.scheme and run `index`"
            )
        con = store._con
        concepts = con.execute(
            "SELECT iri, label, definition, scheme FROM concepts ORDER BY iri"
        ).fetchall()
        edges = con.execute(
            "SELECT from_iri, to_iri, kind FROM concept_edges ORDER BY ALL"
        ).fetchall()
        links = con.execute(
            "SELECT DISTINCT c.locator, s.iri FROM chunk_subjects s "
            "JOIN chunks c USING (chunk_id) ORDER BY ALL"
        ).fetchall()
    finally:
        store.close()
    # The graph names pages, so it shows the path, not the whole locator.
    links = [(local_path(page), iri) for page, iri in links]
    with usage_errors():
        if format is GraphFormat.turtle:
            text = to_turtle(concepts, edges, links, namespace)
        else:
            text = to_mermaid([row[:2] for row in concepts], edges, links)
    typer.echo(text.rstrip("\n"))


@app.command()
def mcp(
    ctx: typer.Context,
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    index: str | None = typer.Option(
        None,
        "--index",
        help="Folder to index into the database, in the background by default.",
    ),
    recursive: bool | None = typer.Option(
        None,
        "--recursive/--no-recursive",
        help="Recurse into sub-folders when indexing (default: the manifest, else on).",
    ),
    foreground: bool = typer.Option(
        False,
        "--foreground",
        help="Index the --index folder completely before serving.",
    ),
    http: bool = typer.Option(
        False,
        "--http",
        help="Serve over Streamable HTTP instead of stdio.",
    ),
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        help="HTTP bind address; loopback only (127.0.0.1, localhost or ::1).",
    ),
    port: int = typer.Option(
        8000,
        "--port",
        min=0,
        max=65535,
        help="HTTP port; 0 picks a free port.",
    ),
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
) -> None:
    """Serve retrieval as an MCP server, over stdio by default.

    With --http, it serves Streamable HTTP instead, at /mcp on --host and
    --port, with /health answering a liveness probe. --host accepts only a
    loopback address: there is no TLS and no authentication beyond the
    Origin/Host allowlist, which DUCKDB_VECTORS_ALLOWED_HOSTS and
    DUCKDB_VECTORS_ALLOWED_ORIGINS tune. Several clients then share one server,
    one warm index and one loaded model.

    With --manifest, the server takes its database, embeddings model and tags
    from the manifest. With --index FOLDER it indexes that folder into the
    database in the background, so a client can launch a self-contained server
    that answers at once; the report tool shows the progress of the job. With
    --foreground it indexes the folder completely before serving. Indexing is
    incremental: an unchanged folder is re-chunked but nothing is re-embedded
    or rewritten, and the database file is locked only for the brief lookups
    and writes.

    With --index FOLDER, or a manifest that names its pages, the server also
    offers an index tool that re-indexes that folder on the agent's request,
    with the chunking and exclusions of the manifest. It takes no path.
    """
    from duckdb_vectors.chunkers.registry import resolve_chunker
    from duckdb_vectors.mcp_server import run_http, run_stdio
    from duckdb_vectors.statements import local_folder

    if http and host not in ("127.0.0.1", "localhost", "::1"):
        raise typer.BadParameter(
            "--host must be a loopback address (127.0.0.1, localhost or ::1)"
        )
    settings = settings_for(ctx, first(database, db), first(embeddings, backend))
    manifest = state_of(ctx).manifest()
    pages = index
    if pages is None and manifest is not None:
        pages = str(pages_of(ctx))
    if recursive is None:
        recursive = manifest.recursive if manifest else True
    if foreground and index is not None:
        require_pages(index)
    chunker = resolve_chunker(chunking_of(ctx, None).spec()) if pages else None
    if http:
        run_http(
            settings,
            host=host,
            port=port,
            index_folder=index,
            recursive=recursive,
            foreground=foreground,
            pages=pages,
            chunker=chunker,
            exclude=excluded(ctx, settings) if pages else (),
            sql_folder=local_folder(manifest),
        )
    else:
        run_stdio(
            settings,
            index_folder=index,
            recursive=recursive,
            foreground=foreground,
            pages=pages,
            chunker=chunker,
            exclude=excluded(ctx, settings) if pages else (),
            sql_folder=local_folder(manifest),
        )


@app.command(hidden=True)
def report(
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    db: str | None = DB_ALIAS,
    backend: str | None = BACKEND_ALIAS,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Deprecated: report on database content. Use `status`."""
    from duckdb_vectors.store import VectorStore

    store = VectorStore(db_path=first(database, db), backend=first(embeddings, backend))
    try:
        chunks = store.list_vectors()
        locators = sorted({chunk.locator for chunk in chunks if chunk.locator})
        payload = {
            "db_path": store.settings.db_path,
            "backend": store.settings.backend,
            "dimensions": store.dimensions,
            "chunks": len(chunks),
            "prefix_fields": store.settings.prefix_fields,
            "suffix_fields": store.settings.suffix_fields,
            "documents": locators,
        }
    finally:
        store.close()
    emit(payload, output)
