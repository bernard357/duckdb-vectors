"""Check a questions file before a campaign, and print its digest.

Loads the file with the package, which refuses a malformed document, a
duplicate id, a split other than dev or test, and a bad hash shape. Then reports
what a person should read before scoring: the questions per split, a test split
too small to conclude anything, the stale hashes and, with ``--pages``, the
evidence that points to a page that is not in the folder.

    python validate_reference_set.py FILE [--pages FOLDER] [--min-test 30]

Exit 0 when the set is usable, 1 on a rejection or a dangling page.
"""

import argparse
import io
import sys
from collections import Counter
from pathlib import Path

from duckdb_vectors.evaluation.reference import (
    ReferenceError,
    content_hash,
    load_reference_set,
)


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="The questions file (YAML).")
    parser.add_argument("--pages", type=Path, help="Check the evidence pages here.")
    parser.add_argument(
        "--min-test",
        type=int,
        default=30,
        help="Warn when the test split has fewer questions.",
    )
    args = parser.parse_args(argv)
    try:
        reference = load_reference_set(args.file)
    except ReferenceError as error:
        print(f"rejected: {error}")
        return 1
    summary = reference.summary()
    print(f"# Questions {args.file}\n")
    print(f"- digest: {summary['digest']}")
    print(f"- questions: {summary['questions']}")
    print(f"- splits: {summary['splits']}")
    print(f"- grading channels: {summary['channels']}\n")

    cells = Counter(question.split for question in reference.questions)
    print("| Split | Questions |\n| --- | --- |")
    for split in ("dev", "test", ""):
        if cells[split]:
            print(f"| {split or 'not split'} | {cells[split]} |")

    stale = [
        question
        for question in reference.questions
        if question.hash != content_hash(question.question, question.quotes)
    ]
    print("\n## Warnings\n")
    warned = False
    if cells["test"] < args.min_test:
        print(
            f"- test: {cells['test']} questions, fewer than {args.min_test}; "
            "its intervals will be wide"
        )
        warned = True
    if stale:
        print(
            f"- {len(stale)} questions have a stale hash: run review-questions "
            "(or hash-questions after a cosmetic edit)"
        )
        warned = True
    if not summary["channels"].get("human"):
        print("- no human grade yet: every grade comes from the agent")
        warned = True
    if not warned:
        print("- none")

    status = 0
    if args.pages:
        missing = sorted(
            {
                evidence.page
                for question in reference.questions
                for evidence in question.evidence
                if evidence.page and not (args.pages / evidence.page).is_file()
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
