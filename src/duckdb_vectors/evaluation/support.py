"""What the evaluation commands share: sheets, JSON files, chunks and indexes."""

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.indexer import is_excluded
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.models import Chunk


class _SheetDumper(yaml.SafeDumper):
    """Long text as ``|`` blocks, empty fields as blanks to fill in."""


def _represent_text(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    if "\n" in value or len(value) > 80:
        value = "\n".join(line.rstrip() for line in value.strip().splitlines())
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


def _represent_blank(dumper: yaml.SafeDumper, _: None) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:null", "")


_SheetDumper.add_representer(str, _represent_text)


_SheetDumper.add_representer(type(None), _represent_blank)


def write_sheet(
    path: Path,
    records: list[dict],
    header: str = "",
    hints: dict[str, str] | None = None,
) -> None:
    """Write a sheet for a person to fill in, as YAML.

    Fields to fill are ``None`` and come out blank; ``hints`` maps a field to
    the comment written after it wherever it is blank. ``header`` becomes a
    comment block at the top of the file.
    """
    text = yaml.dump(
        records,
        Dumper=_SheetDumper,
        sort_keys=False,
        allow_unicode=True,
        width=88,
    )
    for field, hint in (hints or {}).items():
        pattern = rf"^(\s*(?:- )?{re.escape(field)}:)$"
        text = re.sub(pattern, rf"\1  # {hint}", text, flags=re.MULTILINE)
    comment = "".join(f"# {line}".rstrip() + "\n" for line in header.splitlines())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(comment + ("\n" if comment else "") + text, encoding="utf-8")


def read_sheet(path: Path) -> list[dict]:
    """The records of a sheet written by :func:`write_sheet`."""
    return yaml.safe_load(path.read_text(encoding="utf-8")) or []


def chunk_folder(
    folder: Path,
    spec: str = "composite",
    rules: WalkRules | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
) -> list[Chunk]:
    """The folder's chunks, exactly as ``duckdb-vectors index`` cuts them.

    ``spec`` is the chunker spec of the manifest's ``chunking`` section.
    ``rules``, ``recursive`` and ``exclude`` are those of ``index_folder``: they
    tell the files to read.
    """
    chunker = resolve_chunker(spec)
    configure = getattr(chunker, "configure", None)
    if rules is not None and configure is not None:
        configure(rules)
    skipped = [Path(item).resolve() for item in exclude]
    try:
        return [
            chunk
            for chunk in chunker.chunk_folder(folder, recursive=recursive)
            if not is_excluded(Path(folder), chunk.locator, skipped)
        ]
    finally:
        chunker.end_indexing()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_index(
    chunks: list[Chunk],
    db_path: Path,
    backend: str,
    prefix_fields: list[str] | None = None,
    suffix_fields: list[str] | None = None,
    bm25: bool = False,
    embedder: Any = None,
) -> Any:
    """Index ``chunks`` into a fresh store at ``db_path`` and reopen it.

    The same write path as ``duckdb-vectors index``: the projected text is
    embedded and fingerprinted, and the keyword index holds the projected
    fields when ``bm25`` is set. ``embedder`` lets several indexes share one
    loaded (or caching) model.
    """
    import datetime

    from duckdb_vectors.config import Settings
    from duckdb_vectors.etag import compute_etag
    from duckdb_vectors.store import VectorStore

    settings = Settings(
        db_path=str(db_path),
        backend=backend,
        prefix_fields=prefix_fields or [],
        suffix_fields=suffix_fields or [],
        bm25=bm25,
    )
    store = VectorStore(settings=settings, embedder=embedder)
    texts = store.embedded_texts(chunks)
    vectors = store.embedder.embed(texts)
    rows = [
        (
            chunk,
            compute_etag(text, store.embedder.model_identifier, store.dimensions),
            v,
        )
        for chunk, text, v in zip(chunks, texts, vectors, strict=True)
    ]
    store._write_rows(rows, datetime.datetime.now(datetime.UTC))
    store.close()
    return VectorStore(settings=settings, embedder=store.embedder)


class CachedEmbedder:
    """Embeds each distinct text once and shares the vectors between indexes."""

    def __init__(self, embedder: Any) -> None:
        self._embedder = embedder
        self._cache: dict[str, list[float]] = {}

    @property
    def model_identifier(self) -> str:
        return self._embedder.model_identifier

    @property
    def dimensions(self) -> int:
        return self._embedder.dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        missing = list(dict.fromkeys(t for t in texts if t not in self._cache))
        if missing:
            for text, vector in zip(
                missing, self._embedder.embed(missing), strict=True
            ):
                self._cache[text] = vector
        return [self._cache[text] for text in texts]

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        """Queries are embedded with the query prompt of the model, if any."""
        from duckdb_vectors.embedders.base import embed_queries

        return embed_queries(self._embedder, texts)
