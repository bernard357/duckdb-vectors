"""Steps of the document clustering scenarios in ``features/`` (issue #159).

Each scenario drives the MCP server in-process, through ``call_tool``, on a
``hashing`` embedder indexed from ``fixtures/clusters/pages``: offline and
deterministic. The background ``index`` tool is followed through
``describe_database``.
"""

import asyncio
import json
import time
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.mcp_server import build_server

ROOT = Path(__file__).resolve().parent.parent

scenarios(str(ROOT / "features" / "document-clustering.feature"))


@pytest.fixture
def world(tmp_path):
    """The database of one scenario and the folder it serves."""
    return {
        "db": str(tmp_path / "clusters.duckdb"),
        "pages": str(ROOT / "fixtures" / "clusters" / "pages"),
    }


def _call(server, tool: str, arguments: dict | None = None) -> dict:
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


def _tools(server) -> set[str]:
    return {tool.name for tool in asyncio.run(server.list_tools())}


@given("an MCP server on a knowledge base", target_fixture="server")
def server_without_folder(world):
    return build_server(Settings(db_path=world["db"], backend="hashing"))


@given(
    parsers.parse('an MCP server on a knowledge base indexed from "{folder}"'),
    target_fixture="server",
)
def server_with_folder(world, folder):
    return build_server(
        Settings(db_path=world["db"], backend="hashing"),
        index_folder=str(ROOT / folder),
        foreground=True,
    )


@then(parsers.parse('the tool "{name}" is registered'))
def tool_registered(server, name):
    assert name in _tools(server)


@then(parsers.parse('the tool "{name}" is not registered'))
def tool_absent(server, name):
    assert name not in _tools(server)


@when(parsers.parse("the agent clusters with a minimum size of {size:d}"))
def cluster_with_min_size(server, size):
    _call(server, "cluster", {"min_size": size})


@when(
    parsers.parse(
        "the agent clusters with a threshold of {threshold:f} "
        "and a minimum size of {size:d}"
    )
)
def cluster_with_threshold(server, threshold, size):
    _call(server, "cluster", {"threshold": threshold, "min_size": size})


@when("the agent indexes the served folder")
def index_served_folder(server):
    asyncio.run(server.call_tool("index", {}))
    deadline = time.monotonic() + 30
    while _call(server, "describe_database")["indexing"]["state"] == "running":
        assert time.monotonic() < deadline
        time.sleep(0.02)


@then(parsers.parse('clusters reports state "{state}"'))
def clusters_reports_state(server, state):
    assert _call(server, "clusters")["state"] == state


@then(parsers.parse("the parameters record a minimum size of {size:d}"))
def parameters_record_min_size(server, size):
    assert _call(server, "clusters")["parameters"]["min_size"] == size


@then(parsers.parse("the parameters record a threshold of {threshold:f}"))
def parameters_record_threshold(server, threshold):
    assert _call(server, "clusters")["parameters"]["threshold"] == threshold


@then(parsers.parse('the group "{name}" is pinned'))
def group_is_pinned(server, name):
    groups = _call(server, "clusters")["clusters"]
    assert next(group for group in groups if group["id"] == name)["pinned"] is True


@then("no other group is listed")
def no_other_group(server):
    assert len(_call(server, "clusters")["clusters"]) == 1


@when("the agent reads the first group")
def read_first_group(world, server):
    first = _call(server, "clusters")["clusters"][0]
    world["group"] = _call(server, "clusters", {"cluster": first["id"]})["clusters"][0]


@then("the group carries its medoid")
def group_carries_medoid(world):
    assert world["group"]["medoid"]


@then("the group carries its sorted members")
def group_carries_members(world):
    members = world["group"]["members"]
    assert members
    assert members == sorted(members)
