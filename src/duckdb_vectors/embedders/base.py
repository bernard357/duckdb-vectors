"""The embedder protocol every backend implements, and where models are found."""

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

_TRUE = {"1", "true", "yes", "on"}


class ModelNotAvailableError(LookupError):
    """A model that the offline mode cannot load, because it is not on disk.

    ``model`` is the embeddings spec as written, ``folder`` the model folder that
    was searched (``None`` for the default cache of the library), and
    ``missing`` the first file found absent, when a download stopped halfway.
    """

    def __init__(
        self, model: str, folder: str | None, missing: str | None = None
    ) -> None:
        self.model = model
        self.folder = folder
        self.missing = missing
        where = f"the model folder {folder}" if folder else "the default model cache"
        detail = f" (missing: {missing})" if missing else ""
        super().__init__(
            f"Model '{model}' is not in {where}{detail}. Fetch it on a connected "
            f"machine with `duckdb-vectors fetch-models {model} --to DIR`."
        )


class ModelLocation(BaseModel):
    """Where a local backend reads its models, and whether it may download.

    ``folder`` is a Hugging Face hub cache that both the ``local:`` and the
    ``huggingface:`` backends read; ``None`` keeps the cache of each library.
    ``offline`` forbids every download.
    """

    folder: str | None = None
    offline: bool = False

    @classmethod
    def resolve(cls, attributes: Mapping[str, str] | None = None) -> "ModelLocation":
        """Read the attributes that settings passed, else the environment.

        Settings put ``models_folder`` and ``offline`` in the attributes from a
        flag, the environment, the manifest or a default; a caller with no
        settings, such as the evaluation commands, still gets
        ``DUCKDB_VECTORS_MODELS_FOLDER``, ``DUCKDB_VECTORS_OFFLINE`` and the
        defaults of a packaged install.
        """
        from duckdb_vectors.config import resolve_setting

        attributes = attributes or {}
        if "models_folder" in attributes or "offline" in attributes:
            raw = str(attributes.get("offline", "")).strip().lower()
            return cls(
                folder=attributes.get("models_folder") or None, offline=raw in _TRUE
            )
        folder = resolve_setting("models_folder").value
        offline = bool(resolve_setting("offline").value)
        return cls(folder=str(folder) if folder else None, offline=offline)


@runtime_checkable
class Embedder(Protocol):
    """A text embedding backend.

    Implementations turn strings into fixed-dimension float vectors. The
    ``model_identifier`` and ``dimensions`` feed the etag so a backend change
    invalidates stored vectors.
    """

    @property
    def model_identifier(self) -> str:
        """Stable identifier of the backing model, e.g. ``fastembed:bge-small``."""
        ...

    @property
    def dimensions(self) -> int:
        """Dimensionality of the vectors this backend produces."""
        ...

    @property
    def known_dimensions(self) -> int | None:
        """The dimensions when they are known without loading the model.

        A diagnostic, such as ``duckdb-vectors doctor``, reads this instead of
        ``dimensions`` so that it never probes, downloads or loads a model;
        ``None`` means it cannot tell without doing so.
        """
        ...

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts, preserving input order."""
        ...


def embed_queries(embedder: Embedder, texts: list[str]) -> list[list[float]]:
    """Embed search queries: with ``embed_query`` when the backend has one.

    Some models are trained with one prompt for a query and another for a
    passage, such as embeddinggemma. A backend that knows them offers
    ``embed_query`` next to ``embed``, which embeds passages; any other backend
    embeds a query as it embeds a passage.
    """
    method = getattr(embedder, "embed_query", None)
    return method(texts) if method is not None else embedder.embed(texts)


LICENCE_PATTERNS = ("LICENSE*", "LICENCE*", "README.md")


_HIDDEN_PARTS = {"blobs", ".locks", ".no_exist"}


def files_under(folder: str) -> set[str]:
    """The files a reader sees under ``folder``, relative to it, with ``/``.

    In a Hugging Face hub cache the snapshot files are links into a ``blobs``
    store; the store and the lock files are left out, so each file counts once.
    """
    from pathlib import Path

    root = Path(folder)
    if not root.exists():
        return set()
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and not _HIDDEN_PARTS & set(path.relative_to(root).parts)
    }


def folder_bytes(folder: str) -> int:
    """The bytes stored under ``folder``, each file once (links not followed)."""
    from pathlib import Path

    root = Path(folder)
    if not root.exists():
        return 0
    return sum(
        path.stat().st_size
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    )


def fetch_licence(repo_id: str, folder: str) -> None:
    """Download the licence and model card of ``repo_id`` into ``folder``.

    The model card carries the licence of repositories that hold no licence
    file. A repository with neither is left as it is.
    """
    from huggingface_hub import snapshot_download

    snapshot_download(
        repo_id=repo_id, cache_dir=folder, allow_patterns=list(LICENCE_PATTERNS)
    )
