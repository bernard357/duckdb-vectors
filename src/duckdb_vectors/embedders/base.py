"""The embedder protocol every backend implements."""

from typing import Protocol, runtime_checkable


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
