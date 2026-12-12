"""Render search results as a numbered context block with citation markers.

The block is prompt-ready: each hit carries a stable id, its source file and
title, and its text, and the optional objective tells the model how to cite a
passage back to the chunk it came from. The citation target is the chunk id,
which survives re-indexing, rather than the display sequence number.
"""

from duckdb_vectors.models import SearchResult


def _inline(value: str) -> str:
    """Collapse whitespace so a label stays on one line."""
    return " ".join(value.split())


def _label(value: str) -> str:
    """One-line label for the header line, with the field separator escaped."""
    return _inline(value).replace("|", "\\|")


def _citation_source(value: str) -> str:
    """The source as a single-quoted Markdown link title."""
    return _inline(value).replace("\\", "\\\\").replace("'", "\\'")


def _instruction(results: list[SearchResult]) -> str:
    """Explain the citation marker, with one concrete example from the hits."""
    chunk = results[0].chunk
    example = f"[(1)](citation#{chunk.chunk_id} '{_citation_source(chunk.source)}')"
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
        lines.append(
            f"{number}. id: {_label(chunk.chunk_id)} | "
            f"file: {_label(chunk.source)} | title: {_label(chunk.title)}"
        )
        lines.append(chunk.text)
        lines.append("")
    if instruction:
        lines.extend(["# Objective", _instruction(results)])
    return "\n".join(lines).rstrip()
