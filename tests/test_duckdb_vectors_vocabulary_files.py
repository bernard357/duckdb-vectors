"""The vocabulary dot files stay out of the index, the page lists and the site.

``.skos.ttl``, ``.skos.yaml`` and ``.topics.yaml`` live at the root of the
pages, next to what they describe. None of them is a page: no chunker indexes
it, no annotation pass lists it, the documentation site does not count it, and
the Markdown lint does not read it. The test names each file, so a new reader
of the folder cannot quietly start to pick one up.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from duckdb_vectors.annotation.documents import documents, pages
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.store import VectorStore

ROOT = Path(__file__).resolve().parent.parent
DOCUMENTATION = ROOT / "documentation"
DOT_FILES = (".skos.ttl", ".skos.yaml", ".topics.yaml")

sys.path.insert(0, str(ROOT / "scripts"))

import docs_site  # noqa: E402
import docs_structure_check  # noqa: E402


@pytest.fixture
def folder(tmp_path):
    """One page, and the three vocabulary files of the documentation."""
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "page.md").write_text("# Page\n\nRetrieval of a passage.\n")
    for name in DOT_FILES:
        shutil.copy(DOCUMENTATION / name, folder / name)
    return folder


@pytest.mark.parametrize("name", DOT_FILES)
def test_the_documentation_holds_each_vocabulary_file(name):
    assert (DOCUMENTATION / name).is_file()


def test_no_vocabulary_file_is_indexed(folder, tmp_path):
    store = VectorStore(db_path=str(tmp_path / "kb.duckdb"), backend="hashing")
    report = index_folder(store, folder)
    sources = {local_path(chunk.locator) for chunk in store.list_vectors()}
    store.close()
    assert report.files == 1
    assert not any(Path(source).name in DOT_FILES for source in sources)


def test_no_vocabulary_file_is_listed_as_a_page(folder):
    names = {path.name for path in [*pages(folder), *documents(folder)]}
    assert names == {"page.md"}


def test_no_vocabulary_file_is_a_page_of_the_site():
    stems = set(docs_site.read_pages(DOCUMENTATION))
    labels = docs_site.sidebar_stems(docs_site.read_sidebar(DOCUMENTATION))
    for name in DOT_FILES:
        assert name not in stems and Path(name).stem not in stems
        assert name not in labels and Path(name).stem not in labels
    assert docs_structure_check.check_structure(DOCUMENTATION) == []


def test_no_vocabulary_file_is_linted_as_markdown():
    listed = subprocess.run(
        ["make", "-s", "--no-print-directory", "print-markdown-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert any(path.startswith("documentation/") for path in listed)
    for name in DOT_FILES:
        assert not any(Path(path).name == name for path in listed)
