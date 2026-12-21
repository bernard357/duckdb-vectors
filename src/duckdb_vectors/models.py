"""Core data models for duckdb-vectors."""

import datetime
import json
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from duckdb_vectors import locator as locators


def _as_locator(value: str) -> str:
    """A legacy source as a locator: a bare path becomes ``file://``."""
    return locators.as_locator(value)


def _path_of(value: str) -> str:
    """The path of a locator, or the value itself when it is a legacy path."""
    try:
        return locators.parse(value).path
    except locators.LocatorError:
        return value


def _jsonable(value: Any) -> Any:
    """``json.dumps`` default: ISO 8601 text for dates, ``str()`` otherwise."""
    if isinstance(value, datetime.date):  # datetime is a subclass of date
        return value.isoformat()
    return str(value)


def _string_keys(value: Any) -> Any:
    """Recursively turn mapping keys into strings, as JSON would store them."""
    if isinstance(value, dict):
        return {str(key): _string_keys(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_string_keys(item) for item in value]
    return value


class Chunk(BaseModel):
    """A unit of text with metadata, stored and retrieved as one row.

    The ``chunk_id`` is the stable key: re-indexing the same locator position
    upserts the same id. ``etag`` fingerprints the embedded text so unchanged
    chunks skip re-embedding.
    """

    chunk_id: str
    text: str
    locator: str = ""
    position: int = 0
    title: str = ""
    metadata: dict = Field(default_factory=dict)
    etag: str = ""

    @model_validator(mode="before")
    @classmethod
    def _accept_source(cls, data: Any) -> Any:
        """Accept the old ``source`` keyword during the rename (transitional)."""
        if isinstance(data, dict) and "source" in data:
            data = {**data}
            value = data.pop("source")
            data.setdefault("locator", _as_locator(value))
        return data

    @property
    def source(self) -> str:
        """Deprecated: the path of the locator, as the old field returned it."""
        return _path_of(self.locator)

    @field_validator("metadata", mode="after")
    @classmethod
    def _json_native_metadata(cls, value: dict) -> dict:
        """Normalize metadata to its JSON round-trip form.

        The indexer compares the live metadata with ``json.loads`` of the
        stored row, so the two must be equal. Dates and datetimes become ISO
        8601 text, any other non-JSON value becomes its ``str()``, and keys
        become strings.
        """
        return json.loads(json.dumps(_string_keys(value), default=_jsonable))


class DocumentText(BaseModel):
    """A document's text, resolved from a reference and possibly truncated.

    ``text`` is already formatted for the caller: with a line-number prefix
    per line unless ``line_numbers`` was off. ``fragment`` is the fragment of
    the first chunk at or before the start, so a caller can page on from it.
    ``total_lines`` counts the whole document, ``next_from_line`` is the
    ``from_line`` that continues after a truncation, and ``reassembled`` is
    true when the text was rebuilt from stored chunks because the file behind
    the locator is gone. ``stale`` is true when that file is newer than the
    index, and ``None`` when that cannot be decided.
    """

    locator: str
    slug: str
    fragment: str
    text: str
    total_lines: int
    lines_returned: int
    next_from_line: int
    truncated: bool = False
    truncation_reason: str = ""
    reassembled: bool = False
    stale: bool | None = None

    @property
    def source(self) -> str:
        """Deprecated: the path of the locator, as the old field returned it."""
        return _path_of(self.locator)


class SearchResult(BaseModel):
    """A ranked search hit.

    ``score`` is the fused rank score (higher is better). ``vector_rank`` and
    ``text_rank`` expose the component ranks (1-based) each signal assigned, or
    ``None`` when a signal did not surface the chunk. ``fragment`` is the
    readable ``document-slug#N`` alias of the chunk, filled by the store; it is
    empty when a result is built by hand.
    """

    chunk: Chunk
    score: float
    vector_rank: int | None = None
    text_rank: int | None = None
    fragment: str = ""
