"""Check a reference set before a campaign, and print its digest.

Loads the set with the package, which refuses an unrated question, a valid
question with no golden passage, a duplicate id, an unknown stratum, a split
other than dev or test, and a missing licence. Then reports what a person
should read before scoring: the questions per split and stratum, the strata
too small to conclude anything, and, with ``--pages``, the evidence that points
to a page that is not in the folder.

    python validate_reference_set.py FILE [--pages FOLDER] [--min-test 30]

Exit 0 when the set is usable, 1 on a rejection or a dangling page.
"""

import argparse
import io
import sys
from collections import Counter
from pathlib import Path

from duckdb_vectors.evaluation.reference import ReferenceError, load_reference_set


def page_of(chunk: str) -> str:
    """The page of a chunk id such as ``refund-policy.md:0``."""
    return chunk.rsplit(":", 1)[0]


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="The reference set (YAML).")
    parser.add_argument("--pages", type=Path, help="Check the evidence pages here.")
    parser.add_argument(
        "--min-test",
        type=int,
        default=30,
        help="Warn when a stratum has fewer test questions.",
    )
    args = parser.parse_args(argv)
    try:
        reference = load_reference_set(args.file)
    except ReferenceError as error:
        print(f"rejected: {error}")
        return 1
    summary = reference.summary()
    print(f"# Reference set {args.file}\n")
    print(f"- corpus: {summary['corpus']}")
    print(f"- licence: {summary['licence']}")
    print(f"- digest: {summary['digest']}")
    print(f"- questions: {summary['questions']}, valid: {summary['valid']}")
    verified = reference.provenance.get("verified_by")
    print(f"- verified by: {verified or 'nobody recorded'}\n")

    valid = [q for q in reference.questions if q.valid]
    cells = Counter((q.stratum, q.split) for q in valid)
    print("| Stratum | Dev | Test |\n| --- | --- | --- |")
    for stratum in sorted({q.stratum for q in valid}):
        print(f"| {stratum} | {cells[stratum, 'dev']} | {cells[stratum, 'test']} |")
    small = sorted(
        stratum
        for stratum in {q.stratum for q in valid}
        if cells[stratum, "test"] < args.min_test
    )
    print("\n## Warnings\n")
    for stratum in small:
        print(
            f"- {stratum}: {cells[stratum, 'test']} test questions, fewer than "
            f"{args.min_test}; its intervals will be wide"
        )
    if not verified:
        print("- no verified_by in the provenance: has a person checked the grades?")
    if not small and verified:
        print("- none")

    status = 0
    if args.pages:
        missing = sorted(
            {
                page_of(e.chunk)
                for q in reference.questions
                for e in q.evidence
                if not (args.pages / page_of(e.chunk)).is_file()
            }
        )
        print("\n## Evidence pages\n")
        for page in missing:
            print(f"- {page}: not in {args.pages}")
        if missing:
            status = 1
        else:
            print(f"- every page of the evidence is in {args.pages}")
    return status


if __name__ == "__main__":
    sys.exit(main())
