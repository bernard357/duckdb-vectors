"""Scheme-prefixed document locators.

A locator is ``scheme "://" path``: ``file://faq/billing.md`` for a document
backed by a file under the indexed root, ``memory://skills/rotate-keys`` for
content injected by software. The scheme is part of the identity, so a
document's origin is readable from its locator. The path is opaque UTF-8: no
percent-decoding, no backslash conversion, and case-sensitive.
"""

from __future__ import annotations

from typing import NamedTuple

FILE_SCHEME = "file"
MEMORY_SCHEME = "memory"
KNOWN_SCHEMES = frozenset({FILE_SCHEME, MEMORY_SCHEME})

SEPARATOR = "://"


class LocatorError(ValueError):
    """A locator that does not follow the grammar."""


class Locator(NamedTuple):
    """A parsed locator: its scheme and its opaque path."""

    scheme: str
    path: str

    def __str__(self) -> str:
        return f"{self.scheme}{SEPARATOR}{self.path}"


def canonicalize(value: str) -> str:
    """Return the canonical spelling of a locator.

    Surrounding whitespace is dropped, and a doubled colon before the
    separator collapses to one: ``file:://a/b.md`` becomes ``file://a/b.md``.
    The scheme and the path are otherwise kept as written; the path is
    opaque.
    """
    text = value.strip()
    scheme, separator, path = text.partition(SEPARATOR)
    if not separator:
        return text
    return f"{scheme.rstrip(':')}{SEPARATOR}{path}"


def parse(value: str) -> Locator:
    """Split a locator into its scheme and path, or raise ``LocatorError``.

    Raises:
        LocatorError: the value is not ``scheme://path``, the scheme is
            unknown, or the path is empty, absolute, or has an empty, ``.``
            or ``..`` segment.
    """
    text = canonicalize(value)
    scheme, separator, path = text.partition(SEPARATOR)
    if not separator:
        raise LocatorError(f"{value!r} is not a locator; expected scheme://path")
    if scheme not in KNOWN_SCHEMES:
        known = ", ".join(sorted(KNOWN_SCHEMES))
        raise LocatorError(
            f"unknown locator scheme {scheme!r} in {value!r}; expected one of {known}"
        )
    _check_path(path, value)
    return Locator(scheme, path)


def validate(value: str) -> str:
    """Return the canonical locator, or raise ``LocatorError``."""
    return str(parse(value))


def scheme_of(value: str) -> str:
    """Return the scheme of a locator."""
    return parse(value).scheme


def path_of(value: str) -> str:
    """Return the opaque path of a locator."""
    return parse(value).path


def _check_path(path: str, value: str) -> None:
    if not path:
        raise LocatorError(f"{value!r} has an empty path")
    if path.startswith("/"):
        raise LocatorError(
            f"{value!r} has an absolute path; a locator path is relative to the root"
        )
    segments = path.split("/")
    if any(segment == "" for segment in segments):
        raise LocatorError(
            f"{value!r} has an empty path segment; drop the trailing or doubled slash"
        )
    if any(segment in (".", "..") for segment in segments):
        raise LocatorError(f"{value!r} has a '.' or '..' path segment")
