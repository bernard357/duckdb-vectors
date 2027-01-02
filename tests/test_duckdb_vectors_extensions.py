"""DuckDB loads its extensions from a bundled folder, offline (#118)."""

import re
from email.message import EmailMessage
from pathlib import Path

import duckdb
import pytest

from duckdb_vectors import extensions
from duckdb_vectors.chunkers.mail import MailChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.cli import main
from duckdb_vectors.extensions import ExtensionNotAvailableError

SOURCES = Path(__file__).parents[1] / "src/duckdb_vectors"


@pytest.fixture(autouse=True)
def _no_bundle(monkeypatch):
    monkeypatch.setattr(extensions, "_folder", None)


@pytest.fixture
def no_extension(tmp_path):
    """No extension is there, and none can be installed, with no network call.

    DuckDB cannot make its folder where a file is, so it fails before a download.
    """
    taken = tmp_path / "taken"
    taken.write_text("")
    extensions.use_bundled_extensions(taken / "extensions")


def _directory(con: duckdb.DuckDBPyConnection) -> str:
    row = con.execute("SELECT current_setting('extension_directory')").fetchone()
    assert row is not None
    return str(row[0])


def test_a_plain_install_keeps_the_duckdb_default():
    assert (
        _directory(extensions.connect())
        == duckdb.connect()
        .execute("SELECT current_setting('extension_directory')")
        .fetchone()[0]
    )


def test_a_packaged_install_points_every_connection_at_its_folder(tmp_path):
    extensions.use_bundled_extensions(tmp_path)
    assert _directory(extensions.connect()) == str(tmp_path)
    database = str(tmp_path / "kb.duckdb")
    assert _directory(extensions.connect(database)) == str(tmp_path)
    assert _directory(extensions.connect(database, read_only=True)) == str(tmp_path)


def test_an_explicit_folder_still_wins(tmp_path):
    extensions.use_bundled_extensions(tmp_path / "bundled")
    con = extensions.connect(config={"extension_directory": str(tmp_path)})
    assert _directory(con) == str(tmp_path)


def test_every_extension_the_package_installs_is_bundled():
    # A new INSTALL that is not in EXTENSIONS would need the internet on a
    # machine that has none, as fts did in the Windows MSI.
    installed = set()
    for path in SOURCES.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for name, repository in re.findall(
            r'execute\("INSTALL (\w+)(?: FROM (\w+))?"\)', text
        ):
            installed.add((name, repository or "core"))
    assert installed == set(extensions.EXTENSIONS)


def test_no_module_opens_duckdb_without_the_bundled_folder():
    for path in SOURCES.rglob("*.py"):
        if path.name == "extensions.py":
            continue
        text = path.read_text(encoding="utf-8")
        assert "duckdb.connect(" not in text, f"{path.name} calls duckdb.connect"


def test_a_missing_extension_says_how_to_prepare_the_machine():
    cause = 'IO Error: Failed to download extension "markdown" at URL "http://x"'
    with pytest.raises(ExtensionNotAvailableError) as raised:
        with extensions.required("markdown"):
            raise duckdb.IOException(f"{cause}\nFor more info, visit a page")
    message = str(raised.value)
    assert "DuckDB extension 'markdown'" in message
    assert cause in message
    assert "For more info" not in message
    assert "~/.duckdb/extensions" in message
    assert "setup-air-gapped-procedure" in message


@pytest.mark.parametrize("workers", [1, 4])
def test_a_missing_extension_stops_the_walk(tmp_path, no_extension, workers):
    docs = tmp_path / "docs"
    docs.mkdir()
    for number in range(3):
        (docs / f"{number}.md").write_text("# Title\n\nA correct page.\n")
    chunker = resolve_chunker("composite")
    with pytest.raises(ExtensionNotAvailableError, match="'markdown'"):
        list(chunker.chunk_folder(docs, workers=workers))
    assert chunker.skipped == {}


def test_a_missing_extension_is_looked_for_once_per_run(
    tmp_path, no_extension, monkeypatch
):
    """Each try can wait a long time for a network that does not answer."""
    opened = []
    connect = extensions.connect
    monkeypatch.setattr(
        extensions, "connect", lambda *a, **k: opened.append(1) or connect(*a, **k)
    )
    for number in range(8):
        (tmp_path / f"{number}.md").write_text("# Title\n\nA correct page.\n")
    chunker = resolve_chunker("markdown")
    with pytest.raises(ExtensionNotAvailableError):
        list(chunker.chunk_folder(tmp_path, workers=8))
    assert len(opened) == 1
    # The next run looks again: the person may have copied the files.
    chunker.end_indexing()
    extensions.use_bundled_extensions(tmp_path / "taken" / "other")
    with pytest.raises(ExtensionNotAvailableError):
        list(chunker.chunk_folder(tmp_path, workers=1))
    assert len(opened) == 2


def test_a_missing_extension_is_not_a_damaged_mail(tmp_path, no_extension):
    message = EmailMessage()
    message["Subject"] = "Notes"
    message.set_content("See the page.")
    message.add_attachment("# Title\n\nA page.\n", subtype="markdown", filename="a.md")
    (tmp_path / "a.eml").write_bytes(message.as_bytes())
    chunker = MailChunker()
    chunker.begin_indexing()
    with pytest.raises(ExtensionNotAvailableError, match="'markdown'"):
        list(chunker.chunk_folder(tmp_path))


@pytest.mark.parametrize(
    ("page", "name"), [("page.md", "markdown"), ("page.txt", "fts")]
)
def test_index_says_that_an_extension_is_missing(
    tmp_path, no_extension, monkeypatch, capsys, page, name
):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / page).write_text("# Title\n\nA correct page.\n")
    database = str(tmp_path / "kb.duckdb")
    arguments = ["index", str(docs), "--db", database, "--backend", "hashing"]
    monkeypatch.setattr("sys.argv", ["duckdb-vectors", *arguments])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 1
    error = capsys.readouterr().err
    assert f"error: the DuckDB extension '{name}'" in error
    assert "could not be read" not in error
