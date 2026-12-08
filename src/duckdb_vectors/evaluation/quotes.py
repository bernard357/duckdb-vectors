"""Quoted evidence: which chunks hold a quote, and which questions can be scored.

A version 2 reference set, ``.questions-and-answers.yaml`` at the root of the
pages, names each relevant passage by its page and a quote of its text rather
than by a chunk id, so the same questions score any chunking of the pages.

Before scoring, :func:`resolve` turns every golden quote into the group of the
chunks of its page that match it, and the metrics score those groups as they
score ``alternatives``: a passage is found when any chunk of its group is
retrieved. A chunk matches a quote when, after case folding and whitespace
collapsing, it contains the whole quote, or it is shorter than the quote and
lies wholly inside it. Matching reads ``Chunk.text``, the text cut from the
page, never the tags or context that a projection adds at indexing time.

A question is *stale* when a golden quote is no longer in the body of its page,
or the page is gone; it is *unreachable* under a chunking when a golden quote
matches no chunk. Both are left out of the score and reported.
"""

from pathlib import Path
from typing import TYPE_CHECKING

from duckdb_vectors.evaluation.validation import Item
from duckdb_vectors.models import Chunk

if TYPE_CHECKING:
    from duckdb_vectors.evaluation.reference import ReferenceSet

FILE_NAME = ".questions-and-answers.yaml"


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


def stale_questions(reference: "ReferenceSet", folder: Path) -> dict[str, list[str]]:
    """The valid questions with a golden quote missing from its page under
    ``folder``, each with its missing ``page: quote`` lines."""
    bodies: dict[str, str | None] = {}

    def body(page: str) -> str | None:
        if page not in bodies:
            path = Path(folder) / page
            bodies[page] = normalize(page_body(path)) if path.is_file() else None
        return bodies[page]

    stale: dict[str, list[str]] = {}
    for question in reference.questions:
        if not question.valid:
            continue
        missing = [
            f"{e.page}: {e.quote}"
            for e in question.golden_quotes
            if (text := body(e.page)) is None or normalize(e.quote) not in text
        ]
        if missing:
            stale[question.id] = missing
    return stale


def resolve(
    reference: "ReferenceSet", chunks: list[Chunk]
) -> tuple[list[Item], list[str]]:
    """The scoreable items of a version 2 set under ``chunks``, and the ids of
    the valid questions that are unreachable."""
    by_page: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_page.setdefault(chunk.source, []).append(chunk)
    items: list[Item] = []
    unreachable: list[str] = []
    for question in reference.questions:
        if not question.valid:
            continue
        groups: list[list[str]] = []
        grades: dict[str, int] = {}
        for evidence in question.golden_quotes:
            group = [
                chunk.chunk_id
                for chunk in by_page.get(evidence.page, [])
                if matches(chunk.text, evidence.quote)
            ]
            groups.append(group)
            for chunk_id in group:
                grades[chunk_id] = max(grades.get(chunk_id, 0), evidence.grade)
        if not groups or not all(groups):
            unreachable.append(question.id)
            continue
        items.append(
            Item(
                id=question.id,
                text=question.question,
                stratum=question.stratum,
                answer=question.answer,
                source=question.source,
                alternatives=groups,
                grades=grades,
                pooled=sorted(grades),
                split=question.split,
                valid=True,
            )
        )
    return items, unreachable
