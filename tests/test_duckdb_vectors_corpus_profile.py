"""The shape of a corpus, the same on the three surfaces (issue #190)."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors import (
    CatalogError,
    Settings,
    VectorStore,
    build_server,
    index_folder,
    profile_corpus,
)
from duckdb_vectors.cli import app

PAGES = Path(__file__).resolve().parent.parent / "fixtures" / "cycle" / "pages"


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "pages"
    shutil.copytree(PAGES, folder)
    return folder


def profile_of(settings, pages):
    with VectorStore(settings=settings) as store:
        index_folder(store, pages)
        return profile_corpus(store)


@pytest.mark.requirement("190-managed-documentation", "FR-016")
def test_the_known_defects_are_in_the_profile(settings, pages):
    shape = profile_of(settings, pages)
    found = {item.format: (item.documents, item.bytes) for item in shape.formats}
    sizes = {
        suffix: sum(path.stat().st_size for path in pages.glob(f"[!.]*{suffix}"))
        for suffix in (".md", ".docx")
    }
    assert found == {".md": (6, sizes[".md"]), ".docx": (1, sizes[".docx"])}
    assert [item.documents for item in shape.copies] == [["travel.docx", "travel.md"]]
    assert shape.without_heading == ["no-heading.md"]
    assert (shape.copies_total, shape.without_heading_total) == (1, 1)


@pytest.mark.requirement("190-managed-documentation", "FR-016")
def test_copies_have_the_same_text_or_an_origin(settings, tmp_path):
    folder = tmp_path / "own"
    (folder / "in").mkdir(parents=True)
    (folder / "a.md").write_text("# A\n\nOne  rule.\n")
    (folder / "in" / "b.md").write_text("# B\n\nOne rule.\n")
    (folder / "sheet.md").write_text(
        "---\norigin:\n  path: ../sources/in/figures.xlsx\n---\n# Sheet\n\nTotals.\n"
    )
    shutil.copy(PAGES.parents[1] / "office" / "sample.xlsx", folder / "in/figures.xlsx")
    shutil.copy(PAGES / "travel.docx", folder / "report.docx")
    shape = profile_of(settings, folder)
    assert [(item.documents, item.reason) for item in shape.copies] == [
        (["a.md", "in/b.md"], "same text"),
        (["in/figures.xlsx", "sheet.md"], "transcoded page"),
    ]


@pytest.mark.requirement("190-managed-documentation", "FR-017")
def test_the_three_surfaces_agree(settings, pages):
    expected = profile_of(settings, pages).model_dump()
    given = ["--database", settings.db_path, "--embeddings", "hashing"]
    shown = CliRunner().invoke(
        app, ["explore", "--profile", "--output", "json", *given]
    )
    assert json.loads(shown.stdout) == expected
    server = build_server(settings)
    answer = asyncio.run(server.call_tool("describe_database", {}))
    assert answer.structured_content["profile"] == expected


@pytest.mark.requirement("190-managed-documentation", "FR-017")
def test_the_clusters_stay_and_the_profile_follows_in_one_line(settings, pages):
    profile_of(settings, pages)
    given = ["--database", settings.db_path, "--embeddings", "hashing"]

    def explore(*args):
        result = CliRunner().invoke(app, ["explore", *args, *given])
        return result.exit_code, result.stdout

    _, text = explore("--dry-run")
    assert "1 copy; 1 page with no heading" in text
    assert "profile" not in json.loads(explore("--dry-run", "--output", "json")[1])
    assert "travel.docx = travel.md (same text)" in explore("--profile")[1]
    assert explore("--profile", "--groups", "3")[0] == 2


def test_an_empty_index_is_refused(settings):
    with VectorStore(settings=settings) as store, pytest.raises(CatalogError):
        profile_corpus(store)
