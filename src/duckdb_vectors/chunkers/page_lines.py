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
    stats = RepeatedLines()
    for number, text in pages.items():
        stats.add(number, text)
    cleaned = {number: stats.clean(number, pages[number]) for number in sorted(pages)}
    return cleaned, stats.removed()


class RepeatedLines:
    """Find the repeated edge lines of a document one page at a time.

    :func:`drop_repeated_lines` keeps every page text in memory to make two
    passes over it. This class holds only what the decision needs: for each
    page, the indexes of its edge lines, and for each distinct edge line, how
    many pages of each parity carry it. A caller that can re-read a page, such
    as the PDF chunker spilling pages to disk, adds every page once, then cleans
    each page as it reads it again, so the document text is never held whole.

    ``add`` records one page; ``clean`` returns a page without the lines found
    on enough pages, and ``removed`` lists those lines once each, in page order.
    """

    def __init__(self) -> None:
        self._edges: dict[int, list[int]] = {}
        self._seen: dict[str, Counter[int]] = {}
        self._pages = 0
        self._odd = 0
        self._frequent: set[str] | None = None
        self._removed: dict[str, str] = {}

    def add(self, number: int, text: str) -> None:
        """Record the edge lines of one 1-based page."""
        lines = text.splitlines()
        edges = _edge_indexes(lines)
        self._edges[number] = edges
        self._pages += 1
        self._odd += number % 2
        for key in {line_key(lines[index]) for index in edges}:
            self._seen.setdefault(key, Counter())[number % 2] += 1
        self._frequent = None

    def _keys(self) -> set[str]:
        """The line keys to drop, computed once from every recorded page."""
        if self._frequent is None:
            if self._pages < MIN_PAGES:
                self._frequent = set()
            else:
                sizes = {1: self._odd, 0: self._pages - self._odd}
                self._frequent = {
                    key
                    for key, parity in self._seen.items()
                    if _is_frequent(sum(parity.values()), self._pages)
                    or any(_is_frequent(parity[side], sizes[side]) for side in (0, 1))
                }
        return self._frequent

    def clean(self, number: int, text: str) -> str:
        """One page without its repeated edge lines."""
        frequent = self._keys()
        if not frequent:
            return text
        lines = text.splitlines()
        dropped = {
            index
            for index in self._edges.get(number, [])
            if line_key(lines[index]) in frequent
        }
        for index in sorted(dropped):
            self._removed.setdefault(line_key(lines[index]), lines[index].strip())
        if not dropped:
            return text
        return "\n".join(
            line for index, line in enumerate(lines) if index not in dropped
        )

    def removed(self) -> list[str]:
        """The dropped lines, once each, as first seen in page order."""
        return list(self._removed.values())
