"""Check the CLI, Python SDK and MCP references against the software.

Each reference page declares its surface in a fixed shape: the CLI page gives
one ``### <command>`` section per command under ``## Commands``, the SDK page
lists every export in the table under ``## The package exports``, and the MCP
page lists every tool in the table before its first H2 and in its ``## The
shape of a `<tool>` result`` sections. The check reads the capabilities from
the code -- the Typer app, ``__all__`` and ``build_server`` -- and reports a
capability that the page never declares, a declared name that the code no
longer has, and a name declared twice.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

PAGES = {
    "cli": "cli-reference",
    "sdk": "python-api-reference",
    "mcp": "mcp-reference",
}
EXPORTS_SECTION = "The package exports"
COMMANDS_SECTION = "Commands"
HEADING = re.compile(r"^### (\S+)\s*$", re.MULTILINE)
ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|", re.MULTILINE)
SHAPE = re.compile(r"^## The shape of an? `([^`]+)` result\s*$", re.MULTILINE)
MESSAGES = {
    "missing": "missing capability",
    "stale": "stale name",
    "duplicate": "duplicated section",
}


class SurfaceProblem(BaseModel):
    """One gap between a reference page and the capabilities of its surface."""

    kind: Literal["missing", "stale", "duplicate"]
    name: str
    count: int = 1


def section(body: str, title: str) -> str:
    """Return the body of one H2 section, up to the next H2."""
    match = re.search(rf"^## {re.escape(title)}\s*$", body, re.MULTILINE)
    if match is None:
        return ""
    rest = body[match.end() :]
    following = re.search(r"^## ", rest, re.MULTILINE)
    return rest if following is None else rest[: following.start()]


def cli_commands() -> list[str]:
    """Return the commands that the Typer app registers."""
    from typer.main import get_command

    from duckdb_vectors.cli import app

    return sorted(get_command(app).commands)


def sdk_exports() -> list[str]:
    """Return the names that the package exports."""
    import duckdb_vectors

    return sorted(duckdb_vectors.__all__)


def mcp_tools() -> list[str]:
    """Return the MCP tools, including the conditional ``index`` tool."""
    from duckdb_vectors.config import Settings
    from duckdb_vectors.mcp_server import build_server

    with tempfile.TemporaryDirectory() as folder:
        db_path = str(Path(folder) / "vectors.duckdb")
        server = build_server(
            Settings(db_path=db_path, backend="hashing"), pages=folder
        )
        return sorted(tool.name for tool in asyncio.run(server.list_tools()))


CAPABILITIES = {"cli": cli_commands, "sdk": sdk_exports, "mcp": mcp_tools}


def declared(surface: str, body: str) -> list[tuple[str, str]]:
    """Return the (spot, name) pairs the page declares, in order and with repeats.

    A tool appears once in the MCP table and once in its shape section, which is
    not a repeat: duplicates are counted inside one spot.
    """
    if surface == "cli":
        section_body = section(body, COMMANDS_SECTION)
        return [("commands", name) for name in HEADING.findall(section_body)]
    if surface == "sdk":
        section_body = section(body, EXPORTS_SECTION)
        return [("exports", name) for name in ROW.findall(section_body)]
    intro = body.split("\n## ", 1)[0]
    return [("table", name) for name in ROW.findall(intro)] + [
        ("shape", name) for name in SHAPE.findall(body)
    ]


def page_problems(
    surface: str, body: str, capabilities: list[str]
) -> list[SurfaceProblem]:
    """Return the problems of one reference page against its capabilities."""
    known = set(capabilities)
    names = declared(surface, body)
    flat = [name for _, name in names]
    problems = [
        SurfaceProblem(kind="missing", name=name)
        for name in capabilities
        if name not in flat
    ]
    counts: dict[tuple[str, str], int] = {}
    for spot, name in names:
        if name not in known:
            problems.append(SurfaceProblem(kind="stale", name=name))
        else:
            counts[spot, name] = counts.get((spot, name), 0) + 1
    problems.extend(
        SurfaceProblem(kind="duplicate", name=name, count=count)
        for (_, name), count in counts.items()
        if count > 1
    )
    return problems


def check_page(surface: str, body: str, capabilities: list[str]) -> list[str]:
    """Return one message per problem of one reference page."""
    page = f"{PAGES[surface]}.md"
    return [
        f"{page}: {MESSAGES[problem.kind]} {problem.name}"
        for problem in page_problems(surface, body, capabilities)
    ]


def check_all(root: Path | None = None) -> list[str]:
    """Return one message per problem found under ``root``."""
    # Imported here so that converge can import this module as scripts.*.
    from docs_site import DEFAULT_ROOT, read_pages

    pages = read_pages(root or DEFAULT_ROOT)
    problems = []
    for surface, capabilities in CAPABILITIES.items():
        body = pages[PAGES[surface]].body
        problems.extend(check_page(surface, body, capabilities()))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Print the problems; return 1 when there is any."""
    from docs_site import DEFAULT_ROOT

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    problems = check_all(args.root)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
