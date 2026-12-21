"""Which embedding model built the vectors of a database.

Vectors of two models are not comparable, even when they have the same width:
a search across them returns hits that mean nothing. The database therefore
records the model that wrote its vectors, and the store refuses to search or to
extend them with another one. Indexing a folder with another model stays
possible, since it embeds every document again.

A database written before the record existed has none. Its model is unknown, so
only the width of its vectors is checked.
"""

import re

import duckdb
from pydantic import BaseModel, ValidationError

from duckdb_vectors.embedders.registry import canonical_embeddings

EMBEDDING_MODEL_KEY = "embedding_model"


class EmbeddingMismatchError(ValueError):
    """The configured embedding model is not the one that built the database."""


class EmbeddingRecord(BaseModel):
    """The model of the stored vectors, by its identifier and its width.

    ``previous`` names the model being replaced, from the first batch written
    with the new one until every document is embedded again.
    """

    model: str
    dimensions: int
    previous: str | None = None


def read(con: duckdb.DuckDBPyConnection) -> EmbeddingRecord | None:
    """The record of a database, or ``None`` when it has none it can read."""
    try:
        # fetchall, not fetchone: a result left open blocks the next statement.
        rows = con.execute(
            "SELECT value FROM index_state WHERE key = ?", [EMBEDDING_MODEL_KEY]
        ).fetchall()
        return EmbeddingRecord.model_validate_json(rows[0][0]) if rows else None
    except (duckdb.CatalogException, ValidationError):
        return None


def stored_dimensions(con: duckdb.DuckDBPyConnection) -> int | None:
    """The width of the embedding column, or ``None`` without one."""
    rows = con.execute(
        "SELECT data_type FROM duckdb_columns() WHERE schema_name = 'main' "
        "AND table_name = 'chunks' AND column_name = 'embedding'"
    ).fetchall()
    match = re.search(r"\[(\d+)\]", rows[0][0]) if rows else None
    return int(match.group(1)) if match else None


def display(model: str) -> str:
    """A model identifier, spelled as the ``embeddings`` setting takes it."""
    return canonical_embeddings(model)


def mismatch(
    record: EmbeddingRecord | None,
    stored: int | None,
    model: str,
    dimensions: int | None,
) -> str | None:
    """How the configured model differs from the stored vectors, or ``None``.

    ``stored`` is the width of the embedding column. An unknown width, on
    either side, is not compared.
    """
    if stored is not None and dimensions is not None and stored != dimensions:
        built = f"{display(record.model)}, " if record else ""
        return (
            f"built with {built}{stored} dimensions, but the configured model is "
            f"{display(model)}, {dimensions} dimensions"
        )
    if record is not None and record.model != model:
        return (
            f"built with {display(record.model)}, but the configured model is "
            f"{display(model)}"
        )
    return None
