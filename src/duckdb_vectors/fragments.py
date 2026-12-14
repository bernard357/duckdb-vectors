"""Human-readable fragment references to chunks.

A fragment is ``document-slug#N``: the slug identifies a document, derived
from its source path, and N is the 1-based rank of the chunk within that
document, in position order. The fragment is a display and lookup alias:
``chunk_id`` stays the durable storage key, and a re-chunked document or a
renamed source can change a fragment.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    import duckdb

_SLUG_SEPARATORS = re.compile(r"[^a-z0-9]+")
_HASH_LENGTHS = (4, 6, 8, 12, 16, 32, 64)
FALLBACK_SLUG = "chunk"
# The tail of a chunk id after its source: ":position", or "#p<page>:<pos>".
_CHUNK_SUFFIX = re.compile(r"^(?::\d+|#p\d+:\d+)$")
_FRAGMENT = re.compile(r"^(?P<slug>.+)#(?P<number>\d+)$")


class Reference(NamedTuple):
    """What a reference resolved to: a source, and an optional start chunk.

    ``chunk_id`` is the exact storage key when the reference was a chunk id,
    and ``number`` is the 1-based fragment number when it was a fragment.
    Both are ``None`` for a whole-document reference.
    """

    source: str
    chunk_id: str | None = None
    number: int | None = None


class ReferenceError(ValueError):
    """A reference that does not resolve to exactly one document.

    ``candidates`` holds the sources that matched when the reference was
    ambiguous, so a caller can list them.
    """

    def __init__(self, message: str, candidates: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.candidates = sorted(candidates)


def resolve_reference(
    reference: str, sources: Iterable[str], slugs: dict[str, str]
) -> Reference:
    """Resolve a reference to one document and an optional start chunk.

    The forms, in precedence order: an exact chunk id (``path:position`` or
    the PDF ``path#pN:M``), a fragment (``slug#N``), an exact source path, and
    a slug. A reference that names two different documents through different
    forms is ambiguous and raises instead of silently picking one.

    Raises:
        ReferenceError: the reference is empty, unknown or ambiguous.
    """
    value = reference.strip()
    if not value:
        raise ReferenceError("empty reference")
    known = sorted(set(sources))
    by_slug = {slug: source for source, slug in slugs.items()}

    # An exact chunk id: the longest source that prefixes it, plus its suffix.
    # Longest first, so a source that is a prefix of another one still wins.
    for source in sorted(known, key=len, reverse=True):
        if value.startswith(source) and _CHUNK_SUFFIX.fullmatch(value[len(source) :]):
            return Reference(source, chunk_id=value)

    matched: dict[str, str] = {}
    fragment = _FRAGMENT.fullmatch(value)
    if fragment and fragment.group("slug") in by_slug:
        matched["fragment"] = by_slug[fragment.group("slug")]
    if value in known:
        matched["source"] = value
    if value in by_slug:
        matched["slug"] = by_slug[value]
    distinct = set(matched.values())
    if len(distinct) > 1:
        raise ReferenceError(
            f"ambiguous reference {value!r}: it names several documents: "
            f"{', '.join(sorted(distinct))} "
            f"(matched as {', '.join(sorted(matched))})",
            distinct,
        )
    if "fragment" in matched:
        assert fragment is not None
        return Reference(matched["fragment"], number=int(fragment.group("number")))
    if distinct:
        return Reference(distinct.pop())

    close = nearest_slugs(value, by_slug, limit=5)
    if close:
        hint = f"; nearest slugs: {', '.join(close)}"
    else:
        close_sources = difflib.get_close_matches(value, known, n=5, cutoff=0.5)
        hint = f"; nearest sources: {', '.join(close_sources)}" if close_sources else ""
    raise ReferenceError(f"no document or chunk {value!r}{hint}")


def slugify(source: str) -> str:
    """The base slug of ``source``: lowercase, suffix dropped, ``-``-joined.

    Every run of characters outside ``[a-z0-9]`` becomes one ``-``, so the
    separator of a fragment (``#``) never appears in a slug, and path
    separators, spaces and dots fold together. An empty result falls back to
    ``chunk``.
    """
    stem = PurePosixPath(source).with_suffix("").as_posix() if source else ""
    return _SLUG_SEPARATORS.sub("-", stem.lower()).strip("-") or FALLBACK_SLUG


def _digest(source: str, length: int) -> str:
    """The first ``length`` hex digits of the SHA-256 of ``source``."""
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:length]


def slug_registry(sources: Iterable[str]) -> dict[str, str]:
    """Map every source to a unique, readable slug.

    A source whose base slug is unique keeps it. Sources that normalize to
    the same slug get a short hash of the source appended
    (``faq-billing-3f9a``), which stays stable when an unrelated document
    joins the index, unlike an ordinal. The hash grows if a shortened one
    ever collides.
    """
    unique = sorted(set(sources))
    base = {source: slugify(source) for source in unique}
    counts = Counter(base.values())
    for length in _HASH_LENGTHS:
        registry = {
            source: (
                base[source]
                if counts[base[source]] == 1
                else f"{base[source]}-{_digest(source, length)}"
            )
            for source in unique
        }
        if len(set(registry.values())) == len(registry):
            return registry
    # Unreachable with SHA-256; keeps the function total.
    return {source: f"{base[source]}-{index}" for index, source in enumerate(unique)}


def fragment_of(slug: str, number: int) -> str:
    """The fragment reference of the ``number``-th chunk of a document."""
    return f"{slug}#{number}"


def parse_fragment(value: str) -> tuple[str, int]:
    """Split ``document-slug#N`` into the slug and the 1-based number.

    Raises:
        ValueError: the value has no ``#``, an empty slug, or a number that
            is not a positive integer.
    """
    slug, separator, number = value.rpartition("#")
    if not separator or not slug:
        raise ValueError(f"invalid fragment {value!r}: expected document-slug#N")
    try:
        rank = int(number)
    except ValueError:
        raise ValueError(
            f"invalid fragment {value!r}: {number!r} is not a number"
        ) from None
    if rank < 1:
        raise ValueError(f"invalid fragment {value!r}: N starts at 1")
    return slug, rank


def nearest_slugs(slug: str, slugs: Iterable[str], limit: int = 3) -> list[str]:
    """The slugs closest to ``slug``, best first, for an error message."""
    return difflib.get_close_matches(slug, sorted(set(slugs)), n=limit, cutoff=0.5)


def ordinals(rows: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Map each chunk id to its 1-based rank within its document.

    ``rows`` are ``(source, chunk_id)`` pairs grouped by source and ordered
    by position, as a document's chunks are read.
    """
    numbers: dict[str, int] = {}
    current: str | None = None
    count = 0
    for source, chunk_id in rows:
        if source != current:
            current, count = source, 0
        count += 1
        numbers[chunk_id] = count
    return numbers


def source_slugs(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """The fragment slug of every source stored in the ``chunks`` table."""
    rows = con.execute("SELECT DISTINCT source FROM chunks").fetchall()
    return slug_registry(row[0] for row in rows)


def chunk_ordinals(
    con: duckdb.DuckDBPyConnection, sources: Iterable[str]
) -> dict[str, int]:
    """The 1-based fragment number of every chunk of ``sources``."""
    wanted = sorted(set(sources))
    if not wanted:
        return {}
    placeholders = ", ".join(["?"] * len(wanted))
    rows = con.execute(
        f"SELECT source, chunk_id FROM chunks WHERE source IN ({placeholders}) "
        "ORDER BY source, position, chunk_id",
        wanted,
    ).fetchall()
    return ordinals(rows)
