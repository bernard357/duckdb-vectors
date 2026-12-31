"""Compare how an agent finds exact names: former tools, new tools, plain files (#191).

The same questions about the code and the documentation of this repository go to
Claude Code in three settings:

- ``former``: the MCP tools before the filter on ``text``, from the commit ``CORPUS``;
- ``new``: the MCP tools of the working tree;
- ``files``: no knowledge base, and the tools ``Grep``, ``Glob`` and ``Read``.

The corpus is the code and the documentation at the commit ``CORPUS``, so it does not
move. The expected answers are not written by hand: they are read in the files with a
regular expression. A question in plain words has a term that its answer must hold.

**The runs are paid.** Without ``--run``, the script only prepares the corpus and both
indexes, starts both servers, and prints the questions and the expected answers.

    $ python -m scripts.benchmark_agent_exact_matches
    $ python -m scripts.benchmark_agent_exact_matches --run --max-usd 6

Each run is written at once under ``tmp/benchmarks/``. The same command goes on where
it stopped, and pays for no run twice. No run starts after ``--max-usd`` is reached:
the runs under way then end, for 0.50 USD each at most.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import re
import statistics
import subprocess
import sys
import tarfile
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel

from development.claude_code import ClaudeCode, World
from development.paths import REPO_ROOT

CORPUS = "709899d"
CODE = "src/duckdb_vectors"
PAGES = "documentation"
MODEL = "sonnet"
WORK = REPO_ROOT / "tmp" / "benchmarks" / "agent-exact-matches"
ARMS = ("former", "new", "files")
START = "from duckdb_vectors.cli import app; app()"
DENIAL = re.compile(r"\b(no|none|not|nothing|nowhere|never)\b|n't\b", re.I)


class Question(BaseModel):
    """What is asked, and how the expected answer is read in the corpus."""

    name: str
    kind: Literal["files", "values", "absent", "meaning"]
    text: str
    expression: str = ""
    """What a file holds (``files``, ``absent``), or the values to list."""
    folders: tuple[str, ...] = (CODE, PAGES)
    term: str = ""
    """What an answer in plain words must hold, as an expression."""


QUESTIONS = (
    Question(
        name="uses-in-code",
        kind="files",
        text="Which Python files mention compile_filters? List all the file names.",
        expression=r"\bcompile_filters\b",
        folders=(CODE,),
    ),
    Question(
        name="uses-everywhere",
        kind="files",
        text="Which files, in the code and in the documentation, mention "
        "lock_timeout? List all the file names.",
        expression=r"\block_timeout\b",
    ),
    Question(
        name="uses-of-an-error",
        kind="files",
        text="List the name of every file, code or documentation, that mentions "
        "NewerSchemaError.",
        expression=r"\bNewerSchemaError\b",
    ),
    Question(
        name="uses-of-a-table",
        kind="files",
        text="We want to rename the table chunk_attributes. Which files, code or "
        "documentation, mention it? List all the file names.",
        expression=r"\bchunk_attributes\b",
    ),
    Question(
        name="classes-by-pattern",
        kind="files",
        text="Which Python files define a class whose name ends with Error? List all "
        "the file names.",
        expression=r"(?m)^class \w*Error\b",
        folders=(CODE,),
    ),
    Question(
        name="variables-by-pattern",
        kind="values",
        text="List every environment variable that starts with DUCKDB_VECTORS_ and "
        "that the Python code names in full.",
        expression=r"\bDUCKDB_VECTORS_[A-Z0-9_]*[A-Z0-9]\b",
        folders=(CODE,),
    ),
    Question(
        name="absent-function",
        kind="absent",
        text="Which files use the function rebuild_all_vectors?",
        expression="rebuild_all_vectors",
    ),
    Question(
        name="absent-setting",
        kind="absent",
        text="Where do we read the setting max_parallel_queries?",
        expression="max_parallel_queries",
    ),
    Question(
        name="meaning-lock",
        kind="meaning",
        text="Which setting tells how long to wait when another process holds the "
        "database?",
        term=r"lock_timeout",
    ),
    Question(
        name="meaning-fusion",
        kind="meaning",
        text="How are the ranking by meaning and the ranking by words merged into one?",
        term=r"reciprocal rank|\bRRF\b",
    ),
)


class Score(BaseModel):
    """An answer against the expected one."""

    right: bool
    missed: int = 0
    extra: int = 0


def files_of(corpus: Path, folders: tuple[str, ...] = (CODE, PAGES)) -> list[Path]:
    return [
        path
        for folder in folders
        for path in sorted((corpus / folder).rglob("*"))
        if path.suffix in (".py", ".md")
    ]


def expected(question: Question, corpus: Path) -> set[str]:
    """The names of files, or the values, that a complete answer holds."""
    found: set[str] = set()
    if not question.expression:
        return found
    for path in files_of(corpus, question.folders):
        matches = re.findall(question.expression, path.read_text("utf-8"))
        if matches:
            found |= set(matches) if question.kind == "values" else {path.name}
    return found


def score(question: Question, answer: str, corpus: Path) -> Score:
    if question.kind == "meaning":
        return Score(right=bool(re.search(question.term, answer, re.I)))
    if question.kind == "absent":
        # Its first lines must say so. The rest may tell what exists instead.
        return Score(right=bool(DENIAL.search(answer.strip()[:300])))
    if question.kind == "values":
        given = set(re.findall(question.expression, answer))
    else:
        names = {path.name for path in files_of(corpus)}
        given = {
            name
            for name in names
            if re.search(rf"(?<![\w-]){re.escape(name)}(?!\w)", answer)
        }
    wanted = expected(question, corpus)
    missed, extra = len(wanted - given), len(given - wanted)
    return Score(right=not missed and not extra, missed=missed, extra=extra)


def extract(folder: Path, *paths: str) -> None:
    """Write ``paths``, as they are at the commit ``CORPUS``, in ``folder``."""
    done = subprocess.run(
        ["git", "archive", "--format=tar", CORPUS, *paths],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as archive:
        archive.extractall(folder, filter="data")


def command(arm: str) -> list[str]:
    """The MCP server of an arm, which starts with the sources of this arm."""
    sources = WORK / "former" / "src" if arm == "former" else REPO_ROOT / "src"
    start = f"import sys; sys.path.insert(0, {str(sources)!r}); {START}"
    manifest = WORK / f"kb-{arm}" / ".duckdb-vectors.yaml"
    return [sys.executable, "-c", start, "--manifest", str(manifest)]


def prepare() -> Path:
    """The corpus, and one index for each version of the tools."""
    corpus = WORK / "corpus"
    if not corpus.exists():
        extract(WORK / "former", CODE)
        extract(corpus, CODE, PAGES)
        for path in corpus.rglob("*"):
            if path.is_file() and path.suffix not in (".py", ".md"):
                path.unlink()
    for arm in ("former", "new"):
        folder = WORK / f"kb-{arm}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".duckdb-vectors.yaml").write_text(
            "version: 1\npages: ../corpus\ndatabase: kb.duckdb\n", encoding="utf-8"
        )
        # An unchanged corpus is read again, and nothing is embedded.
        subprocess.run([*command(arm), "index"], check=True, stdout=subprocess.DEVNULL)
    return corpus


async def accepts_text(arm: str) -> bool:
    """Whether the server of ``arm`` answers, and has the filter on ``text``."""
    start, *arguments = [*command(arm), "mcp"]
    parameters = StdioServerParameters(command=start, args=arguments)
    async with (
        stdio_client(parameters) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        filters = {"text": {"contains": "compile_filters"}}
        answer = await session.call_tool("count_documents", {"filters": filters})
        return not answer.is_error


def world(arm: str, corpus: Path) -> World:
    return World(
        command=[*command(arm), "mcp"] if arm != "files" else [sys.executable],
        folder=corpus,
        files=corpus if arm == "files" else None,
        state=dict,
    )


def run(arm: str, question: Question, number: int, corpus: Path) -> dict[str, Any]:
    started = time.perf_counter()
    agent = ClaudeCode(lambda: world(arm, corpus), MODEL)
    done = agent.run({"message": question.text})
    answer = done.output or ""
    return {
        "arm": arm,
        "question": question.name,
        "number": number,
        "completed": done.succeeded,
        **score(question, answer, corpus).model_dump(),
        "seconds": round(time.perf_counter() - started, 1),
        "cost_usd": done.metadata.get("cost_usd") or 0,
        "calls": [[call.name, call.arguments] for call in done.tool_calls],
        "answer": answer,
    }


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def report(rows: list[dict[str, Any]]) -> str:
    """One line for each kind of question and each setting."""
    kinds = {question.name: question.kind for question in QUESTIONS}
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[kinds[row["question"]], row["arm"]].append(row)
        groups["all", row["arm"]].append(row)
    lines = [
        "| Questions | Tools | Right | Missed | Extra | Calls | Seconds | USD |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for kind in ("files", "values", "absent", "meaning", "all"):
        for arm in ARMS:
            if not (group := groups.get((kind, arm))):
                continue

            def mean(key: str, group: list[dict[str, Any]] = group) -> float:
                return statistics.mean(row[key] for row in group)

            calls = statistics.mean(len(row["calls"]) for row in group)
            right = sum(row["right"] and row["completed"] for row in group)
            lines.append(
                f"| {kind} | {arm} | {right} of {len(group)} | {mean('missed'):.1f} "
                f"| {mean('extra'):.1f} | {calls:.1f} | {mean('seconds'):.0f} "
                f"| {mean('cost_usd'):.3f} |"
            )
    return "\n".join(lines)


def compare(corpus: Path, runs: int, max_usd: float, workers: int) -> None:
    path = WORK / f"runs-{CORPUS}.jsonl"
    rows = load(path)
    done = {(row["arm"], row["question"], row["number"]) for row in rows}
    # One round of every question first: a comparison that stops early is balanced.
    todo = [
        (arm, question, number)
        for number in range(runs)
        for question in QUESTIONS
        for arm in ARMS
        if (arm, question.name, number) not in done
    ]
    lock = threading.Lock()

    def one(item: tuple[str, Question, int]) -> None:
        with lock:
            if sum(row["cost_usd"] for row in rows) >= max_usd:
                return
        row = run(*item, corpus)
        with lock:
            rows.append(row)
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    spent = sum(row["cost_usd"] for row in rows)
    planned = runs * len(QUESTIONS) * len(ARMS)
    print(f"\n{len(rows)} runs of {planned}, {spent:.2f} USD, in {path}\n")
    print(report(rows))


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--run", action="store_true", help="run the agent: paid")
    parser.add_argument("--runs", type=int, default=3, help="for each question")
    parser.add_argument("--max-usd", type=float, default=6.0)
    parser.add_argument("--workers", type=int, default=3)
    options = parser.parse_args()
    corpus = prepare()
    for question in QUESTIONS:
        wanted = sorted(expected(question, corpus)) or [question.term or "absent"]
        print(f"{question.name}: {question.text}\n  {len(wanted)}: {', '.join(wanted)}")
    for arm, wanted_text in (("former", False), ("new", True)):
        if asyncio.run(accepts_text(arm)) != wanted_text:
            sys.exit(f"the server {arm!r} does not have the tools that it should have")
        print(f"The server {arm!r} is ready.")
    if options.run:
        compare(corpus, options.runs, options.max_usd, options.workers)
    else:
        planned = options.runs * len(QUESTIONS) * len(ARMS)
        print(f"\nNothing was paid. With --run: {planned} runs of {MODEL}.")


if __name__ == "__main__":
    main()
