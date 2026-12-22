"""Start the server of an unpacked MCP bundle as Claude Desktop would, and use it.

The release workflow runs it on the unpacked Claude Desktop extension (#115):

    python -m scripts.smoke_mcp_bundle BUNDLE --documents KB --home HOME \\
        --query "ESRS alpha bravo" --expect synthetic-scanned.pdf

It reads ``BUNDLE/manifest.json``, fills ``${__dirname}``, ``${HOME}`` and
``${user_config.documents}`` in the command and its arguments, starts the
server over stdio, waits for the background indexing to end, searches, checks
that a hit comes from the expected file, calls the ``index`` tool, and prints
what it saw as JSON. ``--launcher`` replaces the command of the manifest, for a
test on a machine that cannot run the bundled program.
"""

import argparse
import asyncio
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from pydantic import BaseModel


class Smoke(BaseModel):
    """What the server answered."""

    command: list[str]
    tools: list[str]
    indexing: dict
    hits: list[str]
    reindex: dict


def fill(value: str, variables: dict[str, str]) -> str:
    """Replace each ``${name}`` of ``value`` that ``variables`` knows."""
    return re.sub(
        r"\$\{([^}]+)\}",
        lambda match: variables.get(match.group(1), match.group(0)),
        value,
    )


def server_command(
    bundle: Path, documents: Path, home: Path, launcher: str | None = None
) -> list[str]:
    """The command line that Claude Desktop would run for ``bundle``."""
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    config = manifest["server"]["mcp_config"]
    variables = {
        "__dirname": str(bundle),
        "HOME": str(home),
        "/": os.sep,
        "pathSeparator": os.sep,
        "user_config.documents": str(documents),
    }
    command = shlex.split(launcher) if launcher else [config["command"]]
    return [fill(part, variables) for part in command + config["args"]]


def _payload(result) -> object:
    if result.is_error:
        raise RuntimeError(result.content[0].text if result.content else "error")
    if result.structured_content is not None:
        content = result.structured_content
        return content.get("result", content)
    return json.loads(result.content[0].text)


async def smoke(command: list[str], query: str, timeout: float) -> Smoke:
    """Run ``command`` as an MCP server, wait for its index, search, re-index."""
    params = StdioServerParameters(
        command=command[0], args=command[1:], env=dict(os.environ)
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = sorted(tool.name for tool in (await session.list_tools()).tools)
            deadline = time.monotonic() + timeout
            while True:
                about = _payload(await session.call_tool("describe_database", {}))
                assert isinstance(about, dict)
                indexing = about["indexing"]
                if indexing["state"] != "running":
                    break
                if time.monotonic() > deadline:
                    raise TimeoutError(f"still indexing after {timeout:g}s")
                await asyncio.sleep(1)
            if indexing["state"] != "idle":
                raise RuntimeError(f"indexing {indexing['state']}: {indexing}")
            found = _payload(
                await session.call_tool("search", {"query": query, "top_k": 3})
            )
            assert isinstance(found, list)
            hits = [hit["chunk_id"] for hit in found]
            reindex = _payload(await session.call_tool("index", {}))
            assert isinstance(reindex, dict)
    return Smoke(
        command=command, tools=tools, indexing=indexing, hits=hits, reindex=reindex
    )


def _leaves(error: BaseException) -> list[BaseException]:
    """The errors inside the task groups of the MCP client, or ``error``."""
    if isinstance(error, BaseExceptionGroup):
        return [leaf for inner in error.exceptions for leaf in _leaves(inner)]
    return [error]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bundle", type=Path, help="The unpacked bundle.")
    parser.add_argument("--documents", type=Path, required=True)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--expect", required=True, help="A file the hits name.")
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--launcher", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    command = server_command(
        args.bundle.resolve(), args.documents.resolve(), args.home, args.launcher
    )
    try:
        result = asyncio.run(smoke(command, args.query, args.timeout))
    except Exception as error:  # noqa: BLE001 - report any failure of the server
        for cause in _leaves(error):
            print(f"error: {type(cause).__name__}: {cause}", file=sys.stderr)
        return 1
    print(json.dumps(result.model_dump(), indent=2))
    if not any(hit.startswith(args.expect) for hit in result.hits):
        print(f"error: no hit from {args.expect}", file=sys.stderr)
        return 1
    if "index" not in result.tools:
        print("error: the server offers no index tool", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
