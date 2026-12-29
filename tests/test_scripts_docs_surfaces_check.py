"""The surface reference check: the CLI, SDK and MCP pages against the code."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import docs_surfaces_check  # noqa: E402

SURFACES = ("cli", "sdk", "typescript", "mcp")


def page(surface: str, names: list[str]) -> str:
    """A minimal reference page that declares ``names`` for one surface."""
    if surface == "cli":
        sections = "".join(f"### {name}\n" for name in names)
        return f"# CLI\n## Commands\n{sections}"
    if surface in ("sdk", "typescript"):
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


def test_typescript_exports_are_read_from_the_index(tmp_path: Path) -> None:
    index = tmp_path / "index.ts"
    index.write_text(
        "/** What an application imports. */\n"
        'export { open } from "./client.ts";\n'
        'export { type Code, Failure } from "./errors.ts";\n'
        'export type {\n  Beta,\n  Hit as Alpha,\n} from "./types.ts";\n',
        encoding="utf-8",
    )
    names = docs_surfaces_check.typescript_exports(index)
    assert names == ["Alpha", "Beta", "Code", "Failure", "open"]


def test_typescript_exports_of_the_sdk_include_the_entry_point() -> None:
    names = docs_surfaces_check.typescript_exports()
    assert {"openKnowledgeBase", "KnowledgeBaseError", "SearchHit"} <= set(names)


def test_an_export_that_the_check_cannot_read_is_refused(tmp_path: Path) -> None:
    index = tmp_path / "index.ts"
    index.write_text('export * from "./client.ts";\n', encoding="utf-8")
    with pytest.raises(ValueError, match="index.ts"):
        docs_surfaces_check.typescript_exports(index)


def sample(text: str, top_k: int | None = None, hybrid: bool = True) -> list[str]:
    """A callable to document."""
    return [text]


SAMPLE = {("signature", "sample"): docs_surfaces_check.signature_block("s", sample)}


def documented(*rows: str) -> str:
    """A page that gives the signature of ``sample`` and these argument rows."""
    head = "| Argument | Default | Meaning |\n| --- | --- | --- |\n"
    return (
        "### sample\n\n<!-- signature: sample -->\n<!-- end -->\n\n"
        + head
        + "".join(f"| {row} | Text. |\n" for row in rows)
    )


def test_a_signature_names_arguments_types_and_defaults() -> None:
    block = docs_surfaces_check.signature_block("sample", sample)
    assert "    top_k: int | None = None," in block
    assert ") -> list[str]" in block


def test_render_fills_a_block_and_the_check_then_passes() -> None:
    body = documented()
    page = "python-api-reference"
    stale = docs_surfaces_check.block_problems(page, body, SAMPLE, ["sample"])
    assert len(stale) == 1 and "stale signature of sample" in stale[0]
    body = docs_surfaces_check.render(body, SAMPLE)
    assert docs_surfaces_check.block_problems(page, body, SAMPLE, ["sample"]) == []
    assert docs_surfaces_check.render(body, SAMPLE) == body


def test_a_missing_block_is_reported() -> None:
    problems = docs_surfaces_check.block_problems("cli-reference", "", {}, ["index"])
    assert problems == ["cli-reference.md: no options block for index"]


def test_argument_tables_are_compared_with_the_signature() -> None:
    check = docs_surfaces_check.argument_problems
    good = documented("`text` | required", "`top_k` | `None`", "`hybrid` | `True`")
    assert check("sdk", good, {"sample": sample}) == []
    bad = documented("`text` | required", "`top_k` | `20`", "`gone` | `1`")
    assert check("sdk", bad, {"sample": sample}) == [
        "sdk.md: sample: top_k defaults to `None`, not `20`",
        "sdk.md: sample: missing argument hybrid",
        "sdk.md: sample: unknown argument gone",
    ]


def test_a_table_of_results_is_not_a_table_of_arguments() -> None:
    body = documented("`text` | required", "`top_k` | `None`", "`hybrid` | `True`")
    body += "\nIt returns:\n\n| Field | Meaning |\n| --- | --- |\n| `files` | Text. |\n"
    assert docs_surfaces_check.argument_problems("sdk", body, {"sample": sample}) == []


def test_an_option_table_shows_values_defaults_and_choices() -> None:
    tables = docs_surfaces_check.cli_tables()
    assert "| `QUERY` | text | required | Query text. |" in tables["search"]
    assert "| `--top-k` | integer | setting |" in tables["search"]
    assert "| `--workers` | integer | `16` |" in tables["index"]
    assert "`--bm25`, `--no-bm25` | flag | setting |" in tables["index"]
    assert "`mermaid`, `turtle` | `mermaid` |" in tables["graph"]
    assert "--backend" not in tables["index"]
    assert "<name>" not in tables["assess-skos"]


def test_settings_rows_are_compared_with_the_code() -> None:
    body = (
        "## Settings\n\n"
        "| `top_k` | Text. | `10` | integer | `DUCKDB_VECTORS_TOP_K` | none |\n"
        "| `work` | Text. | `.work` | folder | none | none |\n"
        "| `gone` | Text. | none | text | none | none |\n"
    )
    problems = docs_surfaces_check.settings_problems(
        body,
        {"top_k": 20, "work": ".work", "bm25": False},
        {"top_k": "DUCKDB_VECTORS_TOP_K", "work": "DUCKDB_VECTORS_WORK"},
    )
    assert problems == [
        "settings-reference.md: top_k defaults to 20, not `10`",
        "settings-reference.md: work: the variable is DUCKDB_VECTORS_WORK",
        "settings-reference.md: missing key bm25",
        "settings-reference.md: unknown key gone",
    ]


def test_the_reference_pages_pass() -> None:
    assert docs_surfaces_check.check_all(REPO_ROOT / "documentation") == []
