"""Propose the vocabulary of a folder of pages, and report its coverage.

Runs the assess pass of duckdb-vectors, topics and/or SKOS, with no model, and
writes the proposals and a coverage report to an output folder for a person to
review. It never writes over a curated file: the proposals go to ``--out``,
not to the pages, unless ``--out`` is the pages folder and the file is absent.

    python assess_collection.py PAGES [--topics] [--skos] [--max-topics 20]
        [--name NAME] [--out FOLDER] [--top 10]

With neither ``--topics`` nor ``--skos``, both run. Exit 0 when the proposals
are written, 1 when nothing was written or a curated file would be replaced.
"""

import argparse
import io
import sys
from pathlib import Path

from duckdb_vectors.annotation.assessment import (
    Proposal,
    assess_skos,
    assess_topics,
    scheme_turtle,
    topics_yaml,
)

TOPICS_FILE = ".topics.yaml"
SKOS_FILE = ".skos.ttl"


def report(kind: str, proposal: Proposal, top: int) -> str:
    """A Markdown coverage report: the widest candidates and the gaps."""
    lines = [
        f"## {kind}",
        "",
        f"{len(proposal.candidates)} candidates from {proposal.pages} pages; "
        f"{len(proposal.unmatched)} pages match none; "
        f"{proposal.folded} spellings folded.",
        "",
        "| Candidate | Pages | Found in | Aliases |",
        "| --- | --- | --- | --- |",
    ]
    widest = sorted(
        proposal.candidates, key=lambda c: (-len(c.pages), c.label.casefold())
    )
    for candidate in widest[:top]:
        aliases = ", ".join(candidate.aliases) or "-"
        lines.append(
            f"| {candidate.label} | {len(candidate.pages)} | {candidate.detail} "
            f"| {aliases} |"
        )
    lines += ["", "Pages that match no candidate:", ""]
    lines += [f"- {name}" for name in proposal.unmatched] or ["- none"]
    return "\n".join(lines) + "\n"


def write(target: Path, text: str, pages: Path) -> bool:
    """Write ``text`` unless it would replace a curated file in the pages."""
    if target.exists() and target.parent.resolve() == pages.resolve():
        print(f"refused: {target} is curated; review the proposal instead")
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target}")
    return True


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pages", type=Path, help="Folder of Markdown pages.")
    parser.add_argument("--topics", action="store_true", help="Propose topics.")
    parser.add_argument("--skos", action="store_true", help="Propose a scheme.")
    parser.add_argument("--max-topics", type=int, default=20)
    parser.add_argument("--name", help="SKOS namespace name (default: folder).")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("assess-proposals"),
        help="Where the proposals and coverage.md go.",
    )
    parser.add_argument("--top", type=int, default=10, help="Candidates to list.")
    args = parser.parse_args(argv)
    if not args.pages.is_dir():
        print(f"{args.pages}: not a folder", file=sys.stderr)
        return 1
    if not 1 <= args.max_topics <= 50:
        print("--max-topics takes 1 to 50", file=sys.stderr)
        return 1
    both = not (args.topics or args.skos)
    sections = ["# Assess report", "", f"Pages: `{args.pages}`", ""]
    written = True
    if args.topics or both:
        proposal = assess_topics(args.pages, max_topics=args.max_topics)
        if not proposal.pages:
            print(f"{args.pages}: no Markdown page", file=sys.stderr)
            return 1
        sections.append(report("Topics", proposal, args.top))
        written &= write(args.out / TOPICS_FILE, topics_yaml(proposal), args.pages)
    if args.skos or both:
        proposal = assess_skos(args.pages, max_concepts=args.max_topics)
        if not proposal.pages:
            print(f"{args.pages}: no Markdown page", file=sys.stderr)
            return 1
        name = args.name or args.pages.resolve().name
        sections.append(report("SKOS concepts", proposal, args.top))
        written &= write(
            args.out / SKOS_FILE, scheme_turtle(proposal, name), args.pages
        )
    text = "\n".join(sections)
    print(text)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "coverage.md").write_text(text, encoding="utf-8")
    print(f"wrote {args.out / 'coverage.md'}")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
