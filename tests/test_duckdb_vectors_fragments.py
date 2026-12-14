"""The fragment references of chunks: slugs, ordinals, parsing and lookup."""

import pytest

from duckdb_vectors.fragments import (
    fragment_of,
    nearest_slugs,
    ordinals,
    parse_fragment,
    slug_registry,
    slugify,
)
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore


@pytest.fixture
def store(tmp_path):
    store = VectorStore(db_path=str(tmp_path / "fragments.duckdb"), backend="hashing")
    yield store
    store.close()


@pytest.mark.parametrize(
    ("source", "slug"),
    [
        ("faq/billing.md", "faq-billing"),
        ("Guides/Getting Started.md", "guides-getting-started"),
        ("a  b..c.md", "a-b-c"),
        ("v1.2/guide.md", "v1-2-guide"),
        ("", "chunk"),
        ("...", "chunk"),
    ],
)
def test_slugify_folds_a_path_into_a_readable_slug(source, slug):
    assert slugify(source) == slug


def test_slug_registry_keeps_unique_slugs():
    registry = slug_registry(["a/guide.md", "b/guide.md"])
    assert registry == {"a/guide.md": "a-guide", "b/guide.md": "b-guide"}


def test_slug_registry_disambiguates_a_normalized_collision():
    registry = slug_registry(["a b.md", "a-b.md"])
    assert registry["a b.md"] != registry["a-b.md"]
    assert registry["a b.md"].startswith("a-b-")
    assert registry["a-b.md"].startswith("a-b-")


def test_slug_registry_hash_survives_a_new_unrelated_source():
    before = slug_registry(["a b.md", "a-b.md"])
    after = slug_registry(["a b.md", "a-b.md", "c.md"])
    assert {source: after[source] for source in before} == before


def test_fragment_round_trips():
    assert parse_fragment(fragment_of("faq-billing", 4)) == ("faq-billing", 4)


@pytest.mark.parametrize(
    "value", ["", "faq-billing", "faq-billing#", "#2", "faq#x", "faq#0", "faq#-1"]
)
def test_parse_fragment_rejects_a_malformed_value(value):
    with pytest.raises(ValueError):
        parse_fragment(value)


def test_nearest_slugs_puts_the_closest_first():
    assert nearest_slugs("faq-biling", ["faq-billing", "faq-limits"])[0] == (
        "faq-billing"
    )


def test_ordinals_count_chunks_not_positions():
    rows = [("a.md", "a:0"), ("a.md", "a:5"), ("b.md", "b:0")]
    assert ordinals(rows) == {"a:0": 1, "a:5": 2, "b:0": 1}


def test_search_fills_the_fragment_of_each_hit(store):
    store.put_vectors(
        [
            Chunk(chunk_id="doc.md:0", text="alpha", source="doc.md", position=0),
            Chunk(chunk_id="doc.md:5", text="beta", source="doc.md", position=5),
        ]
    )
    results = store.query("alpha", top_k=2)
    assert {result.chunk.chunk_id: result.fragment for result in results} == {
        "doc.md:0": "doc#1",
        "doc.md:5": "doc#2",
    }


def test_chunks_of_source_reads_a_document_in_fragment_order(store):
    store.put_vectors(
        [
            Chunk(
                chunk_id="manual.pdf#p3:7",
                text="late",
                source="manual.pdf",
                position=12,
            ),
            Chunk(
                chunk_id="manual.pdf#p1:0",
                text="early",
                source="manual.pdf",
                position=0,
            ),
        ]
    )
    chunks = store.chunks_of_source("manual.pdf")
    assert [chunk.chunk_id for chunk in chunks] == [
        "manual.pdf#p1:0",
        "manual.pdf#p3:7",
    ]


def test_source_slugs_is_recomputed_after_a_write(store):
    store.put_vectors([Chunk(chunk_id="a.md:0", text="a", source="a.md")])
    assert store.source_slugs() == {"a.md": "a"}
    store.put_vectors([Chunk(chunk_id="b.md:0", text="b", source="b.md")])
    assert store.source_slugs() == {"a.md": "a", "b.md": "b"}
