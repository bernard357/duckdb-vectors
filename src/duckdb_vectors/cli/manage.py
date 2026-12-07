"""``init`` writes a manifest, ``init-skos`` a concept scheme; ``config`` shows
what the settings resolve to."""

import os
import re
from pathlib import Path

import typer
import yaml

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    OUTPUT_OPTION,
    SKOS_SCHEME_OPTION,
    OutputFormat,
    emit,
    exit_with,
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
pages: .                        # folder of Markdown and PDF documents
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

    A context under ``retrieval`` yields ``context: $.retrieval.context`` and
    breadcrumbs yield ``breadcrumbs: $.breadcrumbs``, both in the prefix; notes
    yield ``notes: $.notes`` in the suffix.
    """
    found: set[str] = set()
    for side in sorted(folder.rglob("*.sidematter.yaml")):
        try:
            data = yaml.safe_load(side.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(data, dict):
            continue
        for key in ("sections", "pages"):
            for entry in (data.get(key) or {}).values():
                if not isinstance(entry, dict):
                    continue
                retrieval = entry.get("retrieval")
                if isinstance(retrieval, dict) and retrieval.get("context"):
                    found.add("context")
                found.update(
                    name for name in ("breadcrumbs", "notes") if entry.get(name)
                )
    prefix = [
        spec
        for name, spec in (
            ("breadcrumbs", "breadcrumbs: $.breadcrumbs"),
            ("context", "context: $.retrieval.context"),
        )
        if name in found
    ]
    suffix = ["notes: $.notes"] if "notes" in found else []
    return prefix, suffix


def _block(name: str, fields: list[str], example: str) -> list[str]:
    if fields:
        return [f"{name}:", "  fields:", *[f'    - "{field}"' for field in fields]]
    return [f"# {name}:", "#   fields:", f'#     - "{example}"']


def render_manifest(folder: Path) -> str:
    """The commented manifest of ``init``, with the fields found in ``folder``."""
    prefix, suffix = reserved_fields(folder)
    lines = [
        "# Fields embedded before (prefix) and after (suffix) each chunk, read",
        "# from the front matter or the sidematter. Rebuild the index after a change.",
        *_block("prefix", prefix, "breadcrumbs: $.breadcrumbs"),
        *_block("suffix", suffix, "notes: $.notes"),
        "bm25: true" if prefix or suffix else "# bm25: true",
    ]
    return TEMPLATE.format(projection="\n".join(lines))


@app.command()
def init(
    folder: str = typer.Argument(".", help="Folder of the knowledge base."),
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
    target.write_text(render_manifest(root), encoding="utf-8")
    say(f"wrote {target}")
    say("hint: add .duckdb-vectors/ to .gitignore, since it holds caches and results")
    emit({"manifest": str(target.resolve())}, output)


def _manifest_with_scheme(text: str, scheme: str) -> str | None:
    """The manifest text with ``skos.scheme`` added, or ``None`` when it already
    has a ``skos`` section. The rest of the file, comments included, is kept."""
    if re.search(r"^skos\s*:", text, re.MULTILINE):
        return None
    head = text if text.endswith("\n") or not text else text + "\n"
    return (
        f"{head}\n# The SKOS concept scheme: annotate writes the concepts of each "
        "section, index\n# resolves their labels into $.skos.labels[*], "
        "$.skos.broader[*] and $.skos.narrower[*].\n"
        f"skos:\n  scheme: {scheme}\n"
    )


def _check_scheme(
    ctx: typer.Context, flag: str | None, root: Path, output: OutputFormat
) -> None:
    """Load the scheme in use, or ``root/skos.ttl``, and report its findings."""
    from duckdb_vectors.config import resolve_setting
    from duckdb_vectors.skos import SCHEME_NAME, SkosError, load_scheme

    manifest = state_of(ctx).manifest()
    path = resolve_setting("skos_scheme", flag, manifest).value or str(
        root / SCHEME_NAME
    )
    try:
        scheme = load_scheme(path)
    except SkosError as error:
        say(str(error))
        exit_with(1)
        return
    findings = [str(finding) for finding in scheme.check()]
    for finding in findings:
        say(finding)
    say(f"{len(scheme.concepts)} concepts, {len(findings)} findings")
    emit(
        {"scheme": path, "concepts": len(scheme.concepts), "findings": findings},
        output,
    )
    exit_with(1 if findings else 0)


@app.command("init-skos")
def init_skos(
    ctx: typer.Context,
    folder: str | None = typer.Argument(
        None,
        help="Root of the knowledge base (default: the folder of the manifest, "
        "else this folder).",
    ),
    name: str | None = typer.Option(
        None,
        "--name",
        help="Name in the namespace urn:local:<name>: (default: the folder name).",
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Check the scheme in use against its policy instead. Exit 1 on a finding.",
    ),
    skos_scheme: str | None = SKOS_SCHEME_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Write a SKOS concept scheme, skos.ttl, and its policy, skos.yaml.

    Both go at the root of the knowledge base, and the manifest gains
    skos.scheme. It refuses to overwrite either file. With --check, it checks the
    scheme in use against its policy instead.
    """
    from duckdb_vectors.skos import (
        POLICY_NAME,
        SCHEME_NAME,
        policy_template,
        scheme_template,
        slug,
    )

    with usage_errors():
        manifest = state_of(ctx).manifest()
    if folder is not None:
        root = Path(folder).expanduser()
    elif manifest is not None:
        root = manifest.folder
    else:
        root = Path.cwd()
    if check:
        _check_scheme(ctx, skos_scheme, root, output)
        return
    if not root.is_dir():
        raise typer.BadParameter(f"{root}: not a folder")
    scheme_file, policy_file = root / SCHEME_NAME, root / POLICY_NAME
    for target in (scheme_file, policy_file):
        if target.exists():
            raise typer.BadParameter(f"{target} exists; nothing written")
    label = slug(name or root.resolve().name)
    scheme_file.write_text(scheme_template(label), encoding="utf-8")
    policy_file.write_text(policy_template(label), encoding="utf-8")
    say(f"wrote {scheme_file} and {policy_file}")
    updated = None
    if manifest is not None and manifest.path is not None:
        relative = os.path.relpath(scheme_file.resolve(), manifest.folder)
        text = manifest.path.read_text(encoding="utf-8")
        updated = _manifest_with_scheme(text, Path(relative).as_posix())
        if updated is None:
            say(f"{manifest.path} already has a skos section; left unchanged")
        else:
            manifest.path.write_text(updated, encoding="utf-8")
            say(f"set skos.scheme in {manifest.path}")
    else:
        say(
            "hint: set skos.scheme in the manifest, or pass "
            f"--skos-scheme {scheme_file}"
        )
    emit(
        {
            "scheme": str(scheme_file.resolve()),
            "policy": str(policy_file.resolve()),
            "manifest_updated": updated is not None,
        },
        output,
    )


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
        "value": manifest.recursive if manifest else False,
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
