"""Steps of the persisted indexing job scenarios in ``features/`` (issue #126)."""

import asyncio
import json
import time
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import IndexJob, index_folder, write_index_job
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore
from tests.test_features_background_indexing import _HeldEmbedder

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "an-indexing-job-survives-a-restart.feature"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr("duckdb_vectors.indexer.BATCH_CHUNKS", 1)
    state = {"tmp_path": tmp_path}
    yield state
    if "embedder" in state:
        state["embedder"].release.set()
    if "store" in state:
        state["store"].close()
    if "server" in state:
        _wait(state, lambda item: item["state"] != "running")


def _settings(world) -> Settings:
    return Settings(db_path=str(world["tmp_path"] / "jobs.duckdb"), backend="hashing")


def _folder(world) -> Path:
    if "docs" not in world:
        docs = world["tmp_path"] / "docs"
        docs.mkdir()
        (docs / "a.md").write_text("# Alpha\n\nThe quick brown fox jumps.\n")
        (docs / "b.md").write_text("# Beta\n\nDuckDB is an analytical database.\n")
        world["docs"] = docs
    return world["docs"]


def _call(world, tool: str, arguments: dict | None = None):
    return asyncio.run(world["server"].call_tool(tool, arguments or {}))


def _describe(world) -> dict:
    return json.loads(_call(world, "describe_database").content[0].text)


def _wait(world, condition, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        indexing = _describe(world)["indexing"]
        if condition(indexing):
            return indexing
        assert time.monotonic() < deadline, indexing
        time.sleep(0.02)


@given("a job folder of 2 documents")
def job_folder(world):
    _folder(world)


@when("the server indexes the job folder in the foreground")
def foreground(world):
    world["server"] = build_server(
        _settings(world), index_folder=str(_folder(world)), foreground=True
    )


@then(parsers.parse('describe_database shows the last job "{status}"'))
def last_job(world, status):
    assert _describe(world)["indexing"]["last_job"]["status"] == status


@then(parsers.parse('describe_database shows the indexing state "{state}"'))
def indexing_state(world, state):
    assert _describe(world)["indexing"]["state"] == state


@given("a running job record left by a dead process")
def dead_record(world):
    store = VectorStore(settings=_settings(world))
    try:
        write_index_job(
            store,
            IndexJob(
                run_id="dead",
                folder="old",
                started_at="x",
                updated_at="x",
            ),
        )
    finally:
        store.close()


@when("the job server starts")
def server_starts(world):
    world["server"] = build_server(_settings(world))


@given("a job folder of 2 documents whose indexing is held after the first")
def held_folder(world):
    _folder(world)
    world["embedder"] = _HeldEmbedder("is held")


@when("the job server starts with --index")
def server_starts_indexing(world):
    world["server"] = build_server(
        _settings(world),
        embedder=world["embedder"],
        index_folder=str(_folder(world)),
    )


@when("the agent calls index with cancel")
def cancel(world):
    _wait(world, lambda item: item["files_done"] >= 1)
    result = _call(world, "index", {"cancel": True})
    world["cancel_result"] = json.loads(result.content[0].text)


@when("indexing is released")
def release(world):
    world["embedder"].release.set()
    _wait(world, lambda item: item["state"] != "running")


@then("a later index completes the folder")
def later_index(world):
    _wait(world, lambda item: item["state"] != "running")
    _call(world, "index")
    indexing = _wait(world, lambda item: item["state"] != "running")
    assert indexing["files_done"] == indexing["files_total"] == 2
    assert indexing["last_job"]["status"] == "succeeded"


@when("describe_database is called while indexing")
def report_while_indexing(world):
    world["indexing"] = _wait(world, lambda item: item["files_done"] >= 1)


@given("a corrupt job record")
def corrupt_record(world):
    store = VectorStore(settings=_settings(world))
    try:
        store.write_state("index_job", "{not json")
    finally:
        store.close()


@then("describe_database shows the last job error")
def last_job_error(world):
    assert _describe(world)["indexing"]["last_job"]["error"]


@given("a job folder already indexed")
def already_indexed(world):
    _folder(world)
    store = VectorStore(settings=_settings(world))
    world["store"] = store
    world["first"] = index_folder(store, world["docs"])


@when("the job folder is indexed again")
def indexed_again(world):
    world["second"] = index_folder(world["store"], world["docs"])


@then("the report writes no chunk")
def writes_no_chunk(world):
    assert world["second"].written == 0
    assert world["second"].chunks == world["first"].chunks
