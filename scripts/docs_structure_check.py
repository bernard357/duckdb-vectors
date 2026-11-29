"""Check the structure of the documentation source.

Fails when a page is missing from the sidebar, has no ``description``, or
exceeds its word budget. Include fragments (``_*.md``) and pages with
``redirect: true`` are exempt from the sidebar rule. The budgets are 600 words
for ``index.md``, 1,200 for ``*-tutorial.md`` and 2,500 for other pages, unless
the front matter sets ``budget:``. Words are counted on the body, with includes
expanded and fenced code left out. A page also fails when three or more
consecutive list items before its first H2 link to anchors of the same page: the
"On this page" aside already shows that table of contents.

Three heading rules apply to the genres of a page, read from its name. A step
heading of a tutorial, guide or procedure reads ``Step N: <verb> <object>``,
with a colon. The last section of a reading page (tutorial, guide, procedure,
workbook) is ``Next steps``, and that of a reference is ``See also``. The H1 of
a page equals its sidebar label, without the badge, unless the front matter
sets ``sidebar_label:`` to that label. Headings inside fenced code are ignored.
A page without ``redirect: true`` also fails on a stub section, an H2 whose body
is only a "Moved to" link: old anchors belong to ``.vitepress/redirects.json``.
"""

import argparse
import re
import sys
from pathlib import Path

from docs_site import (
    DEFAULT_ROOT,
    FENCE,
    Page,
    count_words,
    read_pages,
    read_sidebar,
    sidebar_labels,
    sidebar_stems,
)

BUDGET_INDEX = 600
BUDGET_TUTORIAL = 1200
BUDGET_DEFAULT = 2500
TOC_LINKS = 3
STEP_GENRES = ("-tutorial", "-guide", "-procedure")
READING_GENRES = (*STEP_GENRES, "-workbook")
DASHED_STEP = re.compile(r"^Step \d+\s*[\u2014\u2013-]")
STUB_BODY = re.compile(r"^Moved to\b[^\n]*\]\([^)\n]*\)[^\n]*$")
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


def headings(body: str, level: int) -> list[str]:
    """Return the headings of one level, leaving out fenced code."""
    prefix = "#" * level + " "
    texts = [
        line[len(prefix) :].strip()
        for line in FENCE.sub("", body).splitlines()
        if line.startswith(prefix)
    ]
    return [re.sub(r"\s*\{#[^}]*\}$", "", text) for text in texts]


def stub_sections(body: str) -> list[str]:
    """Return the H2 titles whose body is only a "Moved to" link."""
    found = []
    for chunk in re.split(r"^## ", FENCE.sub("", body), flags=re.MULTILINE)[1:]:
        title, _, rest = chunk.partition("\n")
        text = rest.strip()
        if STUB_BODY.match(text):
            found.append(re.sub(r"\s*\{#[^}]*\}$", "", title.strip()))
    return found


def check_headings(page: Page, label: str | None) -> list[str]:
    """Return the violations of the step, closing and H1 rules of a page."""
    name, stem, problems = page.path.name, page.stem, []
    h2s = headings(page.body, 2)
    if stem.endswith(STEP_GENRES):
        for text in h2s:
            if DASHED_STEP.match(text):
                problems.append(
                    f"{name}: step heading '{text}' should read "
                    "'Step N: <verb> <object>'"
                )
    expected = "See also" if stem.endswith("-reference") else "Next steps"
    if stem.endswith((*READING_GENRES, "-reference")):
        last = h2s[-1] if h2s else None
        if last != expected:
            problems.append(
                f"{name}: the last section is '{last}', expected '{expected}'"
            )
    h1s = headings(page.body, 1)
    if label is not None and h1s and h1s[0] != label:
        if page.sidebar_label != label:
            problems.append(
                f"{name}: H1 '{h1s[0]}' differs from the sidebar label '{label}'"
            )
    return problems


def check_structure(root: Path = DEFAULT_ROOT) -> list[str]:
    """Return one message per violation found under ``root``."""
    pages = read_pages(root)
    linked = sidebar_stems(read_sidebar(root))
    labels = sidebar_labels(root)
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
        problems.extend(check_headings(page, labels.get(stem)))
        for title in stub_sections(page.body):
            problems.append(f'{name}: section "{title}" is only a "Moved to" link')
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
