"""Configuration resolution for duckdb-vectors.

Precedence: explicit argument or flag > environment variable
(``DUCKDB_VECTORS_*``) > manifest > default. The manifest is the optional
``.duckdb-vectors.yaml`` of a knowledge base; ``Settings()`` never looks for
one by itself, so building settings has no filesystem side effect.
"""

import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from duckdb_vectors.manifest import (
    DEFAULT_EMBEDDINGS,
    Manifest,
    load_manifest,
)
from duckdb_vectors.tagging import parse_tag_fields

ENV_PREFIX = "DUCKDB_VECTORS_"
DEFAULT_DB_PATH = "vectors.duckdb"
DEFAULT_BACKEND = DEFAULT_EMBEDDINGS
DEFAULT_LOCK_TIMEOUT = 10.0
DEFAULT_TOP_K = 20
_TRUE = {"1", "true", "yes", "on"}

# Each overridable key: its environment variables (first one wins, the others are
# deprecated aliases), its manifest key path, and its default.
SETTING_KEYS: dict[str, tuple[tuple[str, ...], str, Any]] = {
    "pages": (("PAGES",), "pages", "."),
    "database": (("DATABASE", "DB_PATH"), "database", DEFAULT_DB_PATH),
    "work": (("WORK",), "work", ".duckdb-vectors"),
    "embeddings": (("EMBEDDINGS", "BACKEND"), "embeddings.model", DEFAULT_BACKEND),
    "top_k": (("TOP_K",), "top_k", DEFAULT_TOP_K),
    "tag_fields": (("TAG_FIELDS",), "tags.fields", []),
    "tag_bm25": (("TAG_BM25",), "tags.bm25", False),
    "annotation_model": (("ANNOTATION_MODEL",), "annotation.model", None),
}


class Resolved(BaseModel):
    """A resolved value and where it came from.

    ``origin`` is ``flag``, ``environment``, ``manifest`` or ``default``.
    """

    value: Any
    origin: str


def _env(name: str) -> str | None:
    """Read an environment variable under the project prefix."""
    return os.environ.get(f"{ENV_PREFIX}{name}")


def _env_first(names: tuple[str, ...]) -> str | None:
    for name in names:
        raw = _env(name)
        if raw not in (None, ""):
            return raw
    return None


def _manifest_value(manifest: Manifest | None, key_path: str) -> Any:
    value: Any = manifest
    for part in key_path.split("."):
        value = getattr(value, part)
    return value


def _coerce(key: str, raw: str) -> Any:
    if key == "top_k":
        return int(raw)
    if key == "tag_bm25":
        return raw.strip().lower() in _TRUE
    if key == "tag_fields":
        return [f"{f.label}: {f.path}" for f in parse_tag_fields(raw)]
    return raw


def resolve_setting(
    key: str, flag: Any = None, manifest: Manifest | None = None
) -> Resolved:
    """Resolve one setting of :data:`SETTING_KEYS` and report its origin."""
    env_names, key_path, default = SETTING_KEYS[key]
    if flag is not None and flag != []:
        return Resolved(value=flag, origin="flag")
    raw = _env_first(env_names)
    if raw is not None:
        return Resolved(value=_coerce(key, raw), origin="environment")
    if manifest is not None:
        value = _manifest_value(manifest, key_path)
        if value is not None or default is None:
            return Resolved(value=value, origin=manifest.origin(key_path))
    return Resolved(value=default, origin="default")


def _resolve_lock_timeout(lock_timeout: float | None) -> float:
    """Return the explicit timeout, else ``DUCKDB_VECTORS_LOCK_TIMEOUT``, else 10."""
    if lock_timeout is not None:
        return lock_timeout
    raw = _env("LOCK_TIMEOUT")
    return float(raw) if raw else DEFAULT_LOCK_TIMEOUT


def _resolve_tag_fields(
    tag_fields: list[str] | str | None, manifest: Manifest | None
) -> list[str]:
    """Return the explicit tag specs, else the environment, else the manifest.

    Each spec is validated, so a malformed value fails when settings are built
    instead of at the first indexed chunk. The environment variable separates
    specs with ``;``.
    """
    if tag_fields is not None:
        fields = parse_tag_fields(tag_fields)
        return [f"{field.label}: {field.path}" for field in fields]
    return list(resolve_setting("tag_fields", None, manifest).value)


class Settings(BaseModel):
    """Resolved settings for a vector store and its embedder.

    Each field falls back from the explicit argument to the matching
    ``DUCKDB_VECTORS_*`` environment variable, then to the manifest, and finally
    to a default. ``backend`` and ``embeddings`` name the same setting: the
    embeddings model string, such as ``local:BAAI/bge-small-en-v1.5``.
    ``lock_timeout`` bounds how many seconds the store waits for another
    process to release the database file before giving up. ``top_k`` is how
    many results a search returns when the caller does not say. ``tag_fields``
    is the ordered list of ``label: $.path`` tags embedded with each chunk (empty
    means tagging is off), and ``tag_bm25`` also matches those tags in keyword
    search. ``embedder_attributes`` are the provider attributes of the manifest
    that the embeddings model uses.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    db_path: str
    backend: str
    vector_sql: str | None = None
    text_sql: str | None = None
    lock_timeout: float = DEFAULT_LOCK_TIMEOUT
    top_k: int = DEFAULT_TOP_K
    tag_fields: list[str] = []
    tag_bm25: bool = False
    embedder_attributes: dict[str, str] = {}
    manifest: Manifest | None = Field(default=None, exclude=True)

    def __init__(
        self,
        db_path: str | None = None,
        backend: str | None = None,
        vector_sql: str | None = None,
        text_sql: str | None = None,
        lock_timeout: float | None = None,
        top_k: int | None = None,
        tag_fields: list[str] | str | None = None,
        tag_bm25: bool | None = None,
        embeddings: str | None = None,
        manifest: Manifest | str | os.PathLike[str] | None = None,
    ) -> None:
        if manifest is not None and not isinstance(manifest, Manifest):
            manifest = load_manifest(manifest)
        resolved_backend = resolve_setting(
            "embeddings", backend or embeddings, manifest
        )
        attributes: dict[str, str] = {}
        if manifest is not None:
            attributes = manifest.attributes("embeddings", resolved_backend.value)
        super().__init__(
            db_path=resolve_setting("database", db_path, manifest).value,
            backend=resolved_backend.value,
            vector_sql=vector_sql or _env("VECTOR_SQL"),
            text_sql=text_sql or _env("TEXT_SQL"),
            lock_timeout=_resolve_lock_timeout(lock_timeout),
            top_k=resolve_setting("top_k", top_k, manifest).value,
            tag_fields=_resolve_tag_fields(tag_fields, manifest),
            tag_bm25=resolve_setting("tag_bm25", tag_bm25, manifest).value,
            embedder_attributes=attributes,
            manifest=manifest,
        )

    @property
    def embeddings(self) -> str:
        """The embeddings model string; the same value as ``backend``."""
        return self.backend

    @property
    def work(self) -> Path:
        """The work folder of the knowledge base."""
        return Path(resolve_setting("work", None, self.manifest).value)
