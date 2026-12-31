"""``init`` writes a manifest; ``config`` shows what the settings resolve to;
``fetch-models`` downloads models into a folder for a machine with no network.

The vocabulary of a collection—its SKOS scheme and its topic list—is proposed
by ``assess-skos`` and ``assess-topics`` (see :mod:`duckdb_vectors.cli.assess`).
"""

from pathlib import Path

import typer
import yaml

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    OUTPUT_OPTION,
    OutputFormat,
    emit,
    say,
    state_of,
    usage_errors,
)
from duckdb_vectors.config import SETTING_KEYS, resolve_setting
from duckdb_vectors.manifest import (
    MANIFEST_NAME,
    ManifestError,
    json_schema_text,
    parse_model_spec,
)

TEMPLATE = """\
# yaml-language-server: $schema=https://bernard357.github.io/duckdb-vectors/manifest.schema.json
version: 1
{pages}  # folder of the documents
recursive: true
database: vectors.duckdb
work: .duckdb-vectors           # caches, questions, results, batch queue
top_k: 20
embeddings:
  model: local:minishlab/potion-multilingual-128M
{projection}

# `annotate` writes the breadcrumbs and the notes of every Markdown section to
# the sidematter, from these sections. Rebuild the index after a change.
# chunking:
#   max_depth: 3                  # deepest heading that opens a section
#   drop_repeated_lines: true     # drop running headers and footers of PDF pages

# A generation model turns on `annotate`, `generate-questions` and
# `judge-passages`. The attributes of one provider are ignored while the model
# names another, so switching provider is a one-line change. A key or a token is
# only ever a ${{VAR}} reference, never a literal.
# annotation:
#   model: bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0
#   bedrock_region: ${{AWS_REGION:-eu-central-1}}
#   bedrock_profile: ${{AWS_PROFILE:-default}}
#   anthropic_api_key: ${{ANTHROPIC_API_KEY}}
#   anthropic_base_url: https://api.anthropic.com
#   openai_api_key: ${{OPENAI_API_KEY}}
#   openai_base_url: https://api.openai.com/v1
#   write_to: sidematter          # or frontmatter
#   workers: 8
#   max_document_chars: 12000

# The prompts that the generation commands send, one key per prompt. A key that
# is not set runs the packaged prompt, named after the path of its reference
# file. To tune one, copy its file beside this manifest, edit it, and set the
# key to the copy, or to the text of the prompt; keep its {{placeholders}}.
# generate-section-context writes the contexts of `annotate`: keep {{document}}
# before {{chunk}}, then run `annotate --force` and rebuild the index.
# generate-*-questions write the questions of `generate-questions`, and
# judge-passage-relevance grades the passages of `judge-passages`.
{prompts}

# With a batch section, `index` (bedrock: embeddings), `annotate` and
# `judge-passages` (bedrock: model) queue their requests as Bedrock batch jobs
# and exit with status 3 until the jobs are done. Run the same command again.
# batch:
#   bedrock_bucket: ${{BATCH_BUCKET}}
#   bedrock_role_arn: ${{BATCH_ROLE_ARN}}
"""


def reserved_fields(folder: Path) -> tuple[list[str], list[str]]:
    """The prefix and suffix fields that the sidematter files of ``folder``
    already make available.

    A context yields ``context: $.context`` and breadcrumbs yield
    ``breadcrumbs: $.breadcrumbs``, both in the prefix; notes yield
    ``notes: $.notes`` in the suffix. A context under the legacy key
    ``retrieval`` counts as well: ``annotate`` moves it to ``context``.
    """
    from duckdb_vectors.annotation.annotate import entry_context

    found: set[str] = set()
    for side in sorted(folder.rglob("*.sidematter.yaml")):
        try:
            data = yaml.safe_load(side.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for key in ("sections", "pages"):
            for entry in (data.get(key) or {}).values():
                if not isinstance(entry, dict):
                    continue
                if entry_context(entry):
                    found.add("context")
                found.update(
                    name for name in ("breadcrumbs", "notes") if entry.get(name)
                )
    prefix = [
        spec
        for name, spec in (
            ("breadcrumbs", "breadcrumbs: $.breadcrumbs"),
            ("context", "context: $.context"),
        )
        if name in found
    ]
    suffix = ["notes: $.notes"] if "notes" in found else []
    return prefix, suffix


def _block(name: str, fields: list[str], example: str) -> list[str]:
    if fields:
        return [f"{name}:", "  fields:", *[f'    - "{field}"' for field in fields]]
    return [f"# {name}:", "#   fields:", f'#     - "{example}"']


def render_manifest(root: Path, pages: Path | None = None) -> str:
    """The commented manifest of ``init`` for the folder ``root``.

    It has the fields found in ``pages``, which is ``root`` by default.
    """
    prefix, suffix = reserved_fields(pages or root)
    where = "."
    if pages is not None:
        base, folder = root.resolve(), pages.resolve()
        inside = folder.is_relative_to(base)
        where = (folder.relative_to(base) if inside else folder).as_posix()
    line = yaml.safe_dump({"pages": where}, allow_unicode=True).strip()
    lines = [
        "# Fields embedded before (prefix) and after (suffix) each chunk, read",
        "# from the front matter or the sidematter. Rebuild the index after a change.",
        *_block("prefix", prefix, "breadcrumbs: $.breadcrumbs"),
        *_block("suffix", suffix, "notes: $.notes"),
        "bm25: true" if prefix or suffix else "# bm25: true",
    ]
    return TEMPLATE.format(
        pages=line.ljust(30), projection="\n".join(lines), prompts=render_prompts()
    )


def render_prompts() -> str:
    """The ``prompts`` section of ``init``: every key, commented out.

    Each key is set to the path of its reference file and followed by the label
    of the packaged prompt, so uncommenting a line runs that same prompt.
    """
    from duckdb_vectors.generation.prompts import PROMPTS

    lines = ["# prompts:"]
    for key, entry in PROMPTS.items():
        lines.append(f"#   {key}: {entry.file()}  # {entry.label}")
    return "\n".join(lines)


@app.command()
def init(
    folder: str = typer.Argument(".", help="Folder of the knowledge base."),
    pages: str | None = typer.Option(
        None,
        "--pages",
        help="Folder of the documents, when it is not the folder of the manifest.",
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing file."),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Write a commented .duckdb-vectors.yaml manifest.

    It runs no model and downloads nothing, and refuses to overwrite a manifest
    without --force.
    """
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise typer.BadParameter(f"{root}: not a folder")
    target = root / MANIFEST_NAME
    if target.exists() and not force:
        raise typer.BadParameter(f"{target} exists; use --force to overwrite it")
    documents = Path(pages).expanduser() if pages else None
    if documents is not None and not documents.is_dir():
        raise typer.BadParameter(f"{documents}: not a folder")
    target.write_text(render_manifest(root, documents), encoding="utf-8")
    say(f"wrote {target}")
    say("hint: add .duckdb-vectors/ to .gitignore, since it holds caches and results")
    emit({"manifest": str(target.resolve())}, output)


def _mask(name: str, value: str) -> str:
    return "(set)" if name.endswith(("_api_key", "_token")) else value


def _provider(ctx: typer.Context, section: str, spec: str | None) -> dict:
    """The provider of ``spec`` and its active attributes, or why they fail."""
    if not spec:
        return {"model": None}
    provider, _ = parse_model_spec(spec)
    manifest = state_of(ctx).manifest()
    entry: dict = {"model": spec, "provider": provider, "attributes": {}}
    if manifest is None:
        return entry
    try:
        attributes = manifest.attributes(section, spec)
    except ManifestError as error:
        entry["error"] = str(error)
        return entry
    entry["attributes"] = {
        name: _mask(name, value) for name, value in attributes.items()
    }
    return entry


@app.command()
def config(
    ctx: typer.Context,
    schema: bool = typer.Option(
        False, "--schema", help="Print the JSON Schema of the manifest."
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Print the resolved settings, the origin of each value and the provider.

    The origin is the flag, the environment, the manifest or the default.
    """
    if schema:
        typer.echo(json_schema_text().rstrip())
        return
    with usage_errors():
        manifest = state_of(ctx).manifest()
    settings = {
        key: resolve_setting(key, None, manifest).model_dump() for key in SETTING_KEYS
    }
    settings["recursive"] = {
        "value": manifest.recursive if manifest else True,
        "origin": manifest.origin("recursive") if manifest else "default",
    }
    payload = {
        "manifest": str(manifest.path) if manifest else None,
        "settings": settings,
        "providers": {
            "embeddings": _provider(ctx, "embeddings", settings["embeddings"]["value"]),
            "annotation": _provider(
                ctx, "annotation", settings["annotation_model"]["value"]
            ),
        },
        "batch": bool(manifest and manifest.batch),
    }
    emit(payload, output)


@app.command("fetch-models")
def fetch_models(
    models: list[str] = typer.Argument(
        ..., help="Embeddings models, as a manifest names them."
    ),
    to: str = typer.Option(..., "--to", help="The model folder to fill."),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Download models into a folder, for a machine with no network.

    Copy the folder to that machine and name it with embeddings.models_folder
    or DUCKDB_VECTORS_MODELS_FOLDER. Files already there are not downloaded
    again, and each model comes with its licence. The offline mode does not
    apply here: fetching is the point.
    """
    from duckdb_vectors.embedders.base import files_under, folder_bytes
    from duckdb_vectors.embedders.registry import canonical_embeddings, resolve_embedder

    folder = Path(to).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for model in models:
        spec = canonical_embeddings(model)
        try:
            embedder = resolve_embedder(
                spec, {"models_folder": str(folder), "offline": "false"}
            )
        except ValueError as error:
            say(f"error: {error}")
            raise typer.Exit(1) from error
        fetch = getattr(embedder, "fetch", None)
        if fetch is None:
            say(f"error: {model} runs no local model, so there is nothing to fetch")
            raise typer.Exit(1)
        size = folder_bytes(str(folder))
        try:
            written = fetch(str(folder))
        except Exception as error:
            say(f"error: cannot fetch {model}: {error}")
            raise typer.Exit(1) from error
        results.append(
            {
                "model": spec,
                "folder": str(folder.resolve()),
                "files": written,
                "bytes": folder_bytes(str(folder)) - size,
            }
        )
        say(f"{spec}: {len(written)} new files, {len(files_under(str(folder)))} in all")
    emit(results if len(results) > 1 else results[0], output)
