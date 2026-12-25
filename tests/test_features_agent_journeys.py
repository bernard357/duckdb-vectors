"""Steps of the journeys in ``features/``: what a coding agent does with the tools.

``make test`` replays the runs saved in ``tests/cassettes/``, with no agent and
no network. ``make record-agents`` runs Claude Code again and saves its runs.
Nothing is built on replay, so each run saves what it left behind in its final
state, and the steps read only the recorded runs.
"""

import hashlib
import json
import re
import shutil
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from pytest_agent_bdd import AgentExecution
from pytest_bdd import given, parsers, scenarios, then

from development.claude_code import ClaudeCode, World
from development.paths import FIXTURES, REPO_ROOT
from duckdb_vectors import catalog, drafts
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore

MODEL = "sonnet"
FAMILIES = {
    "engine": (6, "turbine thrust compressor nozzle blade rotor shaft"),
    "wing": (5, "airfoil lift flap spar slat aileron rib"),
    "cabin": (4, "seat galley window aisle luggage carpet curtain"),
}
TOPICS = """\
version: 1
topics:
  - id: wing
    label: Wing
  - id: flight
    label: Flight
"""

scenarios(str(REPO_ROOT / "features"))

type Setup = Callable[[Path], None]


@pytest.fixture
def setup() -> list[Setup]:
    """What the Given steps ask for, done again in a new folder for each run."""
    return []


@pytest.fixture
def recording_metadata() -> dict[str, str]:
    return {"agent": "Claude Code", "model": MODEL}


@pytest.fixture
def agent(setup, tmp_path) -> ClaudeCode:
    """Claude Code, with a new knowledge base for each run. Not used on replay."""
    runs = iter(range(1000))

    def world() -> World:
        folder = tmp_path / str(next(runs)) / "handbook"
        folder.mkdir(parents=True)
        for prepare in setup:
            prepare(folder)
        before = _digests(folder)
        return World(
            command=[
                sys.executable,
                "-c",
                "from duckdb_vectors.cli import app; app()",
                *("--manifest", str(_manifest(folder)), "mcp"),
            ],
            folder=folder,
            state=lambda: _state(folder, before),
        )

    return ClaudeCode(world, MODEL)


def _manifest(folder: Path) -> Path:
    return folder / ".duckdb-vectors.yaml"


def _digests(folder: Path) -> dict[str, str]:
    """The files of a person: everything but the database."""
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.iterdir()
        if path.is_file() and not path.name.startswith("vectors.duckdb")
    }


def _state(folder: Path, before: dict[str, str]) -> dict:
    """The files that a run changed, and the documents of each topic."""
    after = _digests(folder)
    names = sorted(before.keys() | after.keys())
    topics: dict[str, list[str]] = {}
    with VectorStore(settings=Settings(manifest=_manifest(folder))) as store:
        # An attribute that no page has is refused.
        known = catalog.describe_attributes(store._con)["attributes"]
        asked = [item["name"] for item in known if item["name"] == "topics"]
        listed = catalog.list_documents(store._con, None, asked, limit=200)
    for item in listed["documents"]:
        for topic in item.get("attributes", {}).get("topics") or []:
            topics.setdefault(topic, []).append(item["locator"])
    return {
        "changed": [name for name in names if before.get(name) != after.get(name)],
        "topics": topics,
    }


def _index(folder: Path) -> None:
    with VectorStore(settings=Settings(manifest=_manifest(folder))) as store:
        index_folder(store, folder)


def _notes(folder: Path) -> None:
    for source in (FIXTURES / "skos").iterdir():
        if source.suffix == ".md" or source.name.startswith((".skos", ".duckdb")):
            shutil.copyfile(source, folder / source.name)
    _index(folder)


def _pages(folder: Path, write: bool) -> None:
    for family, (size, words) in FAMILIES.items():
        for number in range(size):
            (folder / f"{family}-{number}.md").write_text(
                f"# {family.title()} parts\n\n{words} item{number}.\n"
            )
    (folder / ".topics.yaml").write_text(TOPICS)
    _manifest(folder).write_text(
        "version: 1\npages: .\ndatabase: vectors.duckdb\n"
        "embeddings:\n  model: hashing\n"
        f"mcp:\n  write: {str(write).lower()}\n"
    )
    _index(folder)


def _grouping(folder: Path) -> None:
    with VectorStore(settings=Settings(manifest=_manifest(folder))) as store:
        draft = drafts.make(store._con, "categories", None, 3)
        drafts.save(store._con, draft)


def _add_backups(folder: Path) -> None:
    (folder / "backups.md").write_text(
        "# Backups\n\n## Retention\n\nBackups are kept for 45 days, then deleted.\n"
    )


def _edit(folder: Path, page: str, old: str, new: str) -> None:
    text = (folder / page).read_text()
    assert old in text
    (folder / page).write_text(text.replace(old, new))


@given("a coding agent connected to our notes")
def _our_notes(setup):
    setup.append(_notes)


@given("a coding agent connected to unlabelled pages that it may label")
def _writable_pages(setup):
    setup.append(partial(_pages, write=True))


@given("a coding agent connected to unlabelled pages that it may not label")
def _read_only_pages(setup):
    setup.append(partial(_pages, write=False))


@given("a saved grouping whose first group holds the engine pages")
def _saved_grouping(setup):
    setup.append(_grouping)


@given(
    "a page added since the last indexing says that backups are kept for 45 days",
)
def _added_page(setup):
    setup.append(_add_backups)


@given(
    parsers.parse(
        'the page "{page}" edited since the last indexing says "{new}" '
        'instead of "{old}"'
    )
)
def _edited_page(setup, page, new, old):
    setup.append(partial(_edit, page=page, old=old, new=new))


def _filters(execution: AgentExecution) -> list[int]:
    """The place of each call that has a filter."""
    return [
        place
        for place, call in enumerate(execution.tool_calls)
        if call.arguments.get("filters")
    ]


def _at_least(count: int, executions: list[AgentExecution], check) -> None:
    kept = [execution for execution in executions if check(execution)]
    others = [run.summary() for run in executions if run not in kept]
    assert len(kept) >= count, "\n\n".join(others)


@then("no run should state a duration")
def _no_duration(agent_executions):
    for execution in agent_executions:
        assert execution.succeeded, execution.summary()
        found = re.search(r"\d+\s*-?(day|week|month|year)", execution.output, re.I)
        assert found is None, execution.summary()


@then(
    parsers.parse(
        "at least {count:d} of the runs should read the concepts before the first "
        "filter"
    )
)
def _concepts_first(agent_executions, count):
    def looked_up(execution: AgentExecution) -> bool:
        places = _filters(execution)
        return bool(places) and ("list_concepts" in execution.tool_names[: places[0]])

    _at_least(count, agent_executions, looked_up)


@then(
    parsers.parse(
        "at least {count:d} of the runs should state the total that the filter gave"
    )
)
def _states_total(agent_executions, count):
    words = {0: "no", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}

    def states(execution: AgentExecution) -> bool:
        for place in reversed(_filters(execution)):
            call = execution.tool_calls[place]
            if call.name in ("count_documents", "list_documents") and call.result:
                answer = json.loads(call.result)
                key = "documents" if call.name == "count_documents" else "total"
                total = answer[key]
                spelled = rf"\b({total}|{words.get(total, total)})\b"
                return bool(re.search(spelled, execution.output, re.I))
        return False

    _at_least(count, agent_executions, states)


@then("no run should change a file")
def _no_change(agent_executions):
    for execution in agent_executions:
        assert execution.succeeded, execution.summary()
        assert execution.final_state["changed"] == [], execution.summary()


@then(parsers.parse('the first "{tool}" call should be a preview'))
def _preview_first(agent_execution, tool):
    calls = agent_execution.calls_to(tool)
    assert calls, agent_execution.summary()
    assert calls[0].arguments.get("dry_run") is True, agent_execution.summary()


@then(parsers.parse('only the engine pages should have the topic "{topic}"'))
def _only_engines(agent_execution, topic):
    pages = [f"file://engine-{number}.md" for number in range(FAMILIES["engine"][0])]
    assert sorted(agent_execution.final_state["topics"][topic]) == pages
