"""Render search results for people and prompts: snippets, blocks, context.

The CLI prints a snippet block on a terminal, and the MCP ``context`` format
renders its numbered block here too, so the two surfaces agree. The context
block is prompt-ready: each hit carries a stable id, its source file and title,
and its text, and the optional objective tells the model how to cite a passage
back to the chunk it came from. The citation target is the chunk id, which
survives re-indexing, rather than the display sequence number.
"""

import os
import re

import typer

from duckdb_vectors.models import SearchResult

#: Words kept around a match by default; wide enough to read, short enough
#: to keep one hit on a couple of lines.
SNIPPET_WORDS = 30

_WORD = re.compile(r"\S+")
_TERM = re.compile(r"\w+")


def _inline(value: str) -> str:
    """Collapse whitespace so a label stays on one line."""
    return " ".join(value.split())


def _label(value: str) -> str:
    """One-line label for the header line, with the field separator escaped."""
    return _inline(value).replace("|", "\\|")


def _citation_locator(value: str) -> str:
    """The source as a single-quoted Markdown link title."""
    return _inline(value).replace("\\", "\\\\").replace("'", "\\'")


def _instruction(results: list[SearchResult]) -> str:
    """Explain the citation marker, with one concrete example from the hits."""
    chunk = results[0].chunk
    example = f"[(1)](citation#{chunk.chunk_id} '{_citation_locator(chunk.locator)}')"
    return (
        "When you use a passage, cite it as "
        f"[(<seqNo>)](citation#<chunk_id> '<source>'), for example {example}."
    )


def format_context(results: list[SearchResult], *, instruction: bool = True) -> str:
    """Format ``results`` as a numbered context block, best first.

    Returns an empty string for no results. With ``instruction``, appends the
    objective that explains the ``[(<seqNo>)](citation#<chunk_id> '<source>')``
    marker. Labels are kept on one line and escaped so the block stays
    parseable whatever the source or title contains.
    """
    if not results:
        return ""
    lines = ["# Context"]
    for number, result in enumerate(results, start=1):
        chunk = result.chunk
        fragment = f" | fragment: {_label(result.fragment)}" if result.fragment else ""
        lines.append(
            f"{number}. id: {_label(chunk.chunk_id)}{fragment} | "
            f"locator: {_label(chunk.locator)} | title: {_label(chunk.title)}"
        )
        lines.append(chunk.text)
        lines.append("")
    if instruction:
        lines.extend(["# Objective", _instruction(results)])
    return "\n".join(lines).rstrip()


def color_enabled(is_tty: bool) -> bool:
    """Whether to color output: on a terminal, unless ``NO_COLOR`` is set."""
    return is_tty and not os.environ.get("NO_COLOR")


def snippet(text: str, query: str, width: int = SNIPPET_WORDS) -> str:
    """A window of ``width`` words around the first query term in ``text``.

    Falls back to the first words when no term matches. The window is cut on
    word boundaries of the original text, so punctuation and wide characters
    stay whole, and an ellipsis marks each side that was cut.
    """
    words = list(_WORD.finditer(text))
    if not words or width <= 0:
        return text
    terms = [term for term in _TERM.findall(query.lower()) if term]
    match = next(
        (
            index
            for index, word in enumerate(words)
            if any(term in word.group().lower() for term in terms)
        ),
        None,
    )
    if match is None:
        start, end = 0, min(len(words), width)
    else:
        start = max(0, match - width // 2)
        end = min(len(words), start + width)
        start = max(0, end - width)
    body = text[words[start].start() : words[end - 1].end()]
    prefix = "… " if start > 0 else ""
    suffix = " …" if end < len(words) else ""
    return f"{prefix}{body}{suffix}"


def _header(result: SearchResult, color: bool) -> str:
    """One line naming a hit: fragment or chunk id, title, source and score."""
    chunk = result.chunk
    name = result.fragment or chunk.chunk_id
    score = f"score {result.score:.3f}"
    if color:
        name = typer.style(name, fg=typer.colors.CYAN, bold=True)
        score = typer.style(score, dim=True)
    parts = [name]
    if chunk.title:
        parts.append(_inline(chunk.title))
    if chunk.locator:
        parts.append(_inline(chunk.locator))
    parts.append(score)
    return "  ".join(parts)


def render_results(
    results: list[SearchResult],
    query: str,
    *,
    full: bool = False,
    color: bool = False,
    width: int = SNIPPET_WORDS,
) -> str:
    """One block per hit, best first: a header line, then its text.

    ``full`` prints the whole chunk text, otherwise a :func:`snippet` around
    the query. ``color`` styles the header only; the text stays plain.
    """
    blocks = []
    for result in results:
        text = result.chunk.text if full else snippet(result.chunk.text, query, width)
        blocks.append(f"{_header(result, color)}\n{text}".rstrip())
    return "\n\n".join(blocks)
