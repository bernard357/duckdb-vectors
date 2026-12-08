"""Write the scenario manifests of a campaign, one per annotation method.

A scenario manifest sets only a projection: ``prefix``, ``suffix`` and
``bm25``. The baseline manifest of the campaign owns the pages, the work
folder, the embeddings, the chunking and the annotation model.

    python write_scenarios.py --method context --method topics [--combine]
        [--placement prefix|suffix] [--vector-only] [--out scenarios]
        [--reference-set reference-set.yaml]

Each file is validated by loading it with the package. The script prints the
``evaluate-campaign`` command that scores them. Exit 1 when a file exists, a
method is unknown or a manifest does not load.
"""

import argparse
import io
import sys
from pathlib import Path

import yaml

from duckdb_vectors.manifest import ManifestError, load_manifest

RECIPES: dict[str, dict[str, list[str]]] = {
    "title": {"prefix": ["title: $.document.title"]},
    "path": {"prefix": ["path: $.document.path"]},
    "breadcrumbs": {"prefix": ["breadcrumbs: $.breadcrumbs"]},
    "notes": {"suffix": ["notes: $.notes"]},
    "context": {"prefix": ["context: $.retrieval.context"]},
    "topics": {"prefix": ["topics: $.topics[*]"]},
    "skos-labels": {"prefix": ["concepts: $.skos.labels[*]"]},
    "skos-hierarchy": {
        "prefix": ["concepts: $.skos.labels[*]"],
        "suffix": ["broader: $.skos.broader[*]", "narrower: $.skos.narrower[*]"],
    },
}
NEEDS = {
    "notes": "annotate",
    "breadcrumbs": "annotate",
    "context": "annotate with annotation.model",
    "topics": "a reviewed .topics.yaml, then annotate",
    "skos-labels": "a reviewed .skos.ttl, then annotate",
    "skos-hierarchy": "a reviewed .skos.ttl, then annotate",
}


def projection(methods: list[str], placement: str | None) -> dict[str, list[str]]:
    """The prefix and suffix fields of ``methods``, in their order."""
    placed: dict[str, list[str]] = {"prefix": [], "suffix": []}
    for method in methods:
        recipe = RECIPES[method]
        if placement and len(methods) == 1 and sum(map(len, recipe.values())) == 1:
            placed[placement] += [
                field for fields in recipe.values() for field in fields
            ]
            continue
        for side, fields in recipe.items():
            placed[side] += fields
    return placed


def scenario(name: str, methods: list[str], placed: dict, bm25: bool) -> str:
    """The text of one scenario manifest, with a comment that says what it needs."""
    needs = sorted({NEEDS[m] for m in methods if m in NEEDS}) or ["nothing"]
    data: dict = {"version": 1}
    for side in ("prefix", "suffix"):
        if placed[side]:
            data[side] = {"fields": placed[side]}
    data["bm25"] = bm25
    header = (
        f"# Scenario {name}: {', '.join(methods)}. Needs {'; '.join(needs)}.\n"
        "# Written by write_scenarios.py for `evaluate-campaign --scenarios`.\n"
    )
    return header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--method",
        action="append",
        required=True,
        choices=sorted(RECIPES),
        help="Annotation to project; repeat for several.",
    )
    parser.add_argument(
        "--combine", action="store_true", help="One scenario with every method."
    )
    parser.add_argument(
        "--placement",
        choices=("prefix", "suffix"),
        help="Move a one-field method before or after the text.",
    )
    parser.add_argument(
        "--vector-only", action="store_true", help="Leave the keyword index out."
    )
    parser.add_argument("--out", type=Path, default=Path("scenarios"))
    parser.add_argument("--reference-set", default="reference-set.yaml")
    parser.add_argument("--force", action="store_true", help="Replace files.")
    args = parser.parse_args(argv)
    groups = [args.method] if args.combine else [[m] for m in args.method]
    args.out.mkdir(parents=True, exist_ok=True)
    status = 0
    for methods in groups:
        name = "-".join(methods)
        if args.placement and len(methods) == 1:
            name += f"-{args.placement}"
        if args.vector_only:
            name += "-vector"
        path = args.out / f"{name}.yaml"
        if path.exists() and not args.force:
            print(f"refused: {path} exists; pass --force to replace it")
            status = 1
            continue
        placed = projection(methods, args.placement)
        path.write_text(
            scenario(name, methods, placed, not args.vector_only), encoding="utf-8"
        )
        try:
            load_manifest(path)
        except ManifestError as error:
            print(f"invalid: {error}")
            status = 1
            continue
        print(f"wrote {path}")
    print(
        "\nScore them against the main manifest, on dev first:\n\n"
        f"  duckdb-vectors evaluate-campaign --reference-set {args.reference_set} "
        f"--scenarios {args.out} --split dev"
    )
    return status


if __name__ == "__main__":
    sys.exit(main())
