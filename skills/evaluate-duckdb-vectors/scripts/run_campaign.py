"""Check that a campaign can run, then run ``duckdb-vectors evaluate-campaign``.

Before anything is indexed, it checks that the reference set loads, that every
scenario manifest agrees with the baseline on pages, work, embeddings, chunking
and annotation, and that every page named by the evidence is in the pages of
the baseline. Then it runs the command and prints where the results are.

    python run_campaign.py --reference-set FILE --scenarios DIR
        [--baseline MANIFEST] [--split dev|test|all] [--k 10]
        [--results DIR] [--time-embedding] [--check-only]

Exit 1 when a check fails, else the exit status of the command.
"""

import argparse
import io
import subprocess
import sys
from pathlib import Path

from duckdb_vectors.evaluation.campaign import (
    CampaignError,
    entries_of,
    scenario_paths,
)
from duckdb_vectors.evaluation.reference import ReferenceError, load_reference_set
from duckdb_vectors.manifest import ManifestError, load_manifest


def command() -> list[str]:
    """The CLI of the package this interpreter imported for the checks.

    Another ``duckdb-vectors`` on the PATH may be another version, with other
    rules: the checks and the run must use the same one.
    """
    return [sys.executable, "-c", "from duckdb_vectors.cli import app; app()"]


def check(args: argparse.Namespace) -> list[str]:
    """Every reason the campaign would be refused or would be meaningless."""
    problems: list[str] = []
    try:
        reference = load_reference_set(args.reference_set)
    except ReferenceError as error:
        return [str(error)]
    try:
        baseline = load_manifest(args.baseline)
    except ManifestError as error:
        return [str(error)]
    try:
        entries = entries_of(baseline, scenario_paths(args.scenarios), None)
    except (CampaignError, ManifestError) as error:
        problems.append(str(error))
        entries = []
    pages = Path(baseline.pages)
    missing = sorted(
        {
            e.chunk.rsplit(":", 1)[0]
            for q in reference.questions
            for e in q.evidence
            if not (pages / e.chunk.rsplit(":", 1)[0]).is_file()
        }
    )
    if missing:
        problems.append(
            f"the evidence names pages that are not in {pages}: {', '.join(missing)}"
        )
    valid = [q for q in reference.questions if q.valid]
    if args.split != "all" and not any(q.split == args.split for q in valid):
        problems.append(f"no valid question in the {args.split} split")
    print(
        f"reference set {reference.digest()[:16]}: {len(valid)} valid questions; "
        f"{len(entries)} scenarios against {baseline.path}"
    )
    return problems


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference-set", type=Path, required=True)
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument(
        "--baseline", type=Path, default=Path("."), help="Manifest or its folder."
    )
    parser.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--index-dir", type=Path)
    parser.add_argument("--time-embedding", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)
    problems = check(args)
    for problem in problems:
        print(f"refused: {problem}")
    if problems:
        return 1
    if args.check_only:
        print("checks passed; nothing run")
        return 0
    if args.split == "test":
        print("scoring the test split: do it once, with the scenarios chosen on dev")
    baseline = load_manifest(args.baseline)
    run = [
        *command(),
        "--manifest",
        str(baseline.path),
        "evaluate-campaign",
        "--reference-set",
        str(args.reference_set),
        "--scenarios",
        str(args.scenarios),
        "--split",
        args.split,
        "--k",
        str(args.k),
    ]
    if args.results:
        run += ["--results", str(args.results)]
    if args.index_dir:
        run += ["--index-dir", str(args.index_dir)]
    if args.time_embedding:
        run.append("--time-embedding")
    print("running:", " ".join(run[len(command()) :]))
    return subprocess.run(run, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
