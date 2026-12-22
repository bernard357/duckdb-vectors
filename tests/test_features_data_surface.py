"""Steps of the MCP data surface scenarios in ``features/`` (issue #170).

The server is built in-process over a folder indexed with the ``hashing``
embedder, and tools are called through its own ``call_tool`` API. Each user
story binds its feature file here when its tools exist.
"""

import asyncio
import json
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"


@pytest.fixture
def context(tmp_path):
    return {"tmp_path": tmp_path}


def serve(context, pages: Path) -> None:
    """Index ``pages`` and connect the agent to a server on the result."""
    settings = Settings(
        db_path=str(context["tmp_path"] / "surface.duckdb"), backend="hashing"
    )
    with VectorStore(settings=settings) as store:
        index_folder(store, pages)
    context["server"] = build_server(settings)


def call(context, tool: str, **arguments) -> None:
    """Call ``tool``; keep its answer, or its error, in the context."""
    context.pop("error", None)
    context.pop("answer", None)
    try:
        result = asyncio.run(context["server"].call_tool(tool, arguments))
    except ToolError as error:
        context["error"] = str(error)
        return
    context["answer"] = result.structured_content or json.loads(result.content[0].text)


def follow(context, tool: str, **arguments) -> list[dict]:
    """Every page of ``tool``, from the first one to the last."""
    pages, cursor = [], None
    while True:
        extra = {"cursor": cursor} if cursor else {}
        call(context, tool, **arguments, **extra)
        assert "error" not in context, context["error"]
        pages.append(context["answer"])
        cursor = context["answer"]["next_cursor"]
        if cursor is None:
            return pages
