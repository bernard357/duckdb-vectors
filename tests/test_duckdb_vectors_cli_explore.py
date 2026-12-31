"""The command ``explore``: what a corpus contains, one line per cluster."""

import asyncio
import json

import pytest
from typer.testing import CliRunner

from development.paths import FIXTURES
from duckdb_vectors import Settings, build_server, cluster_chunks, describe_clusters
from duckdb_vectors.cli import app
from duckdb_vectors.store import VectorStore

PAGES = FIXTURES / "clusters" / "pages"
runner = CliRunner()


@pytest.fixture
def base(tmp_path):
    """The options that open an index of the pages about clusters."""
    options = ["--database", str(tmp_path / "kb.duckdb"), "--embeddings", "hashing"]
    indexed = runner.invoke(app, ["index", str(PAGES), *options])
    assert indexed.exit_code == 0, indexed.output
    return options


def run(*arguments):
    result = runner.invoke(app, list(arguments))
    assert result.exit_code == 0, result.output
    return result.output


def explore(base, *arguments) -> dict:
    return json.loads(run("explore", *arguments, *base, "--output", "json"))


@pytest.mark.requirement("189-explore-corpus", "FR-008")
def test_each_cluster_has_one_line(base):
    found = explore(base)
    lines = run("explore", *base).splitlines()
    assert lines[0].split() == ["CLUSTER", "CHUNKS", "DOCUMENTS", "TERMS"]
    shown = [line.split()[:3] for line in lines[1 : lines.index("")]]
    assert shown == [
        [group["id"], str(group["chunks"]), str(group["documents"])]
        for group in found["groups"]
    ]
    assert sum(group["chunks"] for group in found["groups"]) == found["chunks"]
    assert lines[-1].endswith("duckdb-vectors explore corpus/1")


@pytest.mark.requirement("189-explore-corpus", "FR-008")
def test_one_cluster_is_shown_with_its_evidence(base):
    first = explore(base, "--groups", "3")["groups"][0]
    shown = run("explore", "corpus/1", *base)
    assert shown.startswith(f"corpus/1: {first['chunks']} chunks from ")
    assert ", ".join(first["terms"]) in shown
    assert "Main documents:\n  file://" in shown
    assert "Passages:\n" in shown
    (group,) = explore(base, "corpus/1")["groups"]
    assert group["terms"] == first["terms"]


@pytest.mark.requirement("189-explore-corpus", "FR-005", "FR-008")
def test_a_dry_run_prints_the_same_clusters_and_saves_nothing(base):
    dry = explore(base, "--dry-run")
    assert dry["saved"] is False
    assert "Nothing was saved." in run("explore", "--dry-run", *base)
    assert json.loads(run("status", *base))["database"]["clusters"] == []
    saved = explore(base)
    assert saved["groups"] == dry["groups"]


@pytest.mark.requirement("189-explore-corpus", "FR-004", "FR-006")
def test_the_three_surfaces_give_and_share_the_same_clusters(base):
    ours = explore(base)
    settings = Settings(db_path=base[1], backend="hashing")
    with VectorStore(settings=settings) as store:
        theirs = cluster_chunks(store, dry_run=True).model_dump()
        described = describe_clusters(store, "corpus").model_dump()
    assert theirs["groups"] == ours["groups"]

    def call(tool, arguments):
        answer = asyncio.run(build_server(settings).call_tool(tool, arguments))
        return json.loads(answer.content[0].text)

    assert call("cluster_chunks", {"dry_run": True})["groups"] == ours["groups"]
    assert call("describe_clusters", {"name": "corpus"}) == described
    call("cluster_chunks", {"name": "agent", "groups": 2})
    assert explore(base, "agent/2")["groups"][0]["id"] == "agent/2"


@pytest.mark.requirement("189-explore-corpus", "FR-001", "FR-007")
def test_a_page_with_two_subjects_is_in_two_clusters(base):
    explore(base, "--groups", "2")
    found = {}
    for number in (1, 2):
        wanted = json.dumps(
            {
                "cluster_group": {"eq": f"corpus/{number}"},
                "locator": {"eq": "file://runbook.md"},
            }
        )
        hits = json.loads(run("search", "container index", "--filter", wanted, *base))
        found[number] = {hit["chunk"]["chunk_id"] for hit in hits}
    assert found[1] and found[2]
    assert not found[1] & found[2]


def test_a_part_is_explored_under_another_name(base):
    wanted = json.dumps({"locator": {"prefix": "file://re"}})
    part = explore(base, "--filter", wanted, "--name", "part", "--groups", "2")
    assert part["name"] == "part"
    assert part["documents"] == 6
    names = [
        item["name"]
        for item in json.loads(run("status", *base))["database"]["clusters"]
    ]
    assert names == ["part"]


@pytest.mark.requirement("189-explore-corpus", "FR-009")
def test_the_generation_model_is_not_called(tmp_path, monkeypatch):
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text(
        f"pages: {PAGES}\nembeddings: hashing\n"
        "annotation:\n  model: bedrock:eu.anthropic.claude-haiku\n"
    )

    def refuse(*args, **options):
        raise AssertionError("a generation model was called")

    monkeypatch.setattr("duckdb_vectors.generation.Model.__init__", refuse)
    given = ["--manifest", str(manifest)]
    run(*given, "index")
    assert "corpus/1" in run(*given, "explore")
    assert "Terms:" in run(*given, "explore", "corpus/1")


@pytest.mark.requirement("189-explore-corpus", "FR-013")
def test_the_status_suggests_to_explore_then_lists_the_clusters(base):
    before = json.loads(run("status", *base))
    stage = before["stages"][3]
    assert (stage["command"], stage["state"]) == ("duckdb-vectors explore", "to do")
    explore(base)
    after = json.loads(run("status", *base))
    (draft,) = after["database"]["clusters"]
    assert (draft["name"], draft["state"]) == ("corpus", "current")
    assert after["stages"][3]["state"] == "done"


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        (["--groups", "1"], "between 2 and 100"),
        (["corpus"], "such as corpus/3"),
        (["corpus/99"], "unknown group"),
        (["other/1"], "unknown draft"),
        (["corpus/1", "--dry-run"], "without the name of a cluster"),
        (["--filter", '{"topcis": "x"}'], "topcis"),
        (["--name", "Not a slug"], "invalid name"),
    ],
)
def test_a_wrong_request_is_refused_with_the_reason(base, arguments, reason):
    explore(base)
    refused = runner.invoke(app, ["explore", *arguments, *base])
    assert refused.exit_code == 2, refused.output
    assert reason in " ".join(refused.output.replace("│", " ").split())


def test_a_missing_database_is_not_created(tmp_path):
    path = tmp_path / "none.duckdb"
    refused = runner.invoke(
        app, ["explore", "--database", str(path), "--embeddings", "hashing"]
    )
    assert refused.exit_code == 2
    assert not path.exists()


@pytest.mark.requirement("189-explore-corpus", "FR-010")
def test_the_former_command_is_gone():
    assert runner.invoke(app, ["cluster"]).exit_code == 2
