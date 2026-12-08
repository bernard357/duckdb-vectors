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
"""

import argparse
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
from duckdb_vectors.manifest import ManifestError, load_manifest

FIELDS = {
    "title": ["title: $.document.title"],
    "breadcrumbs": ["breadcrumbs: $.breadcrumbs"],
    "notes": ["notes: $.notes"],
    "context": ["context: $.retrieval.context"],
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


def verdict(row: dict) -> str:
    low, high = row["ci95"]
    if row["significant"]:
        return "counts" if row["difference"] > 0 else "counted loss"
    if low > 0 or high < 0:
        return "not shown after correction"
    return "no effect shown"


def table(campaigns: dict[str, dict]) -> str:
    """One Markdown table over every model and scenario, in campaign order."""
    first = next(iter(campaigns.values()))
    k = first["k"]
    lines = [
        f"| Model | Scenario | Mode | Failure@{k} | Gain | 95% interval | p | "
        "p (Holm) | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for model, campaign in campaigns.items():
        for row in campaign["scenarios"]:
            low, high = row["ci95"]
            lines.append(
                f"| {model} | {row['name']} | {row['mode']} | {row['failure']:.3f} | "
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
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        reference = load_reference_set(args.reference_set)
        baseline = load_manifest(args.baseline)
    except (ReferenceError, ManifestError) as error:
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
    if args.dry_run:
        for model in models:
            for name in names:
                print(f"- {model}: {name}")
        return 0

    results = Path(args.results or Path(baseline.work) / "results")
    campaigns: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as scratch:
        folder = args.scenarios or write_matrix(generated, Path(scratch) / "matrix")
        for model in models:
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
                    results=results / f"annotations-{slug(model)}-{args.split}",
                    time_embedding=args.time_embedding,
                )
            except (CampaignError, ManifestError) as error:
                print(f"{model}: {error}", file=sys.stderr)
                return 1
            campaigns[model] = campaign
            print(f"{model}: {target}")
    print()
    print(table(campaigns))
    return 0


if __name__ == "__main__":
    sys.exit(main())
