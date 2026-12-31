"""Shared fixtures."""

import os
import shutil
from pathlib import Path

# Plain CLI output in tests: Typer forces a colour terminal when GITHUB_ACTIONS
# is set, and its escape codes split the option names that tests look for. It
# reads the variable once, at import, so it is set before anything imports Typer.
os.environ["_TYPER_FORCE_DISABLE_TERMINAL"] = "1"

import pytest

from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore


def _forget_settings(monkeypatch):
    for name in list(os.environ):
        if name.startswith("DUCKDB_VECTORS_"):
            monkeypatch.delenv(name)


@pytest.fixture(scope="session", autouse=True)
def _isolated_session():
    """The same for the fixtures that the tests of a module share.

    They are made before the fixtures of a test, so their index would go to the
    database that ``make`` exports.
    """
    with pytest.MonkeyPatch.context() as monkeypatch:
        _forget_settings(monkeypatch)
        yield


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch):
    """No ``DUCKDB_VECTORS_*`` variable of the shell or of ``make`` leaks into a test.

    A variable outranks a manifest, so one that ``make`` exports by default would
    hide the manifest that a test writes.
    """
    _forget_settings(monkeypatch)


TAGGED = Path(__file__).parent.parent / "fixtures" / "tagged"
TAGGED_PDF = Path(__file__).parent.parent / "fixtures" / "tagged-pdf"

PRODUCT_TAGS = ["product: $.product.name"]


@pytest.fixture
def tagged_folder() -> Path:
    """The Markdown corpus with nested frontmatter, arrays, dates, a constant
    tag (``kind``), an identifier-like tag (``doc_id``) and a sparse tag
    (``owner``)."""
    return TAGGED


@pytest.fixture
def tagged_store(tmp_path, tagged_folder):
    """A hashing-embedder store holding the tagged corpus, indexed with tags."""
    settings = Settings(
        db_path=str(tmp_path / "tagged.duckdb"),
        backend="hashing",
        prefix_fields=[*PRODUCT_TAGS, "audience: $.audience[*]"],
    )
    store = VectorStore(settings=settings)
    index_folder(store, tagged_folder)
    yield store
    store.close()


@pytest.fixture
def kb(tmp_path) -> Path:
    """A writable copy of the tagged corpus, for the curation scripts to edit."""
    folder = tmp_path / "kb"
    shutil.copytree(TAGGED, folder)
    return folder


@pytest.fixture
def kb_pdf(tmp_path) -> Path:
    """A writable copy of the small PDF corpus, for the curation scripts to edit."""
    folder = tmp_path / "kb-pdf"
    shutil.copytree(TAGGED_PDF, folder)
    return folder


SKOS = Path(__file__).parent.parent / "fixtures" / "skos"
SKOS_EXPECTED = Path(__file__).parent.parent / "fixtures" / "skos-expected"


@pytest.fixture
def skos_kb(tmp_path) -> Path:
    """A copy of the SKOS fixture knowledge base: scheme, policy, manifest,
    scenarios and five pages, without the invalid schemes."""
    folder = tmp_path / "skos"
    shutil.copytree(SKOS, folder, ignore=shutil.ignore_patterns("invalid"))
    return folder


TOPICS_PAGES = Path(__file__).parent.parent / "fixtures" / "topics" / "pages"


@pytest.fixture
def topics_settings(tmp_path) -> Settings:
    """Settings of a hashing-embedder database holding the pages of
    ``fixtures/topics``: two documents, of which ``billing.md`` carries the
    topic ``Invoicing`` in its front matter. The store is closed, so a test
    can open the file in any mode."""
    settings = Settings(db_path=str(tmp_path / "topics.duckdb"), backend="hashing")
    store = VectorStore(settings=settings)
    try:
        index_folder(store, TOPICS_PAGES)
    finally:
        store.close()
    return settings
