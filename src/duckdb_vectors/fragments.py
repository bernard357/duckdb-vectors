"""Human-readable fragment references to chunks.

A fragment is ``document-slug#N``: the slug identifies a document, derived
from its locator path, and N is the 1-based rank of the chunk within that
document, in position order. The fragment is a display and lookup alias:
``chunk_id`` stays the durable storage key, and a re-chunked document or a
renamed locator can change a fragment.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

from duckdb_vectors.locator import local_path

if TYPE_CHECKING:
    import duckdb

_SLUG_SEPARATORS = re.compile(r"[^a-z0-9]+")
_HASH_LENGTHS = (4, 6, 8, 12, 16, 32, 64)
FALLBACK_SLUG = "chunk"
# The tail of a chunk id after its locator: ":position", or "#p<page>:<pos>".
# The position is below 0 for the text before the first heading of a page.
_CHUNK_SUFFIX = re.compile(r"^(?::-?\d+|#p\d+:\d+)$")
_FRAGMENT = re.compile(r"^(?P<slug>.+)#(?P<number>\d+)$")
_WORD = re.compile(r"[^\W_]+")
_LINK_TARGET = re.compile(r"\]\([^()\s]*\)")
# To locate a passage: how many of its first words are compared, how many of them
# can start the search, and how many words of markup may stand between two.
_COMPARED = 40
_ANCHORS = 12
_GAP = 12


class Reference(NamedTuple):
    """What a reference resolved to: a locator, and an optional start chunk.

    ``chunk_id`` is the exact storage key when the reference was a chunk id,
    and ``number`` is the 1-based fragment number when it was a fragment.
    Both are ``None`` for a whole-document reference.
    """

    locator: str
    chunk_id: str | None = None
    number: int | None = None


class ReferenceError(ValueError):
    """A reference that does not resolve to exactly one document.

    ``candidates`` holds the locators that matched when the reference was
    ambiguous, so a caller can list them.
    """

    def __init__(self, message: str, candidates: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.candidates = sorted(candidates)


def resolve_reference(
    reference: str, locators: Iterable[str], slugs: dict[str, str]
) -> Reference:
    """Resolve a reference to one document and an optional start chunk.

    The forms, in precedence order: an exact chunk id (``path:position`` or
    the PDF ``path#pN:M``), a fragment (``slug#N``), an exact locator path, and
    a slug. A reference that names two different documents through different
    forms is ambiguous and raises instead of silently picking one.

    Raises:
        ReferenceError: the reference is empty, unknown or ambiguous.
    """
    value = reference.strip()
    if not value:
        raise ReferenceError("empty reference")
    known = sorted(set(locators))
    by_slug = {slug: locator for locator, slug in slugs.items()}
    by_path: dict[str, set[str]] = {}
    for locator in known:
        by_path.setdefault(local_path(locator), set()).add(locator)

    # An exact chunk id: the longest prefix that matches, plus its suffix.
    # Longest first, so a prefix of another one still wins. The prefix is the
    # locator or its path, because chunk ids keep the legacy source string.
    for locator in sorted(known, key=len, reverse=True):
        for prefix in {locator, local_path(locator)}:
            if value.startswith(prefix) and _CHUNK_SUFFIX.fullmatch(
                value[len(prefix) :]
            ):
                return Reference(locator, chunk_id=value)

    matched: dict[str, str] = {}
    fragment = _FRAGMENT.fullmatch(value)
    if fragment and fragment.group("slug") in by_slug:
        matched["fragment"] = by_slug[fragment.group("slug")]
    if value in known:
        matched["locator"] = value
    else:
        same_path = by_path.get(value, set())
        if len(same_path) == 1:
            matched["path"] = next(iter(same_path))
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
        close_locators = difflib.get_close_matches(value, known, n=5, cutoff=0.5)
        hint = (
            f"; nearest locators: {', '.join(close_locators)}" if close_locators else ""
        )
    raise ReferenceError(f"no document or chunk {value!r}{hint}")


def slugify(locator: str) -> str:
    """The base slug of ``locator``: lowercase, suffix dropped, ``-``-joined.

    Every run of characters outside ``[a-z0-9]`` becomes one ``-``, so the
    separator of a fragment (``#``) never appears in a slug, and path
    separators, spaces and dots fold together. The scheme is dropped, so a
    ``file://`` document keeps the slug of its path. An empty result falls
    back to ``chunk``.
    """
    path = local_path(locator)
    stem = PurePosixPath(path).with_suffix("").as_posix() if path else ""
    return _SLUG_SEPARATORS.sub("-", stem.lower()).strip("-") or FALLBACK_SLUG


def _digest(locator: str, length: int) -> str:
    """The first ``length`` hex digits of the SHA-256 of ``locator``."""
    return hashlib.sha256(locator.encode("utf-8")).hexdigest()[:length]


def slug_registry(locators: Iterable[str]) -> dict[str, str]:
    """Map every locator to a unique, readable slug.

    A locator whose base slug is unique keeps it. Sources that normalize to
    the same slug get a short hash of the locator appended
    (``faq-billing-3f9a``), which stays stable when an unrelated document
    joins the index, unlike an ordinal. The hash grows if a shortened one
    ever collides.
    """
    unique = sorted(set(locators))
    base = {locator: slugify(locator) for locator in unique}
    counts = Counter(base.values())
    for length in _HASH_LENGTHS:
        registry = {
            locator: (
                base[locator]
                if counts[base[locator]] == 1
                else f"{base[locator]}-{_digest(locator, length)}"
            )
            for locator in unique
        }
        if len(set(registry.values())) == len(registry):
            return registry
    # Unreachable with SHA-256; keeps the function total.
    return {locator: f"{base[locator]}-{index}" for index, locator in enumerate(unique)}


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

    ``rows`` are ``(locator, chunk_id)`` pairs grouped by locator and ordered
    by position, as a document's chunks are read.
    """
    numbers: dict[str, int] = {}
    current: str | None = None
    count = 0
    for locator, chunk_id in rows:
        if locator != current:
            current, count = locator, 0
        count += 1
        numbers[chunk_id] = count
    return numbers


def locator_slugs(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """The fragment slug of every locator stored in the ``chunks`` table."""
    rows = con.execute("SELECT DISTINCT locator FROM chunks").fetchall()
    return slug_registry(row[0] for row in rows)


def chunk_ordinals(
    con: duckdb.DuckDBPyConnection, locators: Iterable[str]
) -> dict[str, int]:
    """The 1-based fragment number of every chunk of ``locators``."""
    wanted = sorted(set(locators))
    if not wanted:
        return {}
    placeholders = ", ".join(["?"] * len(wanted))
    rows = con.execute(
        f"SELECT locator, chunk_id FROM chunks WHERE locator IN ({placeholders}) "
        "ORDER BY locator, position, chunk_id",
        wanted,
    ).fetchall()
    return ordinals(rows)


def _words(text: str) -> list[str]:
    """The words of ``text`` in lower case, without the addresses of links."""
    return _WORD.findall(_LINK_TARGET.sub("] ", text).lower())


def start_lines(text: str, passages: Iterable[str]) -> list[int]:
    """The 1-based line of ``text`` where each passage starts, in order.

    A chunker joins lines and drops links, fences and other markup, so the text
    of a passage is seldom found as it is. Its words are, in the same order: the
    place that holds the most of its first words wins. A passage starts after the
    start of the previous one, and may overlap it. A passage that is not found
    takes the line of the previous one, so a reading never starts too late.
    """
    words: list[str] = []
    lines: list[int] = []
    for number, line in enumerate(text.splitlines(), start=1):
        found = _words(line)
        words += found
        lines += [number] * len(found)
    places: dict[tuple[str, ...], list[int]] = {}
    for size in (1, 2, 3):
        for index in range(len(words) - size + 1):
            places.setdefault(tuple(words[index : index + size]), []).append(index)

    starts: list[int] = []
    cursor = end = 0
    current = 1
    for passage in passages:
        everything = _words(passage)
        start = None
        # Shorter runs of words, more frequent, only when the longer ones fail.
        for size in (3, 2, 1):
            if start is None:
                start = _locate(
                    everything[:_COMPARED], size, words, places, cursor, end
                )
        if start is not None:
            current = lines[start]
            cursor, end = start + 1, start + len(everything)
        starts.append(current)
    return starts


def _locate(
    wanted: list[str],
    size: int,
    words: list[str],
    places: dict[tuple[str, ...], list[int]],
    cursor: int,
    end: int,
) -> int | None:
    """The index in ``words`` where ``wanted`` starts, from ``cursor`` on.

    The search starts from the runs of ``size`` words that both have.
    Among equal places, one after ``end``, where the previous passage stops, is
    better, then the most compact, then the first.
    """
    best: tuple[int, bool, int, int] | None = None
    for offset in range(min(_ANCHORS, max(0, len(wanted) - size + 1))):
        positions = places.get(tuple(wanted[offset : offset + size]), [])
        for position in positions[bisect_left(positions, cursor) :]:
            start, before = position, 0
            for word in reversed(wanted[:offset]):
                nearby = words[max(cursor, start - _GAP) : start]
                if word in nearby:
                    start -= nearby[::-1].index(word) + 1
                    before += 1
            last, after = position - 1, 0
            for word in wanted[offset:]:
                nearby = words[last + 1 : last + 1 + _GAP]
                if word in nearby:
                    last += nearby.index(word) + 1
                    after += 1
            place = (before + after, start >= end, start - last, -start)
            best = place if best is None else max(best, place)
            if best[:3] == (len(wanted), True, 1 - len(wanted)):
                return -best[3]
    if best is None or best[0] * 2 < len(wanted):
        return None
    return -best[3]
