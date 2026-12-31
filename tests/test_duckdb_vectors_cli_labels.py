"""``assign-labels`` does what ``assign_labels`` does in Python (issue #190)."""

import inspect
import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors import VectorStore, assign_labels
from duckdb_vectors.cli import app
from duckdb_vectors.cli.labels import assign_labels as command
from duckdb_vectors.labelling import LabelError

pytestmark = [
    pytest.mark.requirement("190-managed-documentation", "FR-021"),
]
FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "cycle"
runner = CliRunner()


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    base = tmp_path_factory.mktemp("labels") / "kb"
    shutil.copytree(FIXTURE, base)
    for step in ("index", "explore"):
        assert runner.invoke(app, ["--manifest", str(base), step]).exit_code == 0
    return base


@pytest.fixture
def base(indexed, tmp_path):
    folder = tmp_path / "kb"
    shutil.copytree(indexed, folder)
    return folder


def give(base, *args, ok=True):
    result = runner.invoke(app, ["--manifest", str(base), "assign-labels", *args])
    assert (result.exit_code == 0) is ok, result.output
    return json.loads(result.stdout) if ok else result.output


def in_python(base, *args, **options):
    with VectorStore(manifest=base / ".duckdb-vectors.yaml") as store:
        return assign_labels(store, *args, **options)


def test_the_arguments_are_those_of_python():
    ours = set(inspect.signature(command).parameters)
    theirs = set(inspect.signature(assign_labels).parameters) - {"store"}
    assert ours - theirs == {"ctx", "database", "embeddings", "output"}
    assert theirs <= ours


@pytest.mark.parametrize(
    ("args", "options"),
    [
        (["--group", "corpus/1"], {"group": "corpus/1"}),
        (
            ["--group", "corpus/1", "--share", "0.5"],
            {"group": "corpus/1", "share": 0.5},
        ),
        (
            ["--target", "file://travel.md", "--target", "file://engine.md"],
            {"targets": ["file://travel.md", "file://engine.md"]},
        ),
        (
            ["--group", "corpus/1", "--exclude", "file://rooms.md"],
            {"group": "corpus/1", "exclude": ["file://rooms.md"]},
        ),
    ],
)
def test_the_preview_is_that_of_python_and_writes_nothing(base, args, options):
    before = sorted(base.rglob("*.sidematter.yaml"))
    shown = give(base, "Visitors", *args, "--dry-run")
    assert shown == in_python(base, "Visitors", dry_run=True, **options).model_dump()
    assert not shown["written"]
    assert sorted(base.rglob("*.sidematter.yaml")) == before


def test_a_label_is_given_indexed_filtered_and_removed(base):
    target = ["Visitors", "--target", "file://travel.md"]
    assert give(base, *target)["written"]
    run = ["--manifest", str(base)]
    runner.invoke(app, [*run, "index"])
    wanted = json.dumps({"topics": "Visitors"})
    found = runner.invoke(
        app, [*run, "search", "train", "--filter", wanted, "--output", "json"]
    )
    hits = {hit["chunk"]["locator"] for hit in json.loads(found.stdout)}
    assert hits == {"file://travel.md"}
    assert give(base, *target, "--remove")["changed"] == 1
    assert give(base, *target, "--remove")["changed"] == 0


@pytest.mark.parametrize(
    ("args", "options"),
    [
        (
            ["Nothing", "--target", "file://travel.md"],
            {"targets": ["file://travel.md"]},
        ),
        (["Visitors"], {}),
        (["Visitors", "--group", "corpus/99"], {"group": "corpus/99"}),
        (
            ["Visitors", "--group", "corpus/1", "--share", "2"],
            {"group": "corpus/1", "share": 2},
        ),
    ],
)
def test_the_refusals_are_those_of_python(base, args, options):
    with pytest.raises((LabelError, ValueError)) as refused:
        in_python(base, args[0], **options)
    shown = " ".join(give(base, *args, ok=False).replace("│", " ").split())
    assert str(refused.value)[:40] in shown
