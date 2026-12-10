"""Score the annotation matrix of a corpus: method × placement × keyword index × model.

A campaign scores one folder of scenarios with one embedder. This script builds
the matrix around it: the scenarios of every annotation method, each before and
after the text, with and without the keyword index, then runs one campaign per
embedding model with the same functions as ``duckdb-vectors evaluate-campaign``
(:func:`duckdb_vectors.evaluation.campaign.run_campaign`), and prints one
Markdown table. Each model is its own family of tests, with its own Holm
correction, as in the command; the vocabulary files in use are recorded by
digest in each ``campaign.json``. It never replaces the command: a single
campaign is ``evaluate-campaign``, and this script only repeats it.

    $ .venv/bin/python -m scripts.benchmark_annotations \\
        --baseline kb/.duckdb-vectors.yaml \\
        --reference-set kb/reference-set.yaml \\
        --models local:minishlab/potion-multilingual-128M \\
        --models local:BAAI/bge-small-en-v1.5 --split dev

With ``--scenarios DIR``, the scenarios of DIR are the matrix and nothing is
generated. ``--methods`` narrows the generated matrix, ``--placements`` and
``--bm25`` its axes. ``--dry-run`` prints the matrix and writes nothing.

With ``--prompt FILE`` (repeatable; ``default`` is the packaged prompt), each
prompt gets its own copy of the pages and its own work folder under
``RESULTS/prompts/NAME``. The script writes the section contexts of each copy
with the generation model of the baseline, or ``--generation-model``, then runs
the same campaigns on every copy and adds a table of the contexts: median words,
output tokens and cost. ``--seed-cache DIR`` copies cached answers, such as the
``cache/context`` folder of an earlier run, into each work folder, so a prompt
already answered costs nothing; it defaults to that folder of the baseline.
"""

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

from duckdb_vectors.evaluation.campaign import (
    CampaignError,
    entries_of,
    run_campaign,
    scenario_paths,
    vocabulary_digests,
)
from duckdb_vectors.evaluation.reference import ReferenceError, load_reference_set
from duckdb_vectors.generation.prompts import Prompt, custom_prompt
from duckdb_vectors.manifest import Manifest, ManifestError, load_manifest

PROMPT_KEY = "generate-section-context"
DEFAULT_PROMPT = "contextual-header"

FIELDS = {
    "title": ["title: $.document.title"],
    "breadcrumbs": ["breadcrumbs: $.breadcrumbs"],
    "notes": ["notes: $.notes"],
    "context": ["context: $.context"],
    "topics": ["topics: $.topics[*]"],
    "skos-labels": ["concepts: $.skos.labels[*]"],
    "skos-broader": ["broader: $.skos.broader[*]"],
}
PLACEMENTS = ("prefix", "suffix")


def slug(model: str) -> str:
    """A folder name for a model string."""
    return "".join(c if c.isalnum() or c in "-." else "-" for c in model).strip("-")


def matrix(
    methods: list[str], placements: list[str], bm25: list[bool]
) -> dict[str, dict]:
    """The scenario manifests of the matrix, by name."""
    scenarios = {}
    for method in methods:
        for side in placements:
            for keywords in bm25:
                name = f"{method}-{side}" + ("" if keywords else "-vector")
                scenarios[name] = {
                    "version": 1,
                    side: {"fields": FIELDS[method]},
                    "bm25": keywords,
                }
    return scenarios


def write_matrix(scenarios: dict[str, dict], folder: Path) -> Path:
    """Write the scenario manifests into ``folder``; returns it."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in scenarios.items():
        text = yaml.safe_dump(data, sort_keys=False)
        (folder / f"{name}.yaml").write_text(text, encoding="utf-8")
    return folder


def prompts_of(values: list[str]) -> dict[str, Prompt]:
    """The prompts to compare, by copy name; ``default`` is the packaged one.

    Raises ``ValueError`` for a missing file or a prompt without placeholders.
    """
    prompts = {}
    for value in values:
        if value == "default":
            prompts["default"] = custom_prompt(PROMPT_KEY, None, DEFAULT_PROMPT)
            continue
        path = Path(value)
        if not path.is_file():
            raise ValueError(f"prompt file {value} not found")
        prompts[path.stem] = custom_prompt(PROMPT_KEY, str(path), DEFAULT_PROMPT)
    return prompts


def annotate_copy(
    baseline: Manifest,
    prompt: Prompt,
    root: Path,
    spec: str,
    seed: Path | None,
) -> tuple[Manifest, dict]:
    """Copy the pages under ``root``, write their contexts with ``prompt``.

    Returns the manifest of the copy, with the baseline's other settings, and
    the report of ``annotate``. The baseline pages are left as they are.
    """
    from duckdb_vectors.annotation.annotate import annotate
    from duckdb_vectors.generation import Model

    pages, work = root / "pages", root / "work"
    if pages.exists():
        shutil.rmtree(pages)
    shutil.copytree(baseline.pages, pages, ignore=shutil.ignore_patterns(".DS_Store"))
    if seed is not None and seed.is_dir():
        shutil.copytree(seed, work / "cache" / "context", dirs_exist_ok=True)
    chunking = {
        **baseline.chunking.options(),
        "drop_repeated_lines": baseline.chunking.drop_repeated_lines,
    }
    config = baseline.annotation
    model = Model(spec, attributes=baseline.attributes("annotation", spec))
    report = annotate(
        pages,
        work,
        model,
        workers=config.workers,
        max_document_chars=config.max_document_chars,
        force=True,
        write_to=config.write_to,
        chunking=chunking,
        prompt=prompt,
    )
    copy = baseline.model_copy(
        update={
            "pages": str(pages),
            "work": str(work),
            "database": str(root / "index.duckdb"),
        }
    )
    return copy, report


def projects_context(scenarios: list[dict]) -> bool:
    """Whether a scenario projects ``$.context``, where ``annotate`` writes."""
    return any(
        field.split(":", 1)[-1].strip() == "$.context"
        for data in scenarios
        for side in PLACEMENTS
        for field in (data.get(side) or {}).get("fields", [])
    )


def contexts_table(reports: dict[str, dict]) -> str:
    """One Markdown row per prompt: what its contexts cost and how long they are."""
    lines = [
        "| Prompt | Label | Median words | Output tokens | Calls | Cost (USD) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, report in reports.items():
        usage = report.get("usage", {})
        cost = usage.get("usd_estimate")
        lines.append(
            f"| {name} | {report['prompt']} | {report['median_words']} | "
            f"{usage.get('output_tokens', 0)} | {usage.get('calls', 0)} | "
            f"{'n/a' if cost is None else f'{cost:.2f}'} |"
        )
    return "\n".join(lines)


def verdict(row: dict) -> str:
    low, high = row["ci95"]
    if row["significant"]:
        return "counts" if row["difference"] > 0 else "counted loss"
    if low > 0 or high < 0:
        return "not shown after correction"
    return "no effect shown"


def table(campaigns: dict[str, dict], prompts: dict[str, str] | None = None) -> str:
    """One Markdown table over every model and scenario, in campaign order.

    With ``prompts``, the campaigns are keyed by run and ``prompts`` names the
    prompt of each run, in a first column.
    """
    first = next(iter(campaigns.values()))
    k = first["k"]
    head = "| Prompt " if prompts else ""
    lines = [
        f"{head}| Model | Scenario | Mode | Failure@{k} | Gain | 95% interval | p | "
        "p (Holm) | Verdict |",
        "| --- " * (10 if prompts else 9) + "|",
    ]
    for key, campaign in campaigns.items():
        model = campaign["backend"] if prompts else key
        cell = f"| {prompts[key]} " if prompts else ""
        for row in campaign["scenarios"]:
            low, high = row["ci95"]
            lines.append(
                f"{cell}| {model} | {row['name']} | {row['mode']} | "
                f"{row['failure']:.3f} | "
                f"{row['difference']:+.3f} | [{low:+.3f}, {high:+.3f}] | "
                f"{row['p']:.4f} | {row['p_adjusted']:.4f} | {verdict(row)} |"
            )
    lines.append("")
    lines.append(
        f"{first['queries']} questions, {first['split']} split, reference set "
        f"{first['reference_set']['digest'][:16]}; Holm within each model."
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", type=Path, default=Path("."))
    parser.add_argument("--reference-set", type=Path, required=True)
    parser.add_argument("--scenarios", type=Path, help="Use these scenarios.")
    parser.add_argument(
        "--models",
        action="append",
        help="Embedding model; repeat for several (default: the baseline's).",
    )
    parser.add_argument(
        "--methods",
        action="append",
        choices=sorted(FIELDS),
        help="Methods of the generated matrix (default: all).",
    )
    parser.add_argument(
        "--placements", action="append", choices=PLACEMENTS, help="Default: both."
    )
    parser.add_argument(
        "--bm25",
        choices=("both", "on", "off"),
        default="both",
        help="Keyword index axis of the generated matrix.",
    )
    parser.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--results", type=Path, help="Default: work/results.")
    parser.add_argument("--index-dir", type=Path)
    parser.add_argument("--time-embedding", action="store_true")
    parser.add_argument(
        "--prompt",
        action="append",
        help="Annotate a copy of the pages with this prompt file, or `default`; "
        "repeat to compare prompts.",
    )
    parser.add_argument(
        "--generation-model", help="Default: annotation.model of the baseline."
    )
    parser.add_argument(
        "--seed-cache",
        type=Path,
        help="Cached answers to copy in each work folder "
        "(default: cache/context of the baseline's work folder).",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        reference = load_reference_set(args.reference_set)
        baseline = load_manifest(args.baseline)
        prompts = prompts_of(args.prompt or [])
    except (ReferenceError, ManifestError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    models = args.models or [baseline.embeddings.model]
    bm25 = {"both": [True, False], "on": [True], "off": [False]}[args.bm25]
    generated = (
        {}
        if args.scenarios
        else matrix(
            args.methods or list(FIELDS), args.placements or list(PLACEMENTS), bm25
        )
    )
    names = (
        [p.stem for p in scenario_paths(args.scenarios)]
        if args.scenarios
        else list(generated)
    )
    print(
        f"{len(names)} scenarios × {len(models)} models on {args.split}; "
        f"reference set {reference.digest()[:16]}; vocabularies "
        f"{sorted(vocabulary_digests(baseline.vocabulary_folder)) or 'none'}"
    )
    if prompts:
        loaded = (
            [
                yaml.safe_load(p.read_text()) or {}
                for p in scenario_paths(args.scenarios)
            ]
            if args.scenarios
            else list(generated.values())
        )
        if not projects_context(loaded):
            print(
                "--prompt compares contexts, but no scenario projects $.context",
                file=sys.stderr,
            )
            return 1
    if args.dry_run:
        for name, prompt in prompts.items():
            print(f"- prompt {name}: {prompt.label}")
        for model in models:
            for name in names:
                print(f"- {model}: {name}")
        return 0

    results = Path(args.results or Path(baseline.work) / "results")
    if prompts:
        return compare_prompts(args, baseline, reference, prompts, models, generated)
    campaigns: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as scratch:
        folder = args.scenarios or write_matrix(generated, Path(scratch) / "matrix")
        for model in models:
            campaign = run_one(args, baseline, reference, folder, model, results, "")
            if campaign is None:
                return 1
            campaigns[model] = campaign
    print()
    print(table(campaigns))
    return 0


def run_one(
    args: argparse.Namespace,
    baseline: Manifest,
    reference,
    folder: Path,
    model: str,
    results: Path,
    prefix: str,
) -> dict | None:
    """One campaign of ``folder`` with ``model``; ``None`` after an error."""
    baseline.embeddings.model = model
    try:
        entries = entries_of(baseline, scenario_paths(folder), None)
        campaign, target = run_campaign(
            reference,
            baseline,
            entries,
            split=args.split,
            k=str(args.k),
            index_dir=args.index_dir,
            results=results / f"annotations-{prefix}{slug(model)}-{args.split}",
            time_embedding=args.time_embedding,
        )
    except (CampaignError, ManifestError) as error:
        print(f"{model}: {error}", file=sys.stderr)
        return None
    print(f"{model}: {target}")
    return campaign


def compare_prompts(
    args: argparse.Namespace,
    baseline: Manifest,
    reference,
    prompts: dict[str, Prompt],
    models: list[str],
    generated: dict[str, dict],
) -> int:
    """Annotate one copy per prompt, then run every campaign on each copy."""
    results = Path(args.results or Path(baseline.work) / "results")
    spec = args.generation_model or baseline.annotation.model
    if not spec:
        print(
            "no generation model: set annotation.model in the baseline or pass "
            "--generation-model",
            file=sys.stderr,
        )
        return 1
    seed = args.seed_cache or Path(baseline.work) / "cache" / "context"
    reports: dict[str, dict] = {}
    campaigns: dict[str, dict] = {}
    names: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as scratch:
        folder = args.scenarios or write_matrix(generated, Path(scratch) / "matrix")
        for name, prompt in prompts.items():
            root = results / "prompts" / name
            try:
                copy, reports[name] = annotate_copy(baseline, prompt, root, spec, seed)
            except (OSError, ValueError, RuntimeError) as error:
                print(f"{name}: {error}", file=sys.stderr)
                return 1
            print(f"{name}: {reports[name]['sections']} contexts in {root}")
            for model in models:
                campaign = run_one(
                    args, copy, reference, folder, model, results, f"{name}-"
                )
                if campaign is None:
                    return 1
                campaigns[f"{name} {model}"] = campaign
                names[f"{name} {model}"] = name
    print()
    print(table(campaigns, names))
    print()
    print(contexts_table(reports))
    return 0


if __name__ == "__main__":
    sys.exit(main())
