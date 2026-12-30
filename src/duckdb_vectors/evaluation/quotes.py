"""Quoted evidence: which chunks hold a quote, and which questions can be scored.

A question file, ``.questions-and-answers.yaml`` at the root of the pages,
names each relevant passage by a quote of its text, and optionally by its page,
so the same questions score any chunking of the pages.

Before scoring, :func:`resolve` turns every golden quote into the group of the
chunks that match it, and the metrics score those groups as they score
``alternatives``: a passage is found when any chunk of its group is retrieved.
A chunk matches a quote when, after case folding and whitespace collapsing, it
contains the whole quote, or it is shorter than the quote and lies wholly
inside it. Matching reads ``Chunk.text``, the text cut from the page, never the
tags or context that a projection adds at indexing time.

A question is *stale* when a golden quote is no longer in the body of its page,
or anywhere in the knowledge base when the page is not given; it is
*unreachable* under a chunking when a golden quote matches no chunk. Both are
left out of the score and reported.
"""

import re
from pathlib import Path
from typing import TYPE_CHECKING

from duckdb_vectors import locator as locators
from duckdb_vectors.evaluation.validation import Item
from duckdb_vectors.indexing import WalkRules, walk_files
from duckdb_vectors.models import Chunk

if TYPE_CHECKING:
    from duckdb_vectors.evaluation.reference import ReferenceSet

FILE_NAME = ".questions-and-answers.yaml"
EFFECTIVE = "effective"
_END = re.compile(r"(?<=[.!?…])[ \t]+|\n+")
_WORD = re.compile(r"\w{3,}", re.UNICODE)


def normalize(text: str) -> str:
    """Case-folded text with every run of whitespace made one space."""
    return " ".join(text.casefold().split())


def matches(chunk_text: str, quote: str) -> bool:
    """Whether a chunk holds the whole quote, or lies wholly inside it."""
    chunk, wanted = normalize(chunk_text), normalize(quote)
    if not chunk or not wanted:
        return False
    return wanted in chunk or (len(chunk) < len(wanted) and chunk in wanted)


def page_body(path: Path) -> str:
    """The text of a page without its front matter."""
    from duckdb_vectors.annotation.documents import split_front_matter

    _, body = split_front_matter(path.read_text(encoding="utf-8"))
    return body


class Pages:
    """The page bodies of a knowledge base, normalized and cached.

    A quote with no page is searched in the Markdown pages that ``index`` keeps
    under ``rules``, the shipped ones by default.
    """

    def __init__(
        self, folder: Path, rules: WalkRules | None = None, recursive: bool = True
    ) -> None:
        self.folder = Path(folder)
        self._rules = rules
        self._recursive = recursive
        self._bodies: dict[str, str | None] = {}
        self._everywhere: list[str] | None = None

    def body(self, page: str) -> str | None:
        if page not in self._bodies:
            path = self.folder / locators.local_path(page)
            self._bodies[page] = normalize(page_body(path)) if path.is_file() else None
        return self._bodies[page]

    def anywhere(self, quote: str) -> bool:
        if self._everywhere is None:
            found = walk_files(
                self.folder,
                lambda path: path.suffix == ".md",
                self._rules,
                self._recursive,
            )
            self._everywhere = [normalize(page_body(path)) for path in found]
        return any(quote in text for text in self._everywhere)

    def has(self, evidence) -> bool:
        """Whether the quote of ``evidence`` is still in the pages."""
        wanted = normalize(evidence.quote)
        if evidence.page:
            text = self.body(evidence.page)
            return text is not None and wanted in text
        return self.anywhere(wanted)


def stale_questions(
    reference: "ReferenceSet",
    folder: Path,
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict[str, list[str]]:
    """The questions with a golden quote missing from the pages under
    ``folder``, each with its missing ``page: quote`` lines."""
    pages = Pages(folder, rules, recursive)
    stale: dict[str, list[str]] = {}
    for question in reference.questions:
        missing = [
            f"{evidence.page}: {evidence.quote}" if evidence.page else evidence.quote
            for evidence in question.golden_quotes()
            if not pages.has(evidence)
        ]
        if missing:
            stale[question.id or question.question] = missing
    return stale


def resolve(
    reference: "ReferenceSet", chunks: list[Chunk], channel: str = EFFECTIVE
) -> tuple[list[Item], list[str]]:
    """The scoreable items of the set under ``chunks``, and the ids of the
    valid questions that are unreachable."""
    by_page: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_page.setdefault(locators.local_path(chunk.locator), []).append(chunk)
    every = [chunk for group in by_page.values() for chunk in group]
    items: list[Item] = []
    unreachable: list[str] = []
    for question in reference.questions:
        groups: list[list[str]] = []
        grades: dict[str, int] = {}
        for evidence in question.golden_quotes(channel):
            holders = by_page.get(evidence.page, []) if evidence.page else every
            group = [
                chunk.chunk_id
                for chunk in holders
                if matches(chunk.text, evidence.quote)
            ]
            groups.append(group)
            for chunk_id in group:
                grades[chunk_id] = max(grades.get(chunk_id, 0), evidence.grade(channel))
        if not groups or not all(groups):
            unreachable.append(question.id or question.question)
            continue
        items.append(
            Item(
                id=question.id,
                text=question.question,
                stratum="skos",
                answer=question.answer,
                source=question.evidence[0].page if question.evidence else "",
                alternatives=groups,
                grades=grades,
                pooled=sorted(grades),
                split=question.split,
                valid=True,
            )
        )
    return items, unreachable


def sentences(text: str) -> list[tuple[int, int]]:
    """Spans of the sentences of ``text``: cut after ``.``, ``!``, ``?`` or ``…``
    followed by a space, and at every line break."""
    spans = []
    start = 0
    for match in _END.finditer(text):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    trimmed = []
    for a, b in spans:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            trimmed.append((a, b))
    return trimmed


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def best_quote(text: str, answer: str, page: str) -> tuple[str, bool]:
    """The quote of a passage, and whether it is a fallback to review.

    Runs of one or two consecutive sentences are ranked by the number of words
    of three letters or more they share with ``answer``; on a tie one sentence
    wins over two, then the earliest. A run that is not in ``page`` is skipped.
    With no shared word, the first two sentences are kept.
    """
    spans = sentences(text)
    body = normalize(page)
    wanted = _words(answer)
    runs = []
    for index, (start, end) in enumerate(spans):
        runs.append((start, end, 1, index))
        if index + 1 < len(spans):
            runs.append((start, spans[index + 1][1], 2, index))
    ranked = sorted(
        runs,
        key=lambda run: (-len(_words(text[run[0] : run[1]]) & wanted), run[2], run[3]),
    )
    present = [run for run in ranked if normalize(text[run[0] : run[1]]) in body]
    if present and _words(text[present[0][0] : present[0][1]]) & wanted:
        start, end, _, _ = present[0]
        return text[start:end], False
    in_order = sorted(present, key=lambda run: (run[3], -run[2]))
    if in_order:
        start, end, _, _ = in_order[0]
        return text[start:end], True
    return text.strip(), True
