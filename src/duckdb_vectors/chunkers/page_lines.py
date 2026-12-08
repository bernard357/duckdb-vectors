"""Find and drop the lines that a document repeats at the edge of its pages.

Many PDFs repeat a running header or footer on every page: a document title, a
chapter name, a notice, a page number. That text lands in every chunk, dilutes
the embeddings, makes keyword search match on boilerplate and wastes the
context of the agent. :func:`drop_repeated_lines` reads the text of every page
of a document and drops these lines before the pages are cut into windows.

A line is a candidate when it is among the first or the last
:data:`EDGE_LINES` lines of a page that carry text. Lines are compared with
digits and spaces folded, so ``Page 3 of 50`` and ``Page 4 of 50`` are the
same line. A candidate is dropped when it is found on at least
:data:`MIN_REPEATS` pages and on at least :data:`MIN_SHARE` of the pages of
the document, or of its odd pages, or of its even pages, so that headers that
alternate between odd and even pages are found too. A document of fewer than
:data:`MIN_PAGES` pages is left as it is, and a line in the middle of a page is
never dropped.
"""

import math
import re
from collections import Counter

EDGE_LINES = 3
MIN_PAGES = 4
MIN_REPEATS = 3
MIN_SHARE = 0.5

_DIGITS = re.compile(r"\d+")
_SPACES = re.compile(r"\s+")


def line_key(line: str) -> str:
    """The form under which two lines are the same: digits and spaces folded."""
    return _SPACES.sub(" ", _DIGITS.sub("#", line)).strip().casefold()


def _edge_indexes(lines: list[str]) -> list[int]:
    """The indexes of the first and last lines of a page that carry text."""
    filled = [index for index, line in enumerate(lines) if line_key(line)]
    return sorted(set(filled[:EDGE_LINES] + filled[-EDGE_LINES:]))


def _is_frequent(count: int, pages: int) -> bool:
    return pages > 0 and count >= max(MIN_REPEATS, math.ceil(MIN_SHARE * pages))


def drop_repeated_lines(
    pages: dict[int, str],
) -> tuple[dict[int, str], list[str]]:
    """The pages without their running headers and footers, and the lines dropped.

    ``pages`` maps 1-based page numbers to page texts. The dropped lines are
    listed once each, as first seen, in page order.
    """
    if len(pages) < MIN_PAGES:
        return dict(pages), []
    split = {number: text.splitlines() for number, text in pages.items()}
    edges = {number: _edge_indexes(lines) for number, lines in split.items()}
    seen: dict[str, Counter[int]] = {}
    for number, lines in split.items():
        for key in {line_key(lines[index]) for index in edges[number]}:
            seen.setdefault(key, Counter())[number % 2] += 1
    odd = sum(1 for number in pages if number % 2)
    sizes = {1: odd, 0: len(pages) - odd}
    frequent = {
        key
        for key, parity in seen.items()
        if _is_frequent(sum(parity.values()), len(pages))
        or any(_is_frequent(parity[side], sizes[side]) for side in (0, 1))
    }
    cleaned: dict[int, str] = {}
    removed: dict[str, str] = {}
    for number in sorted(split):
        lines = split[number]
        dropped = {i for i in edges[number] if line_key(lines[i]) in frequent}
        for index in sorted(dropped):
            removed.setdefault(line_key(lines[index]), lines[index].strip())
        if dropped:
            cleaned[number] = "\n".join(
                line for index, line in enumerate(lines) if index not in dropped
            )
        else:
            cleaned[number] = pages[number]
    return cleaned, list(removed.values())
