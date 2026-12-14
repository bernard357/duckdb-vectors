"""Tests for tag projection, the embedded-text builder and tagged indexing."""

import shutil

import duckdb
import pytest

from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore
from duckdb_vectors.tagging import (
    TagField,
    parse_tag_field,
    parse_tag_fields,
    project_many,
    project_placed,
    project_tags,
    projected_text,
    render_block,
)

PRODUCT_TAGS = ["product: $.product.name"]

METADATA = {
    "title": "Refund policy",
    "product": {"name": "Atlas", "tier": ["enterprise", "consumer"]},
    "audience": ["finance", "support"],
    "authors": [{"name": "ada"}, {"name": "lin"}],
    "published": "2026-03-01",
    "my-key": "hyphen",
    "empty": [],
    "nothing": None,
}


def fields(*specs: str) -> list[TagField]:
    return parse_tag_fields(list(specs))


def test_parse_tag_field_splits_on_first_colon():
    parsed = parse_tag_field("product: $.product.name")
    assert parsed == TagField(label="product", path="$.product.name")


@pytest.mark.parametrize(
    "spec", ["$.title", "title:", ": $.title", "title: title", "title $.title"]
)
def test_parse_tag_field_rejects_malformed_specs(spec):
    with pytest.raises(ValueError, match="expected 'label: \\$.path'"):
        parse_tag_field(spec)


def test_parse_tag_fields_accepts_semicolon_string_and_none():
    parsed = parse_tag_fields("a: $.a; b: $.b ;; ")
    assert [f.label for f in parsed] == ["a", "b"]
    assert parse_tag_fields(None) == []


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("$.title", "Refund policy"),
        ("$.product.name", "Atlas"),
        ("$.product.tier[*]", "enterprise, consumer"),
        ("$.audience[*]", "finance, support"),
        ("$.audience[0]", "finance"),
        ("$.audience[#-1]", "support"),
        ("$.authors[*].name", "ada, lin"),
        ("$.published", "2026-03-01"),
        ('$."my-key"', "hyphen"),
    ],
)
def test_projection_evaluates_json_path(path, expected):
    assert project_tags(METADATA, fields(f"tag: {path}")) == [("tag", expected)]


@pytest.mark.parametrize(
    "path", ["$.missing", "$.missing.deep", "$.empty[*]", "$.nothing", "$.empty[0]"]
)
def test_missing_or_empty_values_give_no_tag(path):
    assert project_tags(METADATA, fields(f"tag: {path}")) == []


def test_tags_keep_the_declared_order():
    spec = fields("b: $.product.name", "a: $.title", "c: $.audience[*]")
    assert [label for label, _ in project_tags(METADATA, spec)] == ["b", "a", "c"]


def test_filter_expressions_are_rejected_by_duckdb():
    with pytest.raises(duckdb.Error):
        project_tags(METADATA, fields("x: $.authors[?(@.name=='ada')].name"))


def test_project_many_keeps_input_order_and_deduplicates():
    metadatas = [{"k": "one"}, {"k": "two"}, {"k": "one"}, {}]
    result = project_many(metadatas, fields("k: $.k"))
    assert result == [[("k", "one")], [("k", "two")], [("k", "one")], []]


def test_no_fields_or_no_metadata():
    assert project_many([{"a": 1}], []) == [[]]
    assert project_many([], fields("a: $.a")) == []


def test_projected_text_puts_the_prefix_before_the_raw_text():
    text = projected_text(
        "The window is 30 days.", [("title", "Refunds"), ("a", "b, c")], []
    )
    assert text == "title: Refunds\na: b, c\n\nThe window is 30 days."


def test_projected_text_puts_the_suffix_after_the_raw_text():
    text = projected_text("body", [("crumbs", "A")], [("notes", "[^n]: note")])
    assert text == "crumbs: A\n\nbody\n\nnotes: [^n]: note"
    assert projected_text("body", [], [("notes", "x")]) == "body\n\nnotes: x"


def test_a_multi_line_value_is_indented_under_its_label():
    assert render_block([("breadcrumbs", "Setup\nRetries"), ("b", "c")]) == (
        "breadcrumbs: Setup\n  Retries\nb: c"
    )


def test_projected_text_without_fields_is_the_raw_text():
    assert projected_text("raw", [], []) == "raw"


def test_project_placed_splits_prefix_and_suffix_in_one_pass():
    heads, tails = project_placed(
        [{"a": "x", "b": "y"}, {"b": "z"}],
        fields("first: $.a"),
        fields("second: $.b", "third: $.missing"),
    )
    assert heads == [[("first", "x")], []]
    assert tails == [[("second", "y")], [("second", "z")]]


def test_a_block_is_never_truncated():
    long_value = "word " * 5000
    text = projected_text("body", [("note", long_value)], [])
    assert text.startswith(f"note: {long_value}")
    assert text.endswith("\n\nbody")


# Indexing with tags


def _store(tmp_path, name="idx.duckdb", **settings):
    return VectorStore(
        settings=Settings(db_path=str(tmp_path / name), backend="hashing", **settings)
    )


def test_corpus_fixture_has_every_tag_pattern(tagged_store):
    chunks = tagged_store.list_vectors()
    assert len(chunks) == 16
    metadata = [chunk.metadata for chunk in chunks]
    assert all(m["kind"] == "guide" for m in metadata)
    assert len({m["doc_id"] for m in metadata}) == 8
    assert sum("owner" in m for m in metadata) == 4
    assert {m["published"] for m in metadata} >= {"2026-03-01"}


def test_stored_text_stays_raw_and_the_embedding_sees_the_tags(tagged_store):
    chunk = tagged_store.list_vectors()[0]
    assert "product:" not in chunk.text
    tagged = tagged_store.embedded_texts([chunk])[0]
    assert tagged.startswith("product: ")
    assert tagged.endswith(f"\n\n{chunk.text}")
    stored = tagged_store._con.execute(
        "SELECT embedding, etag FROM chunks WHERE chunk_id = ?", [chunk.chunk_id]
    ).fetchone()
    assert list(stored[0]) == pytest.approx(tagged_store.embedder.embed([tagged])[0])
    assert stored[1] == compute_etag(
        tagged,
        tagged_store.embedder.model_identifier,
        tagged_store.embedder.dimensions,
    )


def test_index_is_identical_to_untagged_when_tagging_is_off(tmp_path, tagged_folder):
    store = _store(tmp_path)
    index_folder(store, tagged_folder)
    for chunk in store.list_vectors():
        row = store._con.execute(
            "SELECT embedding, etag FROM chunks WHERE chunk_id = ?", [chunk.chunk_id]
        ).fetchone()
        assert row[1] == compute_etag(
            chunk.text, store.embedder.model_identifier, store.embedder.dimensions
        )
        assert list(row[0]) == pytest.approx(store.embedder.embed([chunk.text])[0])
    store.close()


def test_changing_the_tags_re_embeds_only_chunks_that_gain_a_prefix(
    tmp_path, tagged_folder
):
    store = _store(tmp_path)
    first = index_folder(store, tagged_folder)
    assert first.embedded == 16
    store.close()
    # "owner" exists on 2 of 8 documents (4 of 16 chunks): only they change.
    store = _store(tmp_path, prefix_fields=["owner: $.owner"])
    second = index_folder(store, tagged_folder)
    assert second.embedded == 4
    assert second.reused == 12
    store.close()


def test_moving_a_field_from_prefix_to_suffix_re_embeds_its_chunks(
    tmp_path, tagged_folder
):
    store = _store(tmp_path, prefix_fields=["owner: $.owner"])
    assert index_folder(store, tagged_folder).embedded == 16
    store.close()
    store = _store(tmp_path, suffix_fields=["owner: $.owner"])
    moved = index_folder(store, tagged_folder)
    store.close()
    assert (moved.embedded, moved.reused) == (4, 12)


def test_changing_one_frontmatter_value_re_embeds_only_its_chunks(
    tmp_path, tagged_folder
):
    corpus = tmp_path / "corpus"
    shutil.copytree(tagged_folder, corpus)
    store = _store(tmp_path, prefix_fields=PRODUCT_TAGS)
    assert index_folder(store, corpus).embedded == 16
    assert index_folder(store, corpus).embedded == 0
    page = corpus / "pricing.md"
    page.write_text(page.read_text().replace("name: Atlas", "name: Borealis"))
    report = index_folder(store, corpus)
    assert report.embedded == 2
    assert report.written == 2
    store.close()


def test_put_vectors_embeds_the_tagged_text_too(tmp_path):
    store = _store(tmp_path, prefix_fields=["kind: $.kind"])
    store.add_texts(
        ids=["a"],
        texts=["alpha beta"],
        metadatas=[{"kind": "faq"}],
        source="doc.md",
    )
    row = store._con.execute("SELECT text, etag FROM chunks").fetchone()
    assert row[0] == "alpha beta"
    assert row[1] == compute_etag(
        "kind: faq\n\nalpha beta",
        store.embedder.model_identifier,
        store.embedder.dimensions,
    )
    store.close()


# Keyword matching of tags and the ``tags`` column migration


def _tagged_pair(tmp_path, name="idx.duckdb", **settings):
    store = _store(tmp_path, name, prefix_fields=["product: $.product"], **settings)
    store.add_texts(
        ids=["a", "b"],
        texts=["alpha words here", "gamma words there"],
        metadatas=[{"product": "Zyxwv"}, {"product": "Other"}],
        source="doc.md",
    )
    return store


def test_tag_tokens_match_in_keyword_search_only_with_bm25(tmp_path):
    off = _tagged_pair(tmp_path, "off.duckdb", bm25=False)
    assert all(hit.text_rank is None for hit in off.query("zyxwv"))
    off.close()
    on = _tagged_pair(tmp_path, "on.duckdb", bm25=True)
    hits = on.query("zyxwv")
    assert hits[0].chunk.chunk_id == "a"
    assert hits[0].text_rank == 1
    on.close()


def test_reindexing_with_a_toggled_bm25_rebuilds_the_keyword_index(
    tmp_path, tagged_folder
):
    fields = ["product: $.product.name"]
    on = _store(tmp_path, prefix_fields=fields, bm25=True)
    index_folder(on, tagged_folder)
    assert any(hit.text_rank for hit in on.query("beacon"))
    on.close()
    off = _store(tmp_path, prefix_fields=fields, bm25=False)
    assert off.keyword_fields_changed()
    report = index_folder(off, tagged_folder)  # nothing else changed
    assert report.written == 0
    assert all(hit.text_rank is None for hit in off.query("beacon"))
    assert not off.keyword_fields_changed()
    off.close()


def test_a_reader_keeps_the_index_the_file_holds(tmp_path):
    writer = _tagged_pair(tmp_path, bm25=True)
    writer.close()
    reader = _store(tmp_path, prefix_fields=["product: $.product"], bm25=False)
    assert reader.query("zyxwv")[0].text_rank == 1  # tags still matched
    assert reader.keyword_fields_changed()  # but a writer would rebuild
    reader.close()


def test_stored_text_stays_raw_with_bm25(tmp_path):
    store = _tagged_pair(tmp_path, bm25=True)
    row = store._con.execute("SELECT text, tags FROM chunks WHERE chunk_id='a'")
    assert row.fetchone() == ("alpha words here", "product: Zyxwv")
    store.close()


def test_database_without_tags_column_is_migrated_in_place(tmp_path):
    path = str(tmp_path / "legacy.duckdb")
    embedder = resolve_embedder("hashing")
    legacy = duckdb.connect(path)
    legacy.execute(
        f"""
        CREATE TABLE chunks (
            chunk_id TEXT NOT NULL, text TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{{}}',
            etag TEXT NOT NULL DEFAULT '', stamped_at TIMESTAMP,
            embedding FLOAT[{embedder.dimensions}]
        )
        """
    )
    embedding = embedder.embed(["old words"])[0]
    legacy.execute(
        "INSERT INTO chunks (chunk_id, text, embedding) VALUES ('old', 'old words', ?)",
        [embedding],
    )
    legacy.close()
    store = VectorStore(db_path=path, backend="hashing")
    assert store.query("old words")[0].chunk.chunk_id == "old"
    row = store._con.execute("SELECT tags FROM chunks").fetchone()
    assert row == ("",)
    store.add_texts(ids=["new"], texts=["new words"], source="doc.md")
    assert store.count() == 2
    store.close()
