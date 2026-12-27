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

from duckdb_vectors.locator import for_path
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
# Reading a document: 64 KiB is about 16k tokens of English text, enough to read
# a long page without flooding an agent context; 1 MiB is the ceiling a caller
# may raise the cap to, and what a hard request is clamped to.
DEFAULT_GET_MAX_BYTES = 64 * 1024
DEFAULT_GET_HARD_MAX_BYTES = 1024 * 1024
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}
FIELD_KEYS = ("prefix_fields", "suffix_fields")

# Each overridable key: its environment variables (first one wins, the others are
# deprecated aliases), its manifest key path, and its default.
SETTING_KEYS: dict[str, tuple[tuple[str, ...], str, Any]] = {
    "pages": (("PAGES",), "pages", "."),
    "database": (("DATABASE", "DB_PATH"), "database", DEFAULT_DB_PATH),
    "work": (("WORK",), "work", ".duckdb-vectors"),
    "embeddings": (("EMBEDDINGS", "BACKEND"), "embeddings.model", DEFAULT_BACKEND),
    "models_folder": (("MODELS_FOLDER",), "embeddings.models_folder", None),
    "offline": (("OFFLINE",), "embeddings.offline", False),
    "top_k": (("TOP_K",), "top_k", DEFAULT_TOP_K),
    "prefix_fields": (("PREFIX_FIELDS",), "prefix.fields", []),
    "suffix_fields": (("SUFFIX_FIELDS",), "suffix.fields", []),
    "bm25": (("BM25",), "bm25", False),
    "drop_repeated_lines": (
        ("DROP_REPEATED_LINES",),
        "chunking.drop_repeated_lines",
        True,
    ),
    "annotation_model": (("ANNOTATION_MODEL",), "annotation.model", None),
    "skos_scheme": (("SKOS_SCHEME",), "skos.scheme", None),
    "topics_scheme": (("TOPICS_SCHEME",), "topics.scheme", None),
    "get_max_bytes": (("GET_MAX_BYTES",), "get_max_bytes", DEFAULT_GET_MAX_BYTES),
    "get_hard_max_bytes": (
        ("GET_HARD_MAX_BYTES",),
        "get_hard_max_bytes",
        DEFAULT_GET_HARD_MAX_BYTES,
    ),
}


# Settings whose default a packaged install may change: a manifest that does not
# set them leaves that default in place.
_PACKAGED_DEFAULTS = ("models_folder", "offline")


def use_bundled_models(folder: str | os.PathLike[str]) -> None:
    """Make ``folder`` the default model folder, and the offline mode the default.

    A packaged install, such as the Windows MSI, calls this at start-up for the
    models it ships. Only the defaults change: a flag, a ``DUCKDB_VECTORS_*``
    variable or a manifest key still wins over either.
    """
    for key, value in (("models_folder", str(folder)), ("offline", True)):
        env_names, key_path, _ = SETTING_KEYS[key]
        SETTING_KEYS[key] = (env_names, key_path, value)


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
    if key in ("top_k", "get_max_bytes", "get_hard_max_bytes"):
        return int(raw)
    if key == "bm25":
        return raw.strip().lower() in _TRUE
    if key in ("drop_repeated_lines", "offline"):
        value = raw.strip().lower()
        if value not in _TRUE | _FALSE:
            raise ValueError(f"{ENV_PREFIX}{key.upper()} is {raw!r}: use true or false")
        return value in _TRUE
    if key in FIELD_KEYS:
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
    if manifest is not None and (
        key not in _PACKAGED_DEFAULTS or key_path in manifest.explicit
    ):
        value = _manifest_value(manifest, key_path)
        if value is not None or default is None:
            return Resolved(value=value, origin=manifest.origin(key_path))
    return Resolved(value=default, origin="default")


def _convention(
    value: str | None, manifest: "Manifest | None", kind: str
) -> str | None:
    """The resolved path, else the dot file of the pages folder, else ``None``.

    ``kind`` is ``skos``, whose file is ``.skos.ttl``, or ``topics``, whose file
    is ``.topics.yaml``. A folder that is not a knowledge base, such as a plain
    documentation folder, gets its vocabulary by this convention alone.
    """
    if value or manifest is None:
        return value
    if kind == "skos":
        from duckdb_vectors.skos import find_scheme

        found = find_scheme(manifest.vocabulary_folder)
    else:
        from duckdb_vectors.annotation.topics import find_topics

        found = find_topics(manifest.vocabulary_folder)
    return str(found) if found else None


def _resolve_lock_timeout(lock_timeout: float | None) -> float:
    """Return the explicit timeout, else ``DUCKDB_VECTORS_LOCK_TIMEOUT``, else 10."""
    if lock_timeout is not None:
        return lock_timeout
    raw = _env("LOCK_TIMEOUT")
    return float(raw) if raw else DEFAULT_LOCK_TIMEOUT


def _resolve_fields(
    key: str, fields: list[str] | str | None, manifest: Manifest | None
) -> list[str]:
    """Return the explicit field specs, else the environment, else the manifest.

    ``key`` is ``prefix_fields`` or ``suffix_fields``. Each spec is validated,
    so a malformed value fails when settings are built instead of at the first
    indexed chunk. The environment variable separates specs with ``;``.
    """
    if fields is not None:
        parsed = parse_tag_fields(fields)
        return [f"{field.label}: {field.path}" for field in parsed]
    return list(resolve_setting(key, None, manifest).value)


class Settings(BaseModel):
    """Resolved settings for a vector store and its embedder.

    Each field falls back from the explicit argument to the matching
    ``DUCKDB_VECTORS_*`` environment variable, then to the manifest, and finally
    to a default. ``backend`` and ``embeddings`` name the same setting: the
    embeddings model string, such as ``local:BAAI/bge-small-en-v1.5``.
    ``lock_timeout`` bounds how many seconds the store waits for another
    process to release the database file before giving up. ``top_k`` is how
    many results a search returns when the caller does not say.
    ``prefix_fields`` and ``suffix_fields`` are the ordered ``label: $.path``
    fields embedded before and after each chunk (both empty means no
    projection), and ``bm25`` also matches them in keyword search.
    ``embedder_attributes`` are the provider attributes of the manifest that
    the embeddings model uses, with ``models_folder`` and ``offline`` when they
    are set, so that a local model is read from that folder and never
    downloaded in offline mode. ``skos_scheme`` is the path of the SKOS concept
    scheme whose concepts are resolved into each chunk, and ``topics_scheme``
    the path of the topic vocabulary whose labels are written into each chunk;
    both fall back to the dot file of the pages folder, or ``None``.
    ``get_max_bytes`` caps how much text ``get`` returns by default and
    ``get_hard_max_bytes`` is the ceiling any request is clamped to; the
    ``pages`` property is the folder ``get`` re-reads.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    db_path: str
    backend: str
    vector_sql: str | None = None
    text_sql: str | None = None
    lock_timeout: float = DEFAULT_LOCK_TIMEOUT
    top_k: int = DEFAULT_TOP_K
    prefix_fields: list[str] = []
    suffix_fields: list[str] = []
    bm25: bool = False
    embedder_attributes: dict[str, str] = {}
    skos_scheme: str | None = None
    topics_scheme: str | None = None
    get_max_bytes: int = DEFAULT_GET_MAX_BYTES
    get_hard_max_bytes: int = DEFAULT_GET_HARD_MAX_BYTES
    manifest: Manifest | None = Field(default=None, exclude=True)

    def __init__(
        self,
        db_path: str | None = None,
        backend: str | None = None,
        vector_sql: str | None = None,
        text_sql: str | None = None,
        lock_timeout: float | None = None,
        top_k: int | None = None,
        prefix_fields: list[str] | str | None = None,
        suffix_fields: list[str] | str | None = None,
        bm25: bool | None = None,
        embeddings: str | None = None,
        skos_scheme: str | None = None,
        topics_scheme: str | None = None,
        get_max_bytes: int | None = None,
        get_hard_max_bytes: int | None = None,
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
        models_folder = resolve_setting("models_folder", None, manifest).value
        if models_folder:
            attributes["models_folder"] = str(models_folder)
        if resolve_setting("offline", None, manifest).value:
            attributes["offline"] = "true"
        super().__init__(
            db_path=resolve_setting("database", db_path, manifest).value,
            backend=resolved_backend.value,
            vector_sql=vector_sql or _env("VECTOR_SQL"),
            text_sql=text_sql or _env("TEXT_SQL"),
            lock_timeout=_resolve_lock_timeout(lock_timeout),
            top_k=resolve_setting("top_k", top_k, manifest).value,
            prefix_fields=_resolve_fields("prefix_fields", prefix_fields, manifest),
            suffix_fields=_resolve_fields("suffix_fields", suffix_fields, manifest),
            bm25=resolve_setting("bm25", bm25, manifest).value,
            embedder_attributes=attributes,
            skos_scheme=_convention(
                resolve_setting("skos_scheme", skos_scheme, manifest).value,
                manifest,
                "skos",
            ),
            topics_scheme=_convention(
                resolve_setting("topics_scheme", topics_scheme, manifest).value,
                manifest,
                "topics",
            ),
            get_max_bytes=resolve_setting(
                "get_max_bytes", get_max_bytes, manifest
            ).value,
            get_hard_max_bytes=resolve_setting(
                "get_hard_max_bytes", get_hard_max_bytes, manifest
            ).value,
            manifest=manifest,
        )

    def with_vocabulary(self) -> "Settings":
        """These settings, with a vocabulary file created since they were read."""
        found = {
            name: _convention(None, self.manifest, name.removesuffix("_scheme"))
            for name in ("skos_scheme", "topics_scheme")
            if getattr(self, name) is None
        }
        return self.model_copy(update=found) if any(found.values()) else self

    @property
    def embeddings(self) -> str:
        """The embeddings model string; the same value as ``backend``."""
        return self.backend

    @property
    def work(self) -> Path:
        """The work folder of the knowledge base."""
        return Path(resolve_setting("work", None, self.manifest).value)

    @property
    def pages(self) -> Path:
        """The pages folder: what the indexer reads and ``get`` re-reads."""
        return Path(resolve_setting("pages", None, self.manifest).value)

    @property
    def memory_folder(self) -> Path | None:
        """The folder of the notes, or ``None`` when no memory is configured."""
        memory = self.manifest.memory if self.manifest is not None else None
        return self.pages / memory.folder if memory is not None else None

    @property
    def memory_prefix(self) -> str | None:
        """How the locator of a note starts, or ``None`` without a memory."""
        memory = self.manifest.memory if self.manifest is not None else None
        if memory is None:
            return None
        return str(for_path(f"{memory.folder}/x")).removesuffix("x")
