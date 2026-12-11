"""DuckDB loads its extensions from a bundled folder, offline (#118)."""

import re
from pathlib import Path

import duckdb
import pytest

from duckdb_vectors import extensions

SOURCES = Path(__file__).parents[1] / "src/duckdb_vectors"


@pytest.fixture(autouse=True)
def _no_bundle(monkeypatch):
    monkeypatch.setattr(extensions, "_folder", None)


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
