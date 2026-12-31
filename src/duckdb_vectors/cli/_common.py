"""What every command of the command line shares.

The root callback records the ``--manifest`` flag in a :class:`State`; a command
asks the state for the manifest, which is found and loaded once. Options that
more than one command takes are declared here, once, and the deprecated
spellings ``--db`` and ``--backend`` are hidden aliases.
"""

import json as json_module
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer
import yaml

from duckdb_vectors.config import Settings, resolve_setting

if TYPE_CHECKING:
    from duckdb_vectors.annotation.topics import TopicList
    from duckdb_vectors.generation.prompts import Prompt
    from duckdb_vectors.skos import Scheme
    from duckdb_vectors.vocabulary import Vocabulary
from duckdb_vectors.manifest import (
    ChunkingConfig,
    Manifest,
    ManifestError,
    find_manifest,
    load_manifest,
)


class OutputFormat(StrEnum):
    """Structured output formats accepted by ``--output`` (default json)."""

    json = "json"
    yaml = "yaml"


@dataclass
class State:
    """The context of one run: the ``--manifest`` flag and the loaded manifest."""

    manifest_flag: str | None = None
    _manifest: Manifest | None = field(default=None, repr=False)
    _loaded: bool = False

    def manifest(self) -> Manifest | None:
        """The manifest in use, found by flag, environment or walk up, or ``None``."""
        if not self._loaded:
            path = find_manifest(self.manifest_flag)
            self._manifest = load_manifest(path) if path else None
            self._loaded = True
        return self._manifest


OUTPUT_OPTION = typer.Option(
    OutputFormat.json, "--output", help="Structured output format: json or yaml."
)
DATABASE_OPTION = typer.Option(None, "--database", help="DuckDB file path.")
EMBEDDINGS_OPTION = typer.Option(
    None, "--embeddings", help="Embeddings model, such as local:BAAI/bge-small-en-v1.5."
)
DB_ALIAS = typer.Option(None, "--db", hidden=True, help="Deprecated: --database.")
BACKEND_ALIAS = typer.Option(
    None, "--backend", hidden=True, help="Deprecated: --embeddings."
)
PREFIX_FIELDS_OPTION = typer.Option(
    None,
    "--prefix-field",
    help=(
        "Field to embed before each chunk, as 'label: $.path' read from the "
        "front matter or sidematter file. Repeat for several fields."
    ),
)
SUFFIX_FIELDS_OPTION = typer.Option(
    None,
    "--suffix-field",
    help=(
        "Field to embed after each chunk, as 'label: $.path', such as "
        "'notes: $.notes'. Repeat for several fields."
    ),
)
BM25_OPTION = typer.Option(
    None,
    "--bm25/--no-bm25",
    help="Also match the projected fields in keyword search "
    "(default: DUCKDB_VECTORS_BM25, then the manifest).",
)
DROP_REPEATED_LINES_OPTION = typer.Option(
    None,
    "--drop-repeated-lines/--keep-repeated-lines",
    help="Drop the running headers and footers of PDF pages "
    "(default: DUCKDB_VECTORS_DROP_REPEATED_LINES, then the manifest, then drop).",
)
SKOS_SCHEME_OPTION = typer.Option(
    None,
    "--skos-scheme",
    help="SKOS concept scheme, a Turtle file (default: DUCKDB_VECTORS_SKOS_SCHEME, "
    "then skos.scheme of the manifest).",
)
WORK_OPTION = typer.Option(
    None, "--work", help="Work folder for caches, questions and results."
)
NO_BATCH_OPTION = typer.Option(
    False, "--no-batch", help="Send the requests online for this run."
)


def state_of(ctx: typer.Context) -> State:
    """The :class:`State` of the run."""
    if not isinstance(ctx.obj, State):
        ctx.obj = State()
    return ctx.obj


def emit(data: object, output: OutputFormat) -> None:
    """Print ``data`` as JSON (default) or YAML on stdout.

    Both formats serialize the same plain data, so they never diverge.
    """
    if output is OutputFormat.yaml:
        typer.echo(yaml.safe_dump(data, sort_keys=False, allow_unicode=True).rstrip())
    else:
        typer.echo(json_module.dumps(data, indent=2, default=str))


def say(message: str) -> None:
    """Print progress or a hint on stderr."""
    typer.echo(message, err=True)


@contextmanager
def usage_errors() -> Iterator[None]:
    """Turn the errors a user can fix into a usage error with exit status 2."""
    from duckdb_vectors.generation import MissingSdkError

    try:
        yield
    except (ManifestError, MissingSdkError) as error:
        raise typer.BadParameter(str(error)) from error
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


def manifest_prompt(manifest: "Manifest | None", key: str) -> "Prompt":
    """The prompt ``key`` of the manifest, or its packaged version."""
    from duckdb_vectors.generation.prompts import prompt_for

    value = manifest.prompts.value(key) if manifest else None
    with usage_errors():
        return prompt_for(key, value)


def first(*values: Any) -> Any:
    """The first value that is not ``None``: a flag and its deprecated alias."""
    return next((value for value in values if value is not None), None)


def settings_for(
    ctx: typer.Context,
    database: str | None = None,
    embeddings: str | None = None,
    prefix_fields: list[str] | None = None,
    suffix_fields: list[str] | None = None,
    bm25: bool | None = None,
    top_k: int | None = None,
    skos_scheme: str | None = None,
) -> Settings:
    """The :class:`Settings` of a command, with the manifest in use."""
    with usage_errors():
        return Settings(
            db_path=database,
            embeddings=embeddings,
            prefix_fields=prefix_fields or None,
            suffix_fields=suffix_fields or None,
            bm25=bm25,
            top_k=top_k,
            skos_scheme=skos_scheme,
            manifest=state_of(ctx).manifest(),
        )


def scheme_of(ctx: typer.Context, flag: str | None = None) -> "Scheme | None":
    """The SKOS scheme in use: the flag, the environment, the manifest, then the
    ``.skos.ttl`` of the pages folder."""
    manifest = state_of(ctx).manifest()
    path = resolve_setting("skos_scheme", flag, manifest).value
    if not path and manifest is not None:
        from duckdb_vectors.skos import find_scheme

        found = find_scheme(manifest.vocabulary_folder)
        path = str(found) if found else None
    if not path:
        return None
    from duckdb_vectors.skos import LEGACY_SCHEME_NAME, load_scheme

    if Path(path).name == LEGACY_SCHEME_NAME:
        say(
            f"{path}: legacy scheme name; rename it to .skos.ttl with "
            "`duckdb-vectors assess-skos`"
        )
    with usage_errors():
        scheme = load_scheme(path)
    findings = scheme.check()
    if findings:
        say(
            f"{path}: {len(findings)} findings in the SKOS scheme; "
            "list them with `duckdb-vectors assess-skos --check`"
        )
    return scheme


def topics_of(ctx: typer.Context, flag: str | None = None) -> "TopicList | None":
    """The topic vocabulary in use: the flag, the environment, the manifest, then
    the ``.topics.yaml`` of the pages folder."""
    manifest = state_of(ctx).manifest()
    path = resolve_setting("topics_scheme", flag, manifest).value
    if not path and manifest is not None:
        from duckdb_vectors.annotation.topics import find_topics

        found = find_topics(manifest.vocabulary_folder)
        path = str(found) if found else None
    if not path:
        return None
    from duckdb_vectors.annotation.topics import TopicsError, load_topics

    try:
        return load_topics(path)
    except TopicsError as error:
        raise typer.BadParameter(str(error)) from error


def vocabulary_of(
    ctx: typer.Context, settings: Settings | None = None
) -> "Vocabulary | None":
    """The topics and the concepts in use, or ``None`` without a manifest.

    A file that cannot be read is in ``problems``: nothing is raised.
    """
    from duckdb_vectors.vocabulary import read_vocabulary

    manifest = state_of(ctx).manifest()
    if manifest is None:
        return None
    scheme = settings.skos_scheme if settings else None
    return read_vocabulary(
        manifest.vocabulary_folder,
        resolve_setting("topics_scheme", None, manifest).value,
        scheme or resolve_setting("skos_scheme", None, manifest).value,
    )


def manifest_with_key(
    text: str, section: str, value: str, comment: str = ""
) -> str | None:
    """The manifest text with ``<section>.scheme`` added, or ``None`` when the
    section is already there. The rest of the file, comments included, is kept."""
    import re

    if re.search(rf"^{section}\s*:", text, re.MULTILINE):
        return None
    head = text if text.endswith("\n") or not text else text + "\n"
    note = f"\n{comment}" if comment else ""
    return f"{head}{note}\n{section}:\n  scheme: {value}\n"


def chunking_of(
    ctx: typer.Context, drop_repeated_lines: bool | None = None
) -> ChunkingConfig:
    """The ``chunking`` section of the manifest in use, or its defaults.

    ``drop_repeated_lines`` is the flag, which wins over the environment, which
    wins over the manifest.
    """
    manifest = state_of(ctx).manifest()
    chunking = manifest.chunking if manifest else ChunkingConfig()
    try:
        drop = resolve_setting("drop_repeated_lines", drop_repeated_lines, manifest)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    return chunking.model_copy(update={"drop_repeated_lines": drop.value})


def pages_of(ctx: typer.Context, folder: str | None = None) -> Path:
    """The folder of pages: the argument, the environment or the manifest."""
    manifest = state_of(ctx).manifest()
    resolved = resolve_setting("pages", folder, manifest)
    if resolved.origin == "default" and manifest is None:
        raise typer.BadParameter(
            "give the FOLDER of pages, or write a manifest with `duckdb-vectors init`"
        )
    return Path(resolved.value).expanduser()


def require_pages(folder: str | Path) -> None:
    """Exit with a usage error unless ``folder`` can be indexed."""
    from duckdb_vectors.indexer import require_folder

    try:
        require_folder(folder)
    except OSError as error:
        raise typer.BadParameter(str(error)) from error


def work_of(ctx: typer.Context, work: str | None = None) -> Path:
    """The work folder: the flag, the environment or the manifest."""
    manifest = state_of(ctx).manifest()
    return Path(resolve_setting("work", work, manifest).value).expanduser()


def excluded(ctx: typer.Context, settings: Settings | None = None) -> tuple[Path, ...]:
    """The files that are never indexed nor annotated: manifest, work, database."""
    manifest = state_of(ctx).manifest()
    paths = [work_of(ctx)]
    if manifest is not None and manifest.path is not None:
        paths.append(manifest.path)
    database = (
        settings.db_path
        if settings is not None
        else resolve_setting("database", None, manifest).value
    )
    paths += [Path(database), Path(f"{database}.wal")]
    return tuple(path.resolve() for path in paths)


def not_annotated(
    ctx: typer.Context, settings: Settings | None = None
) -> tuple[Path, ...]:
    """The files that are never annotated: those of :func:`excluded`, and the notes
    of the memory, whose attributes come from the agent that wrote them."""
    manifest = state_of(ctx).manifest()
    paths = excluded(ctx, settings)
    if manifest is None or manifest.memory is None:
        return paths
    pages = Path(resolve_setting("pages", None, manifest).value)
    return (*paths, (pages / manifest.memory.folder).resolve())


def walk_of(ctx: typer.Context) -> dict[str, Any]:
    """``rules`` and ``recursive``: which files the manifest lets a command read."""
    manifest = state_of(ctx).manifest()
    if manifest is None:
        return {}
    return {"rules": manifest.walk_rules(), "recursive": manifest.recursive}


def files_of(ctx: typer.Context, settings: Settings | None = None) -> dict[str, Any]:
    """``rules``, ``recursive`` and ``exclude``: the files that ``index`` reads."""
    return {**walk_of(ctx), "exclude": excluded(ctx, settings)}


def annotation_model(
    ctx: typer.Context, model: str | None = None
) -> tuple[str, dict[str, str]]:
    """The generation model spec and its active provider attributes."""
    manifest = state_of(ctx).manifest()
    resolved = resolve_setting("annotation_model", model, manifest)
    if not resolved.value:
        raise typer.BadParameter(
            "no generation model is configured. Set annotation.model in "
            ".duckdb-vectors.yaml (run `duckdb-vectors init` to write one), for "
            "example:\n  annotation:\n    model: bedrock:eu.anthropic."
            "claude-haiku-4-5-20251001-v1:0\nor pass --model, or set "
            "DUCKDB_VECTORS_ANNOTATION_MODEL. Use `fake` to try the path offline."
        )
    spec = str(resolved.value)
    attributes = manifest.attributes("annotation", spec) if manifest else {}
    return spec, attributes


def batch_queue_for(
    ctx: typer.Context, spec: str, no_batch: bool, work: Path
) -> Any | None:
    """A batch queue when the ``batch`` section is set and ``spec`` is Bedrock."""
    manifest = state_of(ctx).manifest()
    if no_batch or manifest is None or manifest.batch is None:
        return None
    if not spec.startswith("bedrock:"):
        return None
    from duckdb_vectors.batch import BatchQueue

    return BatchQueue(work / "batch")


def exit_with(code: int) -> None:
    """Exit with ``code`` when it is not zero."""
    if code:
        raise typer.Exit(code)


def environment_hint() -> str | None:
    """The manifest named by the environment, for messages."""
    return os.environ.get("DUCKDB_VECTORS_MANIFEST")
