"""The LangChain adapter exposes a DuckDB index as a VectorStore."""

import pytest
from langchain_core.documents import Document

from duckdb_vectors import VectorStore
from duckdb_vectors.integrations.langchain import DuckDBVectorsStore


@pytest.fixture
def store(tmp_path):
    store = VectorStore(db_path=str(tmp_path / "test.duckdb"), backend="hashing")
    yield store
    store.close()


@pytest.fixture
def adapter(store):
    return DuckDBVectorsStore(store=store)


def test_add_texts_returns_the_ids_and_writes_the_chunks(adapter, store):
    ids = adapter.add_texts(["alpha text", "beta text"], source="doc.md")
    assert len(ids) == 2
    assert store.count() == 2


def test_add_texts_keeps_ids_and_metadata(adapter, store):
    ids = adapter.add_texts(
        ["alpha text"],
        metadatas=[{"section": "intro"}],
        ids=["chunk-1"],
        source="doc.md",
    )
    assert ids == ["chunk-1"]
    assert store.get_vectors(["chunk-1"])[0].metadata == {"section": "intro"}


def test_similarity_search_returns_documents(adapter):
    adapter.add_texts(
        ["the agent searches its own documents"], ids=["a"], source="doc.md"
    )
    documents = adapter.similarity_search("documents", k=1)
    assert isinstance(documents[0], Document)
    assert documents[0].metadata["chunk_id"] == "a"


def test_similarity_search_with_score_is_ranked(adapter):
    adapter.add_texts(["alpha text", "beta text", "gamma text"], source="doc.md")
    hits = adapter.similarity_search_with_score("beta", k=3)
    scores = [score for _, score in hits]
    assert len(hits) == 3
    assert scores == sorted(scores, reverse=True)


def test_a_filter_narrows_the_search(adapter):
    adapter.add_texts(
        ["alpha text", "alpha other"],
        metadatas=[{"kind": "kept"}, {"kind": "dropped"}],
        source="doc.md",
    )
    hits = adapter.similarity_search_with_score("alpha", k=5, filter={"kind": "kept"})
    assert [document.metadata["kind"] for document, _ in hits] == ["kept"]


def test_delete_removes_the_chunks(adapter, store):
    ids = adapter.add_texts(["alpha text", "beta text"], source="doc.md")
    adapter.delete(ids[:1])
    assert store.count() == 1


def test_from_texts_uses_an_explicit_store(store):
    adapter = DuckDBVectorsStore.from_texts(
        ["alpha text"], store=store, source="doc.md"
    )
    assert isinstance(adapter, DuckDBVectorsStore)
    assert store.count() == 1


def test_similarity_search_by_vector_returns_documents(adapter, store):
    adapter.add_texts(["alpha text", "beta text"], ids=["a", "b"], source="doc.md")
    embedding = store.embedder.embed(["beta text"])[0]
    documents = adapter.similarity_search_by_vector(embedding, k=1)
    assert documents[0].id == "b"


def test_get_by_ids_returns_documents(adapter):
    adapter.add_texts(
        ["alpha text"], ids=["a"], metadatas=[{"kind": "kept"}], source="doc.md"
    )
    documents = adapter.get_by_ids(["a"])
    assert documents[0].id == "a"
    assert documents[0].metadata["kind"] == "kept"
