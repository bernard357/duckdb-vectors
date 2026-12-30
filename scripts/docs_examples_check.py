"""Run the examples of the documentation and compare its claims with the code.

The other guards check the shape of a page: its structure, names and links. This
one checks what a page tells the reader to do:

- every ``sql`` block, and every statement given to ``duckdb-vectors sql``,
  runs on a small knowledge base built with the ``hashing`` embedder;
- every ``yaml`` block that is a manifest loads through the manifest parser;
- a list or a count of MCP tools matches the tools that ``build_server`` gives;
- a deprecated command or field is not shown as a current one;
- an option is one that its command has, and is written on the right side of it.

It reads the pages, their include fragments, the README and the shipped skills.
An example that cannot run here is left out with a comment on the line before its
fence or its paragraph, which names the reason: ``<!-- example: skip, <reason> -->``.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import shlex
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

SKIP = re.compile(r"<!--\s*example: skip, \S.*-->")
FENCE = re.compile(r"^(?P<indent> *)```(?P<language>\w*)")
SQL_COMMAND = re.compile(r'(?:duckdb-vectors|dv) sql\b[^"\n]*"([^"]+)"')
COMMAND = re.compile(r"(?<![\w./-])(?:duckdb-vectors|dv) (?=\S)")
# After one of these, ``duckdb-vectors`` is the name of a skill, not the command.
SKILL_INSTALLER = re.compile(r"\b(?:gh skill|npx skills) ")
INLINE_CODE = re.compile(r"`([^`]+)`")
SQL_NOISE = re.compile(r"--[^\n]*|'[^']*'")
SOURCE_IN_CODE = re.compile(
    r"\.source\b|[\"']source[\"']|\b(?:select|distinct|by)\s+(?:\w+\.)?source\b",
    re.IGNORECASE,
)
SOURCE_IN_PROSE = re.compile(r"`source`|=\"source\"")
SIGNATURE = re.compile(r"^\s*- `(\w+)\(([^`]*)\)`")
NAMES = r"`\w+`(?:(?:, | and |, and )`\w+`)+"
TOOL_RUN = re.compile(rf"({NAMES}) tools\b|\btools,? ({NAMES})")
NAME_RUN = re.compile(rf"{NAMES}(?! tools?\b)")
NUMBERS = (
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen"
).split()
TOOL_COUNT = re.compile(
    rf"\b({'|'.join(NUMBERS)}|\d+) ((?:[\w-]+ )?)tools\b", re.IGNORECASE
)
# Keys of the files that sit next to a manifest and share some of its keys.
SIDEMATTER_KEYS = {"crc", "sections"}
# The tools that write the index or files; every other tool only reads.
WRITERS = {"assign_labels", "cluster_chunks", "index", "update_vocabulary"}


class Block(BaseModel):
    """One fenced block, with the line of its first line of code."""

    language: str
    line: int
    text: str
    skipped: bool = False


class Paragraph(BaseModel):
    """Prose lines up to a blank line, a fence or the next list item or row."""

    line: int
    text: str


class Tool(BaseModel):
    """One MCP tool, as ``build_server`` registers it."""

    name: str
    defaults: dict[str, Any] = {}
    conditional: bool = False


def read(text: str) -> tuple[list[Block], list[Paragraph]]:
    """Split a Markdown file into its fenced blocks and its prose."""
    blocks: list[Block] = []
    prose: list[Paragraph] = []
    fence: Block | None = None
    indent = previous = ""
    body: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        opening = FENCE.match(line)
        if fence is not None:
            if line.strip() == "```":
                blocks.append(fence.model_copy(update={"text": "\n".join(body)}))
                fence, previous = None, ""
            else:
                body.append(line.removeprefix(indent))
            continue
        if opening:
            indent = opening["indent"]
            fence = Block(
                language=opening["language"],
                line=number + 1,
                text="",
                skipped=bool(SKIP.search(previous)),
            )
            body = []
        elif line.strip():
            if previous and not re.match(r"\s*(?:[-*|#]|\d+\.) ?", line):
                prose[-1].text += " " + line.strip()
            else:
                prose.append(Paragraph(line=number, text=line))
            previous = line
            continue
        if line.strip() == "":
            # A skip comment may be separated from its fence by a blank line.
            previous = previous if SKIP.search(previous) else ""
    return blocks, prose


def statements(block: Block) -> list[str]:
    """Return the SQL that a block tells the reader to run."""
    if block.language == "sql":
        return [block.text]
    if block.language in ("shell", "bash"):
        return [
            match.group(1)
            for match in SQL_COMMAND.finditer(block.text)
            if " " in match.group(1).strip()
        ]
    return []


def build_database(folder: Path) -> Path:
    """Index and explore the SKOS fixture corpus, tagged, in ``folder``."""
    from typer.testing import CliRunner

    from duckdb_vectors.cli import app

    corpus = Path(__file__).resolve().parent.parent / "fixtures" / "skos"
    pages = folder / "pages"
    pages.mkdir()
    for path in [*corpus.glob("*.md"), corpus / ".skos.ttl", corpus / ".skos.yaml"]:
        shutil.copy(path, pages)
    manifest = folder / ".duckdb-vectors.yaml"
    manifest.write_text("pages: pages\nembeddings: {model: hashing}\n")
    # The environment wins over a manifest, and `make` exports a database path.
    unset = {name: None for name in os.environ if name.startswith("DUCKDB_VECTORS_")}
    for command in (["annotate", "--no-context"], ["index"], ["explore"]):
        result = CliRunner(env=unset).invoke(
            app, ["--manifest", str(manifest), *command]
        )
        if result.exit_code != 0:
            raise RuntimeError(
                f"{command[0]} failed: {result.output}{result.exception!r}"
            ) from result.exception
    return folder / "vectors.duckdb"


def sql_problem(sql: str, database: Path) -> str | None:
    """Run ``sql`` on a copy of ``database``; return its error, if any."""
    import duckdb

    from duckdb_vectors import extensions

    with tempfile.TemporaryDirectory() as folder:
        con = extensions.connect(str(shutil.copy(database, folder)))
        try:
            parameters = {"query": [0.1] * 384} if "$query" in sql else None
            con.execute(sql, parameters).fetchall()
        except duckdb.Error as error:
            return str(error).splitlines()[0]
        finally:
            con.close()
    return None


def is_manifest(tree: Any) -> bool:
    """True when a YAML mapping is a manifest, whole or in part.

    ``version`` proves nothing, since many files have one. A removed key counts,
    so that the parser gets to refuse it.
    """
    from duckdb_vectors.manifest import REMOVED_KEYS, Manifest

    if not isinstance(tree, dict) or SIDEMATTER_KEYS & set(tree):
        return False
    if isinstance(tree.get("topics"), list):  # a topic vocabulary
        return False
    known = {*Manifest.model_fields, *(key.split(".")[0] for key in REMOVED_KEYS)}
    return bool((known - {"version"}) & set(tree))


def copy_prompts(tree: dict[str, Any], folder: Path) -> None:
    """Write the packaged prompts where the manifest says that it has its own."""
    from duckdb_vectors.generation.prompts import PROMPTS, is_prompt_text

    for key, value in (tree.get("prompts") or {}).items():
        if key in PROMPTS and not is_prompt_text(value):
            target = folder / value
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(PROMPTS[key].file(), target)


def manifest_problem(text: str) -> str | None:
    """Load ``text`` as a manifest; return the error of the parser, if any."""
    from duckdb_vectors.manifest import load_manifest

    try:
        trees = list(yaml.safe_load_all(text))
    except yaml.YAMLError as error:
        return f"not YAML: {str(error).splitlines()[0]}"
    if len(trees) != 1 or not is_manifest(trees[0]):
        return None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ".duckdb-vectors.yaml"
        path.write_text(text, encoding="utf-8")
        copy_prompts(trees[0], path.parent)
        try:
            load_manifest(path)
        except ValueError as error:
            return " ".join(str(error).replace(str(path), "manifest").split())
    return None


def mcp_tools() -> list[Tool]:
    """Return the MCP tools; some need a folder, and the permission to write."""
    from duckdb_vectors.config import Settings
    from duckdb_vectors.mcp_server import build_server

    with tempfile.TemporaryDirectory() as folder:
        manifest = Path(folder) / ".duckdb-vectors.yaml"
        manifest.write_text("embeddings: hashing\nmcp:\n  write: true\n")
        settings = Settings(manifest=manifest)
        always = asyncio.run(build_server(settings).list_tools())
        every = asyncio.run(build_server(settings, pages=folder).list_tools())
    names = {tool.name for tool in always}
    return [
        Tool(
            name=tool.name,
            defaults={
                name: schema["default"]
                for name, schema in tool.input_schema.get("properties", {}).items()
                if "default" in schema
            },
            conditional=tool.name not in names,
        )
        for tool in every
    ]


def deprecated_commands() -> list[str]:
    """Return the CLI commands whose help starts with "Deprecated"."""
    from typer.main import get_command

    from duckdb_vectors.cli import app

    commands = get_command(app).commands  # type: ignore[attr-defined]
    return [
        name
        for name, command in commands.items()
        if (command.help or "").startswith("Deprecated")
    ]


def words(command: str) -> list[str]:
    """Split a command as a shell does, up to a pipe, a comment or the next one."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    found: list[str] = []
    try:
        for word in lexer:
            if word[0] in "|&;<>()":
                break
            found.append(word)
    except ValueError:  # a quote closed on another line
        pass
    return found


def option_problem(command: str) -> str | None:
    """Check the options of one command, written after ``duckdb-vectors``."""
    from typer.main import get_command

    from duckdb_vectors.cli import app

    root = current = get_command(app)
    name = ""
    skip = False
    for word in words(command):
        if skip:
            skip = False
            continue
        option, assigned, _ = word.partition("=")
        if re.fullmatch(r"--[a-z][a-z0-9-]*", option):
            known = {
                flag: parameter
                for parameter in current.params
                for flag in (*parameter.opts, *parameter.secondary_opts)
            }
            if option == "--help":
                continue
            if option not in known:
                if current is root:
                    return f"no global option {option}"
                elsewhere = any(option in parameter.opts for parameter in root.params)
                advice = ": write it before the command" if elsewhere else ""
                return f"{name} has no option {option}{advice}"
            skip = not assigned and not getattr(known[option], "is_flag", False)
        elif hasattr(current, "commands"):
            if word not in current.commands:
                return None  # a sentence, or a placeholder
            current = current.commands[word]
            name = f"{name} {word}".strip()
    return None


def option_problems(
    blocks: list[Block], prose: list[Paragraph]
) -> Iterator[tuple[int, str]]:
    """Check the options of every command of the blocks and of the inline code."""
    texts = [(block.line, block.text) for block in blocks if not block.skipped]
    for paragraph in prose:
        for code in INLINE_CODE.findall(paragraph.text):
            texts.append((paragraph.line, code))
    for start, text in texts:
        for match in COMMAND.finditer(text):
            before = text[: match.start()].rpartition("\n")[2]
            if SKILL_INSTALLER.search(before):
                continue
            rest = text[match.end() :].replace("\\\n", " ")
            line = rest.partition("\n")[0]
            problem = option_problem(line)
            if problem:
                yield start + text.count("\n", 0, match.start()), problem


def list_problem(names: set[str], tools: list[Tool]) -> str | None:
    """Compare a list of tool names with the tools of the server."""
    unknown = sorted(names - {tool.name for tool in tools})
    if unknown:
        return f"no such MCP tool: {', '.join(unknown)}"
    missing = [t.name for t in tools if not t.conditional and t.name not in names]
    if missing:
        return f"incomplete list of MCP tools, without {', '.join(missing)}"
    return None


def tool_problems(
    prose: list[Paragraph], tools: list[Tool]
) -> Iterator[tuple[int, str]]:
    """Check the bullet lists, the inline lists and the counts of MCP tools."""
    by_name = {tool.name: tool for tool in tools}
    groups: list[list[tuple[int, str, str]]] = [[]]
    for paragraph in prose:
        bullet = SIGNATURE.match(paragraph.text)
        if bullet:
            groups[-1].append((paragraph.line, bullet[1], bullet[2]))
        elif groups[-1]:
            groups.append([])
    for group in groups:
        names = {name for _, name, _ in group}
        if len(names & set(by_name)) < 2:
            continue  # the methods of something else
        problem = list_problem(names, tools)
        if problem:
            yield group[0][0], problem
        for line, name, arguments in group:
            for argument, value in re.findall(r"(\w+)=([^,]+)", arguments):
                known = by_name[name].defaults if name in by_name else {}
                if argument in known and str(known[argument]) != value.strip("\"' "):
                    yield (
                        line,
                        f"{name}: the default of {argument} is {known[argument]}",
                    )
    read_only = len(set(by_name) - WRITERS)
    totals = {len(tools), sum(not tool.conditional for tool in tools)}
    for paragraph in prose:
        text = paragraph.text
        for match in TOOL_RUN.finditer(text):
            names = set(re.findall(r"`(\w+)`", match.group(0)))
            if len(names) > 2 and len(names & set(by_name)) > 1:
                problem = list_problem(names, tools)
                if problem:
                    yield paragraph.line, problem
        if "MCP" not in text and "duckdb-vectors mcp" not in text:
            if not any(f"`{name}`" in text for name in by_name):
                continue
        for match in TOOL_COUNT.finditer(text):
            word = match[1].lower()
            count = int(word) if word.isdigit() else NUMBERS.index(word) + 2
            expected = {read_only} if match[2] == "read-only " else totals
            if count not in expected:
                right = " or ".join(str(number) for number in sorted(expected))
                yield paragraph.line, f"{match[0]!r}: the server has {right}"


def deprecation_problems(
    blocks: list[Block], prose: list[Paragraph], commands: list[str]
) -> Iterator[tuple[int, str]]:
    """Flag a deprecated command or the ``source`` field shown as current.

    A sample that also has ``locator`` shows the real result, which carries both
    names for one release. A paragraph that says "deprecated" is the notice.
    """
    verbs = "|".join(re.escape(name) for name in commands)
    command = re.compile(rf"\b(?:duckdb-vectors|dv) ({verbs})(?![\w-])")
    for block in blocks:
        if block.skipped:
            continue
        for match in command.finditer(block.text) if commands else ():
            yield block.line, f"deprecated command: {match[1]}"
        old = SOURCE_IN_CODE.search(block.text)
        if block.language == "sql":
            old = re.search(r"\bsource\b", SQL_NOISE.sub("", block.text))
        if old and not re.search(r"[\"']locator[\"']", block.text):
            yield block.line, "deprecated field: source, use locator"
    for paragraph in prose:
        text = paragraph.text
        if "eprecated" in text or SKIP.search(text):
            continue
        for match in command.finditer(text) if commands else ():
            yield paragraph.line, f"deprecated command: {match[1]}"
        if re.search(r"\bverbs?\b|\bCLI\b", text):
            for run in NAME_RUN.finditer(text):
                for name in re.findall(r"`([\w-]+)`", run.group(0)):
                    if name in commands:
                        yield paragraph.line, f"deprecated command: {name}"
        if SOURCE_IN_PROSE.search(text) and "`locator`" not in text:
            yield paragraph.line, "deprecated field: source, use locator"


def files(root: Path) -> list[Path]:
    """Return the pages, their fragments, the README and the shipped skills."""
    repository = root.resolve().parent
    return [
        *sorted(root.glob("*.md")),
        *(path for path in [repository / "README.md"] if path.is_file()),
        *sorted(repository.glob("skills/*/SKILL.md")),
    ]


def check_text(
    text: str, database: Path, tools: list[Tool], commands: list[str]
) -> list[tuple[int, str]]:
    """Return the (line, message) of every problem of one Markdown file."""
    blocks, prose = read(text)
    problems: list[tuple[int, str]] = []
    for block in blocks:
        if block.skipped:
            continue
        for sql in statements(block):
            error = sql_problem(sql, database)
            if error:
                problems.append((block.line, f"SQL fails: {error}"))
        if block.language in ("yaml", "yml"):
            error = manifest_problem(block.text)
            if error:
                problems.append((block.line, f"manifest refused: {error}"))
    problems.extend(tool_problems(prose, tools))
    problems.extend(deprecation_problems(blocks, prose, commands))
    problems.extend(option_problems(blocks, prose))
    return sorted(set(problems))


def check_all(root: Path) -> list[str]:
    """Return one message per problem of the documentation under ``root``."""
    tools, commands = mcp_tools(), deprecated_commands()
    with tempfile.TemporaryDirectory() as folder:
        database = build_database(Path(folder))
        return [
            f"{path.relative_to(root.resolve().parent).as_posix()}:{line}: {message}"
            for path in map(Path.resolve, files(root))
            for line, message in check_text(
                path.read_text(encoding="utf-8"), database, tools, commands
            )
        ]


def main(argv: list[str] | None = None) -> int:
    """Print the problems; return 1 when there is any."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("documentation"))
    args = parser.parse_args(argv)
    problems = check_all(args.root)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
