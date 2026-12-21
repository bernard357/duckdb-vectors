"""LangChain ``VectorStore`` adapter over a duckdb-vectors index.

LangChain is optional: install ``duckdb-vectors[langchain]``. The adapter
wraps a :class:`duckdb_vectors.VectorStore`, which owns chunking and
embedding; the LangChain ``Embeddings`` accepted by ``from_texts`` is kept
for interface compatibility and is not used.
"""

from collections.abc import Callable, Iterable, Sequence
from typing import Any
from uuid import uuid4

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import VectorStore as LangChainVectorStore

from duckdb_vectors.models import Chunk, SearchResult
from duckdb_vectors.store import VectorStore


def _metadata(chunk: Chunk) -> dict[str, Any]:
    """Map the stored fields of a chunk to document metadata."""
    return {
        **chunk.metadata,
        "chunk_id": chunk.chunk_id,
        "locator": chunk.locator,
        "source": chunk.locator,
        "title": chunk.title,
        "position": chunk.position,
    }


def _document(result: SearchResult) -> Document:
    """Map one duckdb-vectors hit to a LangChain document."""
    metadata = _metadata(result.chunk) | {
        "vector_rank": result.vector_rank,
        "text_rank": result.text_rank,
        "score": result.score,
    }
    return Document(
        id=result.chunk.chunk_id, page_content=result.chunk.text, metadata=metadata
    )


class DuckDBVectorsStore(LangChainVectorStore):
    """A LangChain ``VectorStore`` over one DuckDB file.

    The wrapped store owns embedding and hybrid ranking. ``embedding`` is
    stored only so that LangChain helpers which read it do not fail.
    """

    def __init__(self, store: VectorStore, embedding: Embeddings | None = None) -> None:
        self._store = store
        self.embedding = embedding

    @property
    def store(self) -> VectorStore:
        """The wrapped duckdb-vectors store."""
        return self._store

    def add_texts(
        self,
        texts: Iterable[str],
        metadatas: list[dict[str, Any]] | None = None,
        *,
        ids: list[str] | None = None,
        locator: str | None = None,
        source: str | None = None,
        **kwargs: Any,
    ) -> list[str]:
        """Upsert texts and return their ids, generated when omitted.

        ``locator`` names the document of the batch, or each metadata's
        ``locator`` key is used. ``source`` is the deprecated name, kept for
        one release.
        """
        texts = list(texts)
        ids = ids or [uuid4().hex for _ in texts]
        self._store.add_texts(
            ids=ids, texts=texts, metadatas=metadatas, locator=locator or source
        )
        return ids

    def similarity_search(
        self, query: str, k: int = 4, **kwargs: Any
    ) -> list[Document]:
        """Return the top-k documents for a query."""
        hits = self.similarity_search_with_score(query, k=k, **kwargs)
        return [document for document, _ in hits]

    def similarity_search_with_score(
        self, query: str, k: int = 4, **kwargs: Any
    ) -> list[tuple[Document, float]]:
        """Return the top-k documents with their fused score, best first."""
        results = self._store.query(query, top_k=k, filter=kwargs.get("filter"))
        return [(_document(result), result.score) for result in results]

    def similarity_search_by_vector(
        self, embedding: list[float], k: int = 4, **kwargs: Any
    ) -> list[Document]:
        """Return the top-k documents for a query embedding."""
        results = self._store.query_vectors(
            embedding, top_k=k, filter=kwargs.get("filter")
        )
        return [_document(result) for result in results]

    def get_by_ids(self, ids: Sequence[str], /) -> list[Document]:
        """Return the documents stored under ``ids``, in the order given."""
        return [
            Document(
                id=chunk.chunk_id,
                page_content=chunk.text,
                metadata=_metadata(chunk),
            )
            for chunk in self._store.get_vectors(list(ids))
        ]

    def delete(self, ids: list[str] | None = None, **kwargs: Any) -> None:
        """Delete documents by id."""
        self._store.delete_vectors(list(ids or []))

    def _select_relevance_score_fn(self) -> Callable[[float], float]:
        """The fused score already grows with relevance."""
        return lambda score: score

    @classmethod
    def from_texts(
        cls,
        texts: list[str],
        embedding: Embeddings | None = None,
        metadatas: list[dict[str, Any]] | None = None,
        *,
        ids: list[str] | None = None,
        locator: str | None = None,
        source: str | None = None,
        store: VectorStore | None = None,
        **kwargs: Any,
    ) -> "DuckDBVectorsStore":
        """Build an adapter from texts.

        Pass ``store`` to reuse an open index, or the keyword arguments of
        :class:`duckdb_vectors.VectorStore` (``db_path``, ``backend``, ...)
        to open one. ``embedding`` is accepted for interface compatibility
        and ignored: the store embeds with its own backend. ``source`` is the
        deprecated name of ``locator``, kept for one release.
        """
        adapter = cls(store=store or VectorStore(**kwargs), embedding=embedding)
        adapter.add_texts(
            texts, metadatas=metadatas, ids=ids, locator=locator or source
        )
        return adapter
