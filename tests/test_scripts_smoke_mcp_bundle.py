"""The smoke test starts a bundle's server as Claude Desktop would (#115)."""

import json
import shlex
import shutil
import sys
from pathlib import Path

import pytest

from scripts.smoke_mcp_bundle import fill, main, server_command

MANIFEST = Path(__file__).parents[1] / "src/windows_installer/mcpb/manifest.json"


@pytest.fixture
def bundle(tmp_path):
    folder = tmp_path / "bundle"
    folder.mkdir()
    shutil.copy2(MANIFEST, folder / "manifest.json")
    return folder


def test_known_variables_are_filled_and_others_kept():
    filled = fill("${HOME}/a/${user_config.x}/${OTHER}", {"HOME": "/h"})
    assert filled == "/h/a/${user_config.x}/${OTHER}"


def test_the_command_is_the_manifest_one_filled(bundle, tmp_path):
    command = server_command(bundle, tmp_path / "kb", tmp_path / "home")
    assert command[0] == f"{bundle}/server/duckdb-vectors.exe"
    assert command[1:4] == ["mcp", "--index", str(tmp_path / "kb")]
    database = command[command.index("--database") + 1]
    assert database.startswith(str(tmp_path / "home"))
    assert "${" not in " ".join(command)


def test_a_launcher_replaces_the_program_only(bundle, tmp_path):
    command = server_command(bundle, tmp_path, tmp_path, launcher="python -m x")
    assert command[:4] == ["python", "-m", "x", "mcp"]


def test_the_server_indexes_searches_and_reindexes(
    bundle, tmp_path, monkeypatch, capsys
):
    kb = tmp_path / "kb" / "nested"
    kb.mkdir(parents=True)
    (kb / "alpha.md").write_text("# Alpha\n\nThe zebra crossing policy.\n")
    (kb.parent / "beta.md").write_text("# Beta\n\nA lazy dog sleeps.\n")
    monkeypatch.setenv("DUCKDB_VECTORS_EMBEDDINGS", "hashing")
    launcher = shlex.join(
        [sys.executable, "-c", "from duckdb_vectors.cli import main; main()"]
    )
    home = tmp_path / "home"
    code = main(
        [
            str(bundle),
            "--documents",
            str(tmp_path / "kb"),
            "--home",
            str(home),
            "--query",
            "zebra crossing",
            "--expect",
            "nested/alpha.md",
            "--timeout",
            "60",
            "--launcher",
            launcher,
        ]
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    seen = json.loads(out.out)
    assert seen["tools"] == [
        "cluster",
        "clusters",
        "count",
        "count_documents",
        "describe_attributes",
        "describe_database",
        "describe_documents",
        "documents",
        "find",
        "get",
        "index",
        "list_chunks",
        "list_concepts",
        "list_documents",
        "list_values",
        "read_document",
        "report",
        "schema",
        "search",
        "stat",
        "vocabulary",
    ]
    assert seen["indexing"]["state"] == "idle"
    assert list(home.rglob("*.duckdb"))
