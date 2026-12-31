"""The shape of a corpus: formats and sizes, copies, pages with no heading.

:func:`profile_corpus` gives from Python what ``describe_database`` gives in
``profile`` through MCP, and ``explore --profile`` on the command line. It reads
the index only, so it needs neither the folder of the documents nor a model.
"""

from collections.abc import Iterable
from hashlib import sha256
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, ValidationError

from duckdb_vectors.catalog import read_state, require_index
from duckdb_vectors.freshness import RECORD_KEY, Record
from duckdb_vectors.locator import local_path

if TYPE_CHECKING:
    from duckdb_vectors.store import VectorStore

# The most copies and pages that an answer names; the totals count them all.
SHOWN = 20
MARKDOWN = (".md", ".markdown")
# Files that people transcode to Markdown.
ORIGINALS = (
    *(".doc", ".docx", ".odt", ".rtf", ".pdf", ".html", ".htm"),
    *(".ppt", ".pptx", ".odp", ".xls", ".xlsx", ".ods"),
)


class _Answer(BaseModel):
    model_config = ConfigDict(frozen=True)


class FormatProfile(_Answer):
    """The documents of one format. ``bytes`` is the size of the files, or
    ``None`` when the index has no record of them."""

    format: str
    documents: int
    chunks: int
    bytes: int | None = None


class Copies(_Answer):
    """Documents that repeat each other, and how it was seen."""

    documents: list[str]
    reason: Literal["same text", "transcoded page"]


class CorpusProfile(_Answer):
    """The shape of a corpus. The lists hold the first 20; the totals count all."""

    formats: list[FormatProfile]
    copies: list[Copies]
    copies_total: int
    without_heading: list[str]
    without_heading_total: int


def _transcoded(paths: Iterable[str], origins: dict[str, str]) -> list[Copies]:
    """The originals that are indexed beside their Markdown page.

    The page names its original in its front matter, or has the same path with
    another extension, or adds ``.md`` to it.
    """
    known = set(paths)
    found = []
    for page in sorted(known):
        at = PurePosixPath(page)
        if at.suffix.lower() not in MARKDOWN:
            continue
        stem = at.with_suffix("")
        names = {str(stem), *(f"{stem}{suffix}" for suffix in ORIGINALS)}
        # The path of an origin starts anywhere outside of the pages.
        source = origins.get(page)
        for path in sorted(known - {page}):
            if PurePosixPath(path).suffix.lower() not in ORIGINALS:
                continue
            if path in names or (source and f"/{source}".endswith(f"/{path}")):
                found.append(Copies(documents=[path, page], reason="transcoded page"))
    return found


def profile(con: duckdb.DuckDBPyConnection) -> CorpusProfile:
    """The profile of the index behind ``con``.

    Raises:
        CatalogError: nothing was indexed.
    """
    require_index(con)
    rows = con.execute(
        "SELECT locator, count(*), "
        "string_agg(text, ' ' ORDER BY position, chunk_id), "
        "bool_and(coalesce(json_extract_string(metadata, '$.section_path') = '', "
        "false)), "
        "any_value(json_extract_string(metadata, '$.origin.path')) "
        "FROM chunks WHERE locator <> '' GROUP BY locator ORDER BY locator"
    ).fetchall()
    sizes: dict[str, int] = {}
    try:
        record = Record.model_validate_json(read_state(con, RECORD_KEY) or "")
        sizes = {name: item.file[0] for name, item in record.files.items() if item.file}
    except ValidationError:
        pass
    documents: dict[str, list[tuple[str, int]]] = {}
    texts: dict[str, list[str]] = {}
    origins: dict[str, str] = {}
    bare = []
    for locator, chunks, text, no_heading, origin in rows:
        path = local_path(locator)
        kind = PurePosixPath(path).suffix.lower() or "none"
        documents.setdefault(kind, []).append((path, chunks))
        words = " ".join(text.split()).casefold()
        if words:
            texts.setdefault(sha256(words.encode()).hexdigest(), []).append(path)
        if no_heading:
            bare.append(path)
        if origin:
            origins[path] = origin
    same = [
        Copies(documents=sorted(paths), reason="same text")
        for paths in texts.values()
        if len(paths) > 1
    ]
    together = [set(item.documents) for item in same]
    every = [path for listed in documents.values() for path, _ in listed]
    transcoded = [
        item
        for item in _transcoded(every, origins)
        if not any(set(item.documents) <= paths for paths in together)
    ]
    copies = sorted([*same, *transcoded], key=lambda item: item.documents)
    formats = [
        FormatProfile(
            format=kind,
            documents=len(listed),
            chunks=sum(chunks for _, chunks in listed),
            bytes=sum(sizes.get(path, 0) for path, _ in listed) if sizes else None,
        )
        for kind, listed in documents.items()
    ]
    return CorpusProfile(
        formats=sorted(formats, key=lambda item: (-item.documents, item.format)),
        copies=copies[:SHOWN],
        copies_total=len(copies),
        without_heading=bare[:SHOWN],
        without_heading_total=len(bare),
    )


def profile_corpus(store: "VectorStore") -> CorpusProfile:
    """Tell the shape of the corpus: formats, copies and pages with no heading.

    Two documents are copies when they have the same text, or when one is the
    transcoded page of the other. Nothing is written, and no model is called.

    Raises:
        CatalogError: nothing was indexed.
    """
    return profile(store._con)
