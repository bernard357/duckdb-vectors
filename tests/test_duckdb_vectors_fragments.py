"""The fragment references of chunks: slugs, ordinals, parsing and lookup."""

from pathlib import Path

import pytest

from duckdb_vectors.fragments import (
    fragment_of,
    nearest_slugs,
    ordinals,
    parse_fragment,
    resolve_reference,
    slug_registry,
    slugify,
    start_lines,
)
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

FRAGMENTS = Path(__file__).parent / "fixtures" / "fragments"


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
            Chunk(
                chunk_id="doc.md:0", text="alpha", locator="file://doc.md", position=0
            ),
            Chunk(
                chunk_id="doc.md:5", text="beta", locator="file://doc.md", position=5
            ),
        ]
    )
    results = store.query("alpha", top_k=2)
    assert {result.chunk.chunk_id: result.fragment for result in results} == {
        "doc.md:0": "doc#1",
        "doc.md:5": "doc#2",
    }


def test_chunks_of_locator_reads_a_document_in_fragment_order(store):
    store.put_vectors(
        [
            Chunk(
                chunk_id="manual.pdf#p3:7",
                text="late",
                locator="file://manual.pdf",
                position=12,
            ),
            Chunk(
                chunk_id="manual.pdf#p1:0",
                text="early",
                locator="file://manual.pdf",
                position=0,
            ),
        ]
    )
    chunks = store.chunks_of_locator("file://manual.pdf")
    assert [chunk.chunk_id for chunk in chunks] == [
        "manual.pdf#p1:0",
        "manual.pdf#p3:7",
    ]


def test_an_indexed_folder_gives_each_document_a_distinct_slug(tmp_path):
    store = VectorStore(db_path=str(tmp_path / "folder.duckdb"), backend="hashing")
    try:
        index_folder(store, FRAGMENTS, recursive=True)
        embedding = store.embedder.embed(["document"])[0]
        results = store.query_vectors(embedding, top_k=20)
    finally:
        store.close()
    by_source: dict[str, set[str]] = {}
    for result in results:
        by_source.setdefault(local_path(result.chunk.locator), set()).add(
            result.fragment
        )
    # Same stem, different folders: the path keeps them apart.
    assert {f.split("#")[0] for f in by_source["a/guide.md"]} == {"a-guide"}
    assert {f.split("#")[0] for f in by_source["b/guide.md"]} == {"b-guide"}
    # Same slug after normalization: a source hash keeps them apart.
    spaced = {f.split("#")[0] for f in by_source["a b.md"]}
    dashed = {f.split("#")[0] for f in by_source["a-b.md"]}
    assert len(spaced) == len(dashed) == 1
    assert spaced != dashed
    assert spaced.pop().startswith("a-b-")


def test_locator_slugs_is_recomputed_after_a_write(store):
    store.put_vectors([Chunk(chunk_id="a.md:0", text="a", locator="file://a.md")])
    assert store.locator_slugs() == {"file://a.md": "a"}
    store.put_vectors([Chunk(chunk_id="b.md:0", text="b", locator="file://b.md")])
    assert store.locator_slugs() == {"file://a.md": "a", "file://b.md": "b"}


@pytest.mark.parametrize(
    ("text", "passages", "expected"),
    [
        # Wrapped lines, a link and emphasis that the passage lost.
        (
            "one two\nthree\nsee [the page](a.md) **now** then\n",
            ["one two three", "see the page now then"],
            [1, 3],
        ),
        # The same words twice: each passage takes the next place.
        (
            "same words here\n\nother\n\nsame words here\n",
            ["same words here", "other", "same words here"],
            [1, 3, 5],
        ),
        # Passages that overlap.
        ("a b c\nd e f\ng h i\n", ["a b c d e f", "d e f g h i"], [1, 2]),
        # A start that also occurs inside the passage before.
        (
            "intro\nto run it type x\nmiddle\nto run it type y\n",
            ["intro to run it type x middle", "to run it type y"],
            [1, 4],
        ),
        # Bold with underscores, after a line that ends with the same word.
        (
            "x y the\n\n__The ones that restore__ it\n",
            ["x y the", "The ones that restore it"],
            [1, 3],
        ),
        # Nothing to find: the place of the passage before.
        (
            "alpha beta\ngamma delta\n",
            ["alpha beta", "gamma delta", "unknown text"],
            [1, 2, 2],
        ),
        ("alpha\n", ["", "alpha"], [1, 1]),
    ],
)
def test_passages_are_located_by_their_words(text, passages, expected):
    assert start_lines(text, passages) == expected


def test_a_chunk_id_below_zero_names_the_text_before_the_first_heading():
    known = ["file://guide.md"]
    found = resolve_reference("guide.md:-1", known, slug_registry(known))
    assert (found.locator, found.chunk_id) == ("file://guide.md", "guide.md:-1")
