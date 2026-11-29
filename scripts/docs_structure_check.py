"""Check the structure of the documentation source.

Fails when a page is missing from the sidebar, has no ``description``, or
exceeds its word budget. Include fragments (``_*.md``) and pages with
``redirect: true`` are exempt from the sidebar rule. The budgets are 600 words
for ``index.md``, 1,200 for ``*-tutorial.md`` and 2,500 for other pages, unless
the front matter sets ``budget:``. Words are counted on the body, with includes
expanded and fenced code left out. A page also fails when three or more
consecutive list items before its first H2 link to anchors of the same page: the
"On this page" aside already shows that table of contents.
"""

import argparse
import re
import sys
from pathlib import Path

from docs_site import (
    DEFAULT_ROOT,
    Page,
    count_words,
    read_pages,
    read_sidebar,
    sidebar_stems,
)

BUDGET_INDEX = 600
BUDGET_TUTORIAL = 1200
BUDGET_DEFAULT = 2500
TOC_LINKS = 3
ANCHOR_ITEM = re.compile(r"^\s*[-*+]\s+\[[^\]]+\]\(#[^)]+\)\s*$")


def budget_of(page: Page) -> int:
    """Return the word budget of a page."""
    if page.budget is not None:
        return page.budget
    if page.stem == "index":
        return BUDGET_INDEX
    if page.stem.endswith("-tutorial"):
        return BUDGET_TUTORIAL
    return BUDGET_DEFAULT


def longest_toc_run(body: str) -> int:
    """Return the longest run of anchor-link items before the first H2."""
    longest = run = 0
    for line in body.splitlines():
        if line.startswith("## "):
            break
        run = run + 1 if ANCHOR_ITEM.match(line) else 0
        longest = max(longest, run)
    return longest


def check_structure(root: Path = DEFAULT_ROOT) -> list[str]:
    """Return one message per violation found under ``root``."""
    pages = read_pages(root)
    linked = sidebar_stems(read_sidebar(root))
    problems = []
    for stem in sorted(linked - set(pages)):
        problems.append(f"sidebar links to /{stem}, which is not a page")
    for stem, page in pages.items():
        name = page.path.name
        if not page.description:
            problems.append(f"{name}: no description in the front matter")
        if page.redirect:
            continue
        if stem != "index" and stem not in linked:
            problems.append(f"{name}: not in the sidebar")
        if longest_toc_run(page.body) >= TOC_LINKS:
            problems.append(
                f"{name}: table of contents in the body, the aside shows it"
            )
        words, budget = count_words(page.body), budget_of(page)
        if words > budget:
            problems.append(f"{name}: {words} words, over the budget of {budget}")
    return problems


def main(argv: list[str] | None = None) -> int:
    """Print the violations; return 1 when there is any."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    problems = check_structure(args.root)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
