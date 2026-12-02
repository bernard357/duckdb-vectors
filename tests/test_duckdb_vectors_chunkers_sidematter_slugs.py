"""Sidematter section keys must resolve to the slugs the chunker produces."""

import shutil
from pathlib import Path

import pytest

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore

FIXTURES = Path(__file__).parent / "fixtures" / "sidematter"
PAGE = FIXTURES / "slug-variants.md"

PATHS = [
    "slug-variants/how-are-skills-loaded-skills/skill.md-only",
    "slug-variants/duckdbs3-design",
    "slug-variants/destroyretain",
    "slug-variants/destroyretain/settings.yaml",
    "slug-variants/gone-section",
]


def _chunk_page():
    chunker = MarkdownChunker()
    try:
        return list(chunker.chunk_file(PAGE))
    finally:
        chunker.end_indexing()


@pytest.mark.parametrize(
    ("producer", "chunker"),
    [
        ("skill-md-only", "skill.md-only"),
        ("duckdb-s3", "duckdbs3"),
        ("destroy-retain", "destroyretain"),
        ("settings-yaml", "settings.yaml"),
        ("n-3-reproducibility", "n3-reproducibility"),
    ],
)
def test_normalize_slug_treats_punctuation_variants_as_equal(producer, chunker):
    from duckdb_vectors.chunkers.sidematter import normalize_slug

    assert normalize_slug(producer) == normalize_slug(chunker)


def test_resolve_sections_maps_dashed_keys_to_chunk_slugs():
    from duckdb_vectors.chunkers.sidematter import resolve_sections

    entries = {
        "slug-variants/duckdb-s3-design": {"context": "s3"},
        "slug-variants/destroy-retain/settings-yaml": {"context": "yaml"},
    }
    resolved, unknown = resolve_sections(entries, PATHS)
    assert resolved == {
        "slug-variants/duckdbs3-design": {"context": "s3"},
        "slug-variants/destroyretain/settings.yaml": {"context": "yaml"},
    }
    assert unknown == []


def test_resolve_sections_reports_only_keys_with_no_match():
    from duckdb_vectors.chunkers.sidematter import resolve_sections

    entries = {
        "slug-variants/gone-section-renamed": {"context": "stale"},
        "slug-variants/another-missing": {"context": "stale"},
        "slug-variants/duckdb-s3-design": {"context": "good"},
    }
    _, unknown = resolve_sections(entries, PATHS)
    assert unknown == [
        "slug-variants/another-missing",
        "slug-variants/gone-section-renamed",
    ]


def test_sidematter_section_tag_reaches_the_dotted_heading():
    chunks = _chunk_page()
    by_path = {c.metadata["section_path"]: c.metadata for c in chunks}
    assert (
        by_path["slug-variants/how-are-skills-loaded-skills/skill.md-only"][
            "retrieval"
        ]["context"]
        == "Qzxwv context for SKILL.md and progressive loading."
    )
    assert by_path["slug-variants/duckdbs3-design"]["retrieval"]["context"] == (
        "Context for the DuckDB and S3 design."
    )
    assert by_path["slug-variants/destroyretain"]["retrieval"]["context"] == (
        "Context for the destroy or retain policy."
    )
    assert (
        by_path["slug-variants/destroyretain/settings.yaml"]["retrieval"]["context"]
        == "Context for the settings.yaml file."
    )
    assert all("sections" not in c.metadata for c in chunks)


def test_stale_section_keys_produce_one_aggregated_warning(caplog):
    _chunk_page()
    warnings = [
        record.getMessage()
        for record in caplog.records
        if "match no section" in record.getMessage()
    ]
    assert len(warnings) == 1
    assert "2 sections entries match no section" in warnings[0]
    assert "slug-variants/gone-section-renamed" in warnings[0]
    assert "slug-variants/another-missing" in warnings[0]


def test_normalized_section_tag_is_embedded_and_matched_by_keyword_search(tmp_path):
    folder = tmp_path / "kb"
    folder.mkdir()
    shutil.copy(PAGE, folder / PAGE.name)
    shutil.copy(
        PAGE.with_name(PAGE.name + ".sidematter.yaml"),
        folder / (PAGE.name + ".sidematter.yaml"),
    )
    store = VectorStore(
        settings=Settings(
            db_path=str(tmp_path / "idx.duckdb"),
            backend="hashing",
            tag_fields=["context: $.retrieval.context"],
            tag_bm25=True,
        )
    )
    try:
        index_folder(store, folder)
        chunks = store.list_vectors()
        skill = next(
            c for c in chunks if c.metadata["section_path"].endswith("skill.md-only")
        )
        assert skill.metadata["retrieval"]["context"].startswith("Qzxwv")
        tags = store._con.execute(
            "SELECT tags FROM chunks WHERE chunk_id = ?", [skill.chunk_id]
        ).fetchone()[0]
        assert "Qzxwv" in tags
        assert store.query("Qzxwv")[0].chunk.chunk_id == skill.chunk_id
    finally:
        store.close()
