"""The Claude Desktop bundle runs the frozen command with valid arguments (#115).

The manifest is data that only Claude Desktop reads: these checks make a renamed
flag or tool fail here rather than in the installed bundle.
"""

import asyncio
import json
import re
from pathlib import Path

import pytest
import typer

from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.mcp_server import build_server

MANIFEST = Path(__file__).parents[1] / "src/windows_installer/mcpb/manifest.json"
SYSTEM_VARIABLES = {"__dirname", "HOME", "DESKTOP", "DOCUMENTS", "DOWNLOADS", "/"}


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _mcp_options() -> set[str]:
    group = typer.main.get_command(app)
    command = group.commands["mcp"]  # type: ignore[attr-defined]
    return {
        name
        for param in command.params
        for name in [*param.opts, *param.secondary_opts]
    }


def test_the_server_is_the_frozen_windows_binary(manifest):
    assert manifest["manifest_version"] == "0.3"
    assert manifest["compatibility"]["platforms"] == ["win32"]
    server = manifest["server"]
    assert server["type"] == "binary"
    assert server["entry_point"] == "server/duckdb-vectors.exe"
    assert server["mcp_config"]["command"] == "${__dirname}/server/duckdb-vectors.exe"


def test_the_arguments_are_options_of_the_mcp_command(manifest):
    args = manifest["server"]["mcp_config"]["args"]
    assert args[0] == "mcp"
    options = _mcp_options()
    flags = [arg for arg in args if arg.startswith("--")]
    assert flags
    assert set(flags) <= options


def test_the_folder_is_indexed_recursively_into_a_profile_database(manifest):
    args = manifest["server"]["mcp_config"]["args"]
    assert args[args.index("--index") + 1] == "${user_config.documents}"
    assert "--recursive" in args
    database = args[args.index("--database") + 1]
    assert database.startswith("${HOME}/")
    assert database.endswith(".duckdb")


def test_every_variable_is_known_or_declared(manifest):
    text = json.dumps(manifest["server"]["mcp_config"])
    declared = {f"user_config.{key}" for key in manifest.get("user_config", {})}
    used = set(re.findall(r"\$\{([^}]+)\}", text))
    assert used <= SYSTEM_VARIABLES | declared


def test_the_documents_folder_is_a_required_directory(manifest):
    documents = manifest["user_config"]["documents"]
    assert documents["type"] == "directory"
    assert documents["required"] is True
    assert not documents.get("multiple", False)


def test_the_bundled_models_need_no_environment(manifest):
    # The frozen entry point already defaults to its models and offline mode.
    assert not manifest["server"]["mcp_config"].get("env")


def test_the_declared_tools_are_those_of_the_server(manifest, tmp_path):
    server = build_server(
        Settings(db_path=str(tmp_path / "x.duckdb"), backend="hashing"),
        pages=str(tmp_path),
    )
    served = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {tool["name"] for tool in manifest["tools"]} == served


def test_the_required_metadata_is_there(manifest):
    for key in ("name", "display_name", "version", "description", "license"):
        assert manifest[key]
    assert manifest["author"]["name"]
    assert manifest["icon"] == "icon.png"
