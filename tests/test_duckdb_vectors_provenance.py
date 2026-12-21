"""Which model built the vectors of a database, and what a mismatch does."""

import duckdb
import pytest
from typer.testing import CliRunner

from duckdb_vectors import provenance
from duckdb_vectors.cli import app, main
from duckdb_vectors.embedders.hashing import HashingEmbedder
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.provenance import EmbeddingMismatchError
from duckdb_vectors.store import VectorStore


class NamedEmbedder(HashingEmbedder):
    """The hashing embedder under another model name, with other vectors."""

    def __init__(self, name: str, dimensions: int = 8) -> None:
        super().__init__(dimensions)
        self.name = name
        self.embedded: list[str] = []

    @property
    def model_identifier(self) -> str:
        return self.name

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embedded.extend(texts)
        return super().embed([f"{self.name} {text}" for text in texts])


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "kb.duckdb")


@pytest.fixture
def docs(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.md").write_text("# A\n\nAlpha text.\n", encoding="utf-8")
    return folder


def open_with(db_path, name, dimensions=8):
    return VectorStore(db_path=db_path, embedder=NamedEmbedder(name, dimensions))


def record_of(db_path):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return provenance.read(con)
    finally:
        con.close()


def forget(db_path):
    """Make the file look like one written before models were recorded."""
    con = duckdb.connect(db_path)
    con.execute(
        "DELETE FROM index_state WHERE key = ?", [provenance.EMBEDDING_MODEL_KEY]
    )
    con.close()


def test_indexing_records_the_model(db_path, docs):
    with open_with(db_path, "fastembed:one") as store:
        index_folder(store, docs)
    record = record_of(db_path)
    assert (record.model, record.dimensions) == ("fastembed:one", 8)
    assert record.previous is None


def test_adding_texts_records_the_model(db_path):
    with open_with(db_path, "one") as store:
        store.add_texts(["a"], ["alpha"], locator="memory://a")
    assert record_of(db_path).model == "one"


def test_a_search_with_another_model_of_the_same_width_is_refused(db_path, docs):
    with open_with(db_path, "fastembed:one") as store:
        index_folder(store, docs)
    with open_with(db_path, "hf:two") as store:
        with pytest.raises(EmbeddingMismatchError) as error:
            store.query("alpha")
        assert store.embedder.embedded == []  # refused before any embedding
    message = str(error.value)
    # Both models, spelled as the embeddings setting takes them.
    assert "local:one" in message and "huggingface:two" in message


def test_a_search_with_another_width_is_refused(db_path, docs):
    with open_with(db_path, "one") as store:
        index_folder(store, docs)
    with open_with(db_path, "two", 16) as store:
        with pytest.raises(EmbeddingMismatchError, match="8 dimensions.*two.*16"):
            store.query("alpha")
        with pytest.raises(EmbeddingMismatchError):
            store.query_vectors([0.0] * 16)


def test_adding_texts_with_another_model_is_refused(db_path):
    with open_with(db_path, "one") as store:
        store.add_texts(["a"], ["alpha"], locator="memory://a")
    with open_with(db_path, "two") as store:
        with pytest.raises(EmbeddingMismatchError):
            store.add_texts(["b"], ["beta"], locator="memory://b")
        assert store.count() == 1


def test_an_emptied_database_accepts_another_model(db_path):
    with open_with(db_path, "one") as store:
        store.add_texts(["a"], ["alpha"], locator="memory://a")
        store.delete_vectors(["a"])
    with open_with(db_path, "two") as store:
        store.add_texts(["b"], ["beta"], locator="memory://b")
    record = record_of(db_path)
    assert (record.model, record.previous) == ("two", None)


def test_an_empty_database_takes_the_width_of_the_model(db_path, docs):
    """A server creates an empty file at start; its model may still change."""
    with open_with(db_path, "one") as store:
        assert store.count() == 0
    with open_with(db_path, "two", 16) as store:
        assert store.query("alpha") == []
        index_folder(store, docs)
        assert store.query("alpha")
    record = record_of(db_path)
    assert (record.model, record.dimensions) == ("two", 16)


def test_indexing_with_another_model_re_embeds_every_document(db_path, docs):
    """The documents added by software too: no vector of the old model stays."""
    with open_with(db_path, "one") as store:
        index_folder(store, docs)
        store.add_texts(["m"], ["memory text"], locator="memory://m")
    with open_with(db_path, "two") as store:
        report = index_folder(store, docs)
        assert report.embedded == 2
        assert report.chunks == 1  # the folder still holds one chunk
        for chunk in store.list_vectors():
            assert chunk.etag == compute_etag(chunk.text, "two", 8)
        assert store.query("memory text", top_k=1)[0].chunk.chunk_id == "m"
    assert record_of(db_path) == provenance.EmbeddingRecord(model="two", dimensions=8)


def test_an_interrupted_model_change_is_finished_by_the_next_run(db_path, docs):
    (docs / "b.md").write_text("# B\n\nBeta text.\n", encoding="utf-8")
    with open_with(db_path, "one") as store:
        index_folder(store, docs)
        store.add_texts(["m"], ["memory text"], locator="memory://m")
    with open_with(db_path, "two") as store:
        index_folder(
            store, docs, batch_size=1, progress=lambda state: state.files_done < 1
        )
    assert record_of(db_path).previous == "one"
    with open_with(db_path, "two") as store:
        index_folder(store, docs)
        assert {chunk.etag for chunk in store.list_vectors()} == {
            compute_etag(chunk.text, "two", 8) for chunk in store.list_vectors()
        }
    assert record_of(db_path).previous is None


def test_indexing_with_another_width_says_what_to_do(db_path, docs):
    with open_with(db_path, "one") as store:
        index_folder(store, docs)
    with open_with(db_path, "two", 16) as store:
        with pytest.raises(EmbeddingMismatchError, match="delete"):
            index_folder(store, docs)
    assert record_of(db_path).model == "one"


def test_a_database_without_a_record_still_opens(db_path, docs):
    with open_with(db_path, "one") as store:
        index_folder(store, docs)
    forget(db_path)
    with open_with(db_path, "one") as store:
        assert store.query("alpha")
        # Its rows have an unknown origin, so an addition does not vouch for them.
        store.add_texts(["m"], ["memory"], locator="memory://m")
        assert provenance.read(store._con) is None
        index_folder(store, docs)
        assert provenance.read(store._con).model == "one"


def test_a_database_without_a_record_still_checks_the_width(db_path, docs):
    with open_with(db_path, "one") as store:
        index_folder(store, docs)
    forget(db_path)
    with open_with(db_path, "two", 16) as store:
        with pytest.raises(EmbeddingMismatchError, match="8 dimensions"):
            store.query("alpha")


def test_an_unreadable_record_counts_as_none(db_path):
    with open_with(db_path, "one") as store:
        store.write_state(provenance.EMBEDDING_MODEL_KEY, "not json")
        assert provenance.read(store._con) is None


def test_the_command_line_reports_a_mismatch_without_a_traceback(
    db_path, docs, monkeypatch, capsys
):
    index = ["index", str(docs), "--database", db_path, "--embeddings", "hashing:8"]
    assert CliRunner().invoke(app, index).exit_code == 0
    monkeypatch.setattr(
        "sys.argv",
        ["dv", "search", "a", "--database", db_path, "--embeddings", "hashing:16"],
    )
    with pytest.raises(SystemExit) as stop:
        main()
    assert stop.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "hashing:8" in err and "hashing:16" in err
