"""Reserved metadata keys: ``document.title``, ``document.path``, ``section.headings``.

They cost nothing to produce, need no language model, and let a tag field such
as ``title: $.document.title`` project them. An index with no declared tag keeps
its etags and vectors.
"""

import json
from pathlib import Path

import pytest
from pypdf import PdfWriter

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.config import Settings
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore
from tests.test_duckdb_vectors_chunkers_pdf import _write_born_digital

TREE = Path(__file__).parent.parent / "fixtures" / "free-tags"


def _by_source(chunks):
    out: dict[str, list] = {}
    for chunk in chunks:
        out.setdefault(chunk.source, []).append(chunk)
    return out


@pytest.fixture(scope="module")
def pages():
    return _by_source(MarkdownChunker().chunk_folder(TREE))


def test_title_comes_from_the_front_matter(pages):
    chunks = pages["product/beacon/setup.md"]
    assert {c.metadata["document"]["title"] for c in chunks} == {"Beacon setup guide"}


def test_title_falls_back_to_the_first_h1(pages):
    chunks = pages["team/handbook.md"]
    assert {c.metadata["document"]["title"] for c in chunks} == {"Team handbook"}


def test_title_falls_back_to_the_file_name_without_extension(pages):
    chunks = pages["notes/untitled.md"]
    assert {c.metadata["document"]["title"] for c in chunks} == {"untitled"}


def test_path_is_relative_without_extension_with_separators(pages):
    paths = {
        source: {c.metadata["document"]["path"] for c in chunks}
        for source, chunks in pages.items()
    }
    assert paths["product/beacon/setup.md"] == {"product/beacon/setup"}
    assert paths["team/handbook.md"] == {"team/handbook"}


def test_headings_run_from_h1_down_joined_by_arrows(pages):
    headings = {
        c.metadata["section"]["headings"] for c in pages["product/beacon/setup.md"]
    }
    assert headings == {
        "Setup of Beacon",
        "Setup of Beacon > Prerequisites",
        "Setup of Beacon > Prerequisites > Network",
        "Setup of Beacon > Upgrade",
    }


def test_headings_keep_the_text_of_an_ancestor_with_no_body():
    text = "# Top\n## Middle\n### Leaf\n\nLeaf body.\n"
    chunks = MarkdownChunker().chunk(text, "page.md")
    assert [c.metadata["section"]["headings"] for c in chunks] == [
        "Top > Middle > Leaf"
    ]


def test_reserved_keys_keep_the_other_keys_of_a_page_mapping():
    text = "---\ndocument:\n  owner: ops\n---\n# Page\n\nBody text.\n"
    chunk = MarkdownChunker().chunk(text, "page.md")[0]
    assert chunk.metadata["document"] == {"owner": "ops", "title": "Page"}


def test_a_reserved_key_replaces_a_page_value_that_is_not_a_mapping():
    text = "---\ndocument: draft\n---\n# Page\n\nBody text.\n"
    chunk = MarkdownChunker().chunk(text, "page.md")[0]
    assert chunk.metadata["document"] == {"title": "Page"}


def test_pdf_title_comes_from_the_document_information(tmp_path):
    path = _write_born_digital(tmp_path / "plain-name.pdf", ["Some page text here."])
    writer = PdfWriter(clone_from=str(path))
    writer.add_metadata({"/Title": "Annual report"})
    with open(path, "wb") as handle:
        writer.write(handle)
    chunks = list(PdfChunker().chunk_folder(tmp_path))
    assert {c.metadata["document"]["title"] for c in chunks} == {"Annual report"}
    assert {c.metadata["document"]["path"] for c in chunks} == {"plain-name"}


def test_pdf_title_falls_back_to_the_file_name(tmp_path):
    _write_born_digital(tmp_path / "report-2024.pdf", ["Some page text here."])
    chunks = list(PdfChunker().chunk_folder(tmp_path))
    assert {c.metadata["document"]["title"] for c in chunks} == {"report-2024"}


def test_a_tag_field_projects_the_reserved_keys(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "i.duckdb"),
        backend="hashing",
        tag_fields=["title: $.document.title", "where: $.section.headings"],
    )
    store = VectorStore(settings=settings)
    index_folder(store, TREE, recursive=True)
    rows = store._con.execute(
        "SELECT tags FROM chunks WHERE source = 'team/handbook.md' ORDER BY position"
    ).fetchall()
    store.close()
    assert rows[0][0] == "title: Team handbook\nwhere: Team handbook"
    assert "where: Team handbook > On call" in rows[1][0]


def test_an_index_with_no_declared_tag_embeds_the_raw_text(tmp_path):
    store = VectorStore(db_path=str(tmp_path / "i.duckdb"), backend="hashing")
    index_folder(store, TREE, recursive=True)
    rows = store._con.execute(
        "SELECT etag, text, tags, metadata FROM chunks"
    ).fetchall()
    model, dimension = store.embedder.model_identifier, store._dimensions
    store.close()
    assert rows
    for etag, text, tags, metadata in rows:
        assert etag == compute_etag(text, model, dimension)
        assert not tags
        assert "title" in json.loads(metadata)["document"]
