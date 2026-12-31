"""Short excerpts around the matches of a filter on the text of the chunks.

To list the uses of a name, an agent needs the words around each one, not the
whole chunks. DuckDB finds the matches, so that an excerpt shows what the filter
selected: the expressions of Python follow other rules.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

import duckdb

from duckdb_vectors.filters import FilterError

MAX_EXCERPTS = 5
_AROUND = 80
_MATCH_CHARACTERS = 400
# Two characters that Unicode keeps out of every text.
_OPEN, _CLOSE = "\ufdd0", "\ufdd1"
_MARKED = re.compile(f"{_OPEN}(.*?){_CLOSE}", re.DOTALL)


def _sought(con: duckdb.DuckDBPyConnection, filters: Any) -> tuple[str, str]:
    """The expression that finds what ``filters`` look for in ``text``, and its
    options."""
    filters = getattr(filters, "root", filters) or {}
    asked = filters.get("text")
    asked = getattr(asked, "root", asked)
    found = []
    if isinstance(asked, Mapping):
        if "matches" in asked:
            found.append(f"(?:{asked['matches']})")
        for operator, start in (("contains", ""), ("prefix", r"\A")):
            if asked.get(operator):
                row = con.execute("SELECT regexp_escape(?)", [asked[operator]])
                found.append(start + (row.fetchone() or ("",))[0])
    if not found:
        raise FilterError(
            "'excerpts' shows the matches of a condition on the text: add one to "
            "'filters', such as {'text': {'contains': 'compile_filters'}}"
        )
    return "|".join(found), "gi" if asked.get("caseInsensitive") else "g"


def _cut(marked: str) -> dict[str, Any]:
    """The excerpts of a text whose matches are between two marks."""
    text = marked.replace(_OPEN, "").replace(_CLOSE, "")
    windows: list[list[int]] = []
    for number, match in enumerate(_MARKED.finditer(marked)):
        if not match[1]:
            continue  # An expression such as ``x*`` matches between two letters.
        start = match.start() - 2 * number
        end = start + min(len(match[1]), _MATCH_CHARACTERS) + _AROUND
        start = max(0, start - _AROUND)
        if windows and start <= windows[-1][1]:
            windows[-1][1] = max(windows[-1][1], end)
        else:
            windows.append([start, end])
    excerpts = [
        ("…" if start > 0 else "")
        + text[start:end].strip()
        + ("…" if end < len(text) else "")
        for start, end in windows[:MAX_EXCERPTS]
    ]
    answer: dict[str, Any] = {"excerpts": excerpts}
    if len(windows) > MAX_EXCERPTS:
        answer["excerpts_truncated"] = True
    return answer


def excerpts_of_chunks(
    con: duckdb.DuckDBPyConnection, filters: Any, chunk_ids: Iterable[str]
) -> dict[str, dict[str, Any]]:
    """For each chunk, its ``excerpts``, and ``excerpts_truncated`` when some are
    left out.

    Raises:
        FilterError: no condition of ``filters`` looks for something in ``text``.
    """
    expression, options = _sought(con, filters)
    rows = con.execute(
        # ``\\0`` is the whole match.
        f"SELECT chunk_id, regexp_replace(text, ?, '{_OPEN}\\0{_CLOSE}', '{options}') "
        "FROM chunks WHERE chunk_id IN (SELECT unnest(?))",
        [expression, list(chunk_ids)],
    )
    return {chunk_id: _cut(marked) for chunk_id, marked in rows.fetchall()}
