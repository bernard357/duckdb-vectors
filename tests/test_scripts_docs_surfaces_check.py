"""The surface reference check: the CLI, SDK and MCP pages against the code."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import docs_surfaces_check  # noqa: E402

SURFACES = ("cli", "sdk", "mcp")


def page(surface: str, names: list[str]) -> str:
    """A minimal reference page that declares ``names`` for one surface."""
    if surface == "cli":
        sections = "".join(f"### {name}\n" for name in names)
        return f"# CLI\n## Commands\n{sections}"
    if surface == "sdk":
        rows = "".join(f"| `{name}` | this page |\n" for name in names)
        return (
            "# Python API\n## The package exports\n\n"
            "| Export | Documented in |\n| --- | --- |\n" + rows
        )
    rows = "".join(f"| `{name}` | Tool. |\n" for name in names)
    return f"# MCP\n\n| Tool | Does |\n| --- | --- |\n{rows}"


def message(surface: str, rule: str, name: str) -> str:
    """The message the check prints for one problem."""
    return f"{docs_surfaces_check.PAGES[surface]}.md: {rule} {name}"


@pytest.mark.parametrize("surface", SURFACES)
def test_page_passes_when_every_capability_is_declared(surface: str) -> None:
    body = page(surface, ["alpha", "beta"])
    assert docs_surfaces_check.check_page(surface, body, ["alpha", "beta"]) == []


@pytest.mark.parametrize("surface", SURFACES)
def test_page_reports_a_missing_capability(surface: str) -> None:
    body = page(surface, ["alpha"])
    problems = docs_surfaces_check.check_page(surface, body, ["alpha", "beta"])
    assert problems == [message(surface, "missing capability", "beta")]


@pytest.mark.parametrize("surface", SURFACES)
def test_page_reports_a_stale_name(surface: str) -> None:
    body = page(surface, ["alpha", "gone"])
    problems = docs_surfaces_check.check_page(surface, body, ["alpha"])
    assert problems == [message(surface, "stale name", "gone")]


@pytest.mark.parametrize("surface", SURFACES)
def test_page_reports_a_duplicated_section(surface: str) -> None:
    body = page(surface, ["alpha", "alpha"])
    problems = docs_surfaces_check.check_page(surface, body, ["alpha"])
    assert problems == [message(surface, "duplicated section", "alpha")]


def test_mcp_shape_heading_declares_a_tool() -> None:
    body = "# MCP\n## The shape of an `index` result\n"
    assert docs_surfaces_check.check_page("mcp", body, ["index"]) == []


def test_the_reference_pages_pass() -> None:
    assert docs_surfaces_check.check_all(REPO_ROOT / "documentation") == []
