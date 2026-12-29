"""Check the CLI, Python, TypeScript and MCP references against the software.

Each reference page declares its surface in a fixed shape: the CLI page gives
one ``### <command>`` section per command under ``## Commands``, the Python and
TypeScript pages list every export in the table under ``## The package
exports``, and the MCP page lists every tool in the table before its first H2
and in its ``## The shape of a `<tool>` result`` sections. The check reads the
capabilities from the code -- the Typer app, ``__all__``, the ``index.ts`` of
the TypeScript SDK and ``build_server`` -- and reports a capability that the
page never declares, a declared name that the code no longer has, and a name
declared twice.

It also checks what a reader copies from the pages:

- the option table of each command, between ``<!-- options: <command> -->`` and
  ``<!-- end -->``, and the signature of each SDK callable, between
  ``<!-- signature: <name> -->`` and ``<!-- end -->``, are generated from the
  code: ``--write`` rewrites them, and the check reports the stale ones;
- the arguments and defaults of the table that follows each signature;
- the key, environment variable and default of each row of the settings page.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

PAGES = {
    "cli": "cli-reference",
    "sdk": "python-api-reference",
    "typescript": "typescript-api-reference",
    "mcp": "mcp-reference",
}
TYPESCRIPT_INDEX = Path(__file__).parent.parent / "typescript" / "src" / "index.ts"
TYPESCRIPT_EXPORT = re.compile(r"^export (?:type )?\{([^}]*)\}", re.MULTILINE)
EXPORTS_SECTION = "The package exports"
COMMANDS_SECTION = "Commands"
INTERNAL_SECTION = "Methods for the package itself"
HEADING = re.compile(r"^### (\S+)\s*$", re.MULTILINE)
ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|", re.MULTILINE)
SHAPE = re.compile(r"^## The shape of an? `([^`]+)` result\s*$", re.MULTILINE)
BLOCK = re.compile(r"<!-- (options|signature): (\S+) -->\n(.*?)<!-- end -->", re.DOTALL)
SETTINGS_PAGE = "settings-reference"
SETTINGS_SECTION = "Settings"
GLOBAL = "global"
# Options that fall back to a setting: a missing default is that setting.
SETTING_OPTIONS = {
    "annotation_model",
    "backend",
    "bm25",
    "database",
    "drop_repeated_lines",
    "embeddings",
    "max_document_chars",
    "model",
    "prefix_field",
    "recursive",
    "skos_scheme",
    "suffix_field",
    "top_k",
    "work",
    "workers",
    "write_to",
}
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


def typescript_exports(index: Path = TYPESCRIPT_INDEX) -> list[str]:
    """Return the names that the TypeScript SDK exports, types included.

    The index only names what it re-exports, so no TypeScript parser is needed.
    Another form of export is refused, since the check would miss its names.
    """
    text = index.read_text(encoding="utf-8")
    groups = TYPESCRIPT_EXPORT.findall(text)
    if len(groups) != len(re.findall(r"^export\b", text, re.MULTILINE)):
        raise ValueError(f"{index.name}: write each export as `export {{ name }}`")
    entries = [entry.split() for group in groups for entry in group.split(",")]
    # `type Name` and `name as Other` both end with the public name.
    return sorted(words[-1] for words in entries if words)


def mcp_tools() -> list[str]:
    """Return the MCP tools, with those that need a folder and a permission."""
    from duckdb_vectors.config import Settings
    from duckdb_vectors.mcp_server import build_server

    with tempfile.TemporaryDirectory() as folder:
        manifest = Path(folder) / ".duckdb-vectors.yaml"
        manifest.write_text(
            "embeddings: hashing\nmcp:\n  write: true\nmemory:\n  write: true\n"
        )
        server = build_server(Settings(manifest=manifest), pages=folder)
        return sorted(tool.name for tool in asyncio.run(server.list_tools()))


CAPABILITIES = {
    "cli": cli_commands,
    "sdk": sdk_exports,
    "typescript": typescript_exports,
    "mcp": mcp_tools,
}


def declared(surface: str, body: str) -> list[tuple[str, str]]:
    """Return the (spot, name) pairs the page declares, in order and with repeats.

    A tool appears once in the MCP table and once in its shape section, which is
    not a repeat: duplicates are counted inside one spot.
    """
    if surface == "cli":
        section_body = section(body, COMMANDS_SECTION)
        return [("commands", name) for name in HEADING.findall(section_body)]
    if surface in ("sdk", "typescript"):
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
    return problems + check_details(pages)


def _cell(text: str) -> str:
    """Return ``text`` safe in a table cell of the site."""
    text = " ".join(text.split()).replace("|", "\\|")
    return re.sub(r"<([^<>]+)>", r"&lt;\1&gt;", text)


def _value(parameter: Any) -> str:
    """Return what an option takes: a flag, choices, a number, a path or text."""
    kind = parameter.type
    if getattr(parameter, "is_flag", False):
        return "flag"
    if hasattr(kind, "choices"):
        return ", ".join(f"`{choice}`" for choice in kind.choices)
    name = type(kind).__name__.lower()
    if "int" in name:
        return "integer"
    if "float" in name:
        return "number"
    return "path" if "path" in name else "text"


def _option_default(parameter: Any) -> str:
    """Return the default of an option as the table shows it."""
    if parameter.required:
        return "required"
    default = parameter.default
    if default is None or callable(default) or type(default).__name__ == "Sentinel":
        if parameter.name in SETTING_OPTIONS and not (
            parameter.name == "top_k" and parameter.multiple
        ):
            return "setting"
        return "none"
    if isinstance(default, bool):
        return "on" if default else "off"
    return f"`{default}`"


def options_table(command: Any) -> str:
    """Return the option table of a command, without its hidden options."""
    rows = ["| Option | Value | Default | Meaning |", "| --- | --- | --- | --- |"]
    for parameter in command.params:
        if getattr(parameter, "hidden", False) or parameter.name == "help":
            continue
        meaning = getattr(parameter, "help", None) or ""
        if parameter.param_type_name == "argument":
            names = f"`{parameter.name.upper()}`"
        else:
            spelled = [*parameter.opts, *parameter.secondary_opts]
            names = ", ".join(f"`{name}`" for name in spelled)
            if getattr(parameter, "multiple", False) and "Repeat" not in meaning:
                meaning = f"{meaning} Repeat for several."
        rows.append(
            f"| {names} | {_value(parameter)} | {_option_default(parameter)} "
            f"| {_cell(meaning)} |"
        )
    return "\n".join(rows) + "\n"


def cli_tables() -> dict[str, str]:
    """Return the option table of every command, and of the global options."""
    from typer.main import get_command

    from duckdb_vectors.cli import app

    root = get_command(app)
    tables = {name: options_table(item) for name, item in root.commands.items()}
    return {GLOBAL: options_table(root), **tables}


def sdk_callables() -> dict[str, Any]:
    """Return the callables of the SDK that the page gives a signature for."""
    import duckdb_vectors as package

    store = package.VectorStore
    methods = {
        name: item
        for name, item in inspect.getmembers(store, callable)
        if not name.startswith("_")
    }
    functions = {
        name: getattr(package, name)
        for name in package.__all__
        if inspect.isfunction(getattr(package, name))
    }
    return {"VectorStore": store, **methods, **functions}


def signature_block(name: str, item: Any) -> str:
    """Return the signature of a callable as a Python code block."""
    signature = inspect.signature(item)
    parts = [str(part) for key, part in signature.parameters.items() if key != "self"]
    after = signature.return_annotation
    returned = "" if inspect.isclass(item) else inspect.formatannotation(after)
    text = f"{name}(" + "".join(f"\n    {part}," for part in parts)
    text += "\n)" if parts else ")"
    if returned and after is not inspect.Signature.empty:
        text += f" -> {returned}"
    text = re.sub(r"\b(?:[a-z_]+\.)+(?=[A-Za-z])", "", text)
    return f"```text\n{text}\n```\n"


def generated() -> dict[tuple[str, str], str]:
    """Return every generated block, by kind and name."""
    blocks = {("options", name): table for name, table in cli_tables().items()}
    for name, item in sdk_callables().items():
        blocks["signature", name] = signature_block(name, item)
    return blocks


def render(body: str, blocks: dict[tuple[str, str], str]) -> str:
    """Return ``body`` with the content of each known block replaced."""

    def replace(match: re.Match[str]) -> str:
        kind, name, old = match.groups()
        content = blocks.get((kind, name))
        inner = old if content is None else f"\n{content}\n"
        return f"<!-- {kind}: {name} -->\n{inner}<!-- end -->"

    return BLOCK.sub(replace, body)


def block_problems(
    page: str, body: str, blocks: dict[tuple[str, str], str], required: list[str]
) -> list[str]:
    """Return the missing, unknown and stale generated blocks of one page."""
    problems = []
    found = {(kind, name): text for kind, name, text in BLOCK.findall(body)}
    kind = "options" if page == PAGES["cli"] else "signature"
    for name in required:
        if (kind, name) not in found:
            problems.append(f"{page}.md: no {kind} block for {name}")
    for key, text in found.items():
        if key not in blocks:
            problems.append(f"{page}.md: unknown {key[0]} block {key[1]}")
        elif text.strip() != blocks[key].strip():
            problems.append(
                f"{page}.md: stale {key[0]} of {key[1]}: run "
                "`python scripts/docs_surfaces_check.py --write`"
            )
    return problems


def _rows(text: str) -> list[list[str]]:
    """Return the cells of the rows of the tables whose first cell is code."""
    return [
        [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        for line in text.splitlines()
        if line.startswith("| `")
    ]


def argument_problems(page: str, body: str, callables: dict[str, Any]) -> list[str]:
    """Return the arguments whose name or default differs from the signature."""
    problems = []
    for match in BLOCK.finditer(body):
        kind, name, _ = match.groups()
        if kind != "signature" or name not in callables:
            continue
        rest = re.split(r"^#{2,3} |^<!-- ", body[match.end() :], flags=re.MULTILINE)[0]
        table = re.search(r"^\| Argument \|.*\n(?:\|.*\n?)+", rest, re.MULTILINE)
        rows = _rows(table[0]) if table else []
        written = {row[0].strip("`"): row[1] for row in rows}
        expected = {}
        for key, part in inspect.signature(callables[name]).parameters.items():
            if key != "self":
                missing = part.default is inspect.Parameter.empty
                expected[key] = "required" if missing else f"`{part.default!r}`"
        for key, default in expected.items():
            if key not in written:
                problems.append(f"{page}.md: {name}: missing argument {key}")
            elif written[key] != default:
                problems.append(
                    f"{page}.md: {name}: {key} defaults to {default}, "
                    f"not {written[key]}"
                )
        problems.extend(
            f"{page}.md: {name}: unknown argument {key}"
            for key in written
            if key not in expected
        )
    return problems


def manifest_defaults() -> dict[str, Any]:
    """Return the default of every manifest key, by dotted path."""
    from pydantic import BaseModel as Model

    from duckdb_vectors.manifest import BatchConfig, Manifest, MemoryConfig

    def walk(model: Model, prefix: str) -> dict[str, Any]:
        found: dict[str, Any] = {}
        for name, field in type(model).model_fields.items():
            value, key = getattr(model, name), f"{prefix}{field.alias or name}"
            if isinstance(value, Model):
                found.update(walk(value, f"{key}."))
            else:
                found[key] = value
        return found

    return walk(Manifest(batch=BatchConfig(), memory=MemoryConfig()), "")


def setting_variables() -> dict[str, str]:
    """Return the environment variable of every manifest key that has one."""
    from duckdb_vectors.config import ENV_PREFIX, SETTING_KEYS

    return {key: f"{ENV_PREFIX}{names[0]}" for names, key, _ in SETTING_KEYS.values()}


def settings_problems(
    body: str, defaults: dict[str, Any], variables: dict[str, str]
) -> list[str]:
    """Return the settings whose row is missing or differs from the code.

    A row is ``key | meaning | default | value | variable | option``. A list
    that ships with values has its default described in words.
    """
    page = f"{SETTINGS_PAGE}.md"
    problems = []
    rows = {row[0].strip("`"): row for row in _rows(section(body, SETTINGS_SECTION))}
    for key, default in defaults.items():
        if key not in rows:
            problems.append(f"{page}: missing key {key}")
            continue
        _, _, shown, _, variable, *_ = rows[key]
        expected = variables.get(key, "none").strip("`")
        if variable.strip("`") != expected:
            problems.append(f"{page}: {key}: the variable is {expected}")
        if isinstance(default, list) and default:
            continue
        text = "none" if default in (None, []) else str(default)
        text = text.lower() if isinstance(default, bool) else text
        if shown.strip("`") != text:
            problems.append(f"{page}: {key} defaults to {text}, not {shown}")
    problems.extend(f"{page}: unknown key {key}" for key in rows if key not in defaults)
    return problems


def check_details(pages: dict[str, Any]) -> list[str]:
    """Return the problems of options, signatures, arguments and settings."""
    blocks = generated()
    callables = sdk_callables()
    cli, sdk = PAGES["cli"], PAGES["sdk"]
    body = pages[sdk].body
    listed = set(re.findall(r"`(\w+)`", section(body, INTERNAL_SECTION)))
    wanted = [name for name in callables if name not in listed]
    return [
        *block_problems(cli, pages[cli].body, blocks, [GLOBAL, *cli_commands()]),
        *block_problems(sdk, body, blocks, wanted),
        *argument_problems(sdk, body, callables),
        *settings_problems(
            pages[SETTINGS_PAGE].body, manifest_defaults(), setting_variables()
        ),
    ]


def write_blocks(root: Path) -> list[str]:
    """Rewrite the generated blocks; return the pages that changed."""
    blocks = generated()
    changed = []
    for surface in ("cli", "sdk"):
        path = root / f"{PAGES[surface]}.md"
        text = path.read_text(encoding="utf-8")
        updated = render(text, blocks)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed.append(path.name)
    return changed


def main(argv: list[str] | None = None) -> int:
    """Print the problems; return 1 when there is any."""
    from docs_site import DEFAULT_ROOT

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument(
        "--write", action="store_true", help="rewrite the generated blocks"
    )
    args = parser.parse_args(argv)
    if args.write:
        for name in write_blocks(args.root):
            print(f"updated {name}")
    problems = check_all(args.root)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
