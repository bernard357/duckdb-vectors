"""Steps of the prompts section scenarios in ``features/`` (issue #124)."""

import json
import shutil
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.generation import fake
from duckdb_vectors.generation.prompts import PROMPTS, prompt_names, prompts_folder
from duckdb_vectors.manifest import ManifestError, load_manifest

ROOT = Path(__file__).resolve().parent.parent
TAGGED = ROOT / "fixtures" / "tagged"
MANIFEST = ".duckdb-vectors.yaml"
FRENCH = "\n\nÉcris les questions et les réponses en français."
runner = CliRunner()

scenarios(str(ROOT / "features" / "the-manifest-tunes-every-prompt.feature"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    world: dict = {"tmp": tmp_path, "prompts": {}, "texts": []}

    def record(system: str, blocks: list[dict], max_tokens: int) -> str:
        world["texts"].append("\n".join(b.get("text", "") for b in blocks))
        return answer(system, blocks, max_tokens)

    answer = fake.fake_invoke
    monkeypatch.setattr(fake, "fake_invoke", record)
    return world


def _write_manifest(world: dict) -> None:
    manifest: dict = {
        "pages": ".",
        "work": str(world["tmp"] / "work"),
        "embeddings": "local:hashing",
        "annotation": {"model": "fake"},
    }
    if world["prompts"]:
        manifest["prompts"] = world["prompts"]
    (world["kb"] / MANIFEST).write_text(yaml.safe_dump(manifest), encoding="utf-8")


def _generate(world: dict, count: str) -> None:
    _write_manifest(world)
    world["texts"].clear()
    args = ["generate-questions", "--local", count, "--min-words", "10"]
    world["result"] = runner.invoke(app, ["--manifest", str(world["kb"]), *args])
    assert world["result"].exit_code == 0, world["result"].output
    assert json.loads(world["result"].stdout)["local"]["passages"]


def _last_prompt(world: dict) -> str:
    steps = json.loads((world["tmp"] / "work" / "validation.json").read_text())
    return steps["steps"][-1]["prompt"]


@given("a checkout of the repository")
def checkout() -> None:
    assert (ROOT / "fixtures" / "prompts").is_dir()


@then("every packaged prompt is read from fixtures/prompts")
def read_from_fixtures() -> None:
    assert prompts_folder() == ROOT / "fixtures" / "prompts"
    assert prompt_names()
    for entry in PROMPTS.values():
        assert entry.file().parent == ROOT / "fixtures" / "prompts"


@given("a copy of the tagged pages")
def tagged_pages(world: dict) -> None:
    world["kb"] = world["tmp"] / "kb"
    shutil.copytree(TAGGED, world["kb"])


@given("the manifest sets generate-local-questions to the reference text in French")
def french_prompt(world: dict) -> None:
    default = PROMPTS["generate-local-questions"].default()
    world["prompts"]["generate-local-questions"] = default.user + FRENCH


@given("the manifest sets generate-local-questions to its reference file")
def reference_file(world: dict) -> None:
    entry = PROMPTS["generate-local-questions"]
    world["prompts"]["generate-local-questions"] = str(entry.file())


@given(parsers.parse('the manifest sets {key} to "{text}"'))
def prompt_text(world: dict, key: str, text: str) -> None:
    world["prompts"][key] = text


@given(parsers.parse("generate-questions --local {count} has run with the fake model"))
def generated(world: dict, count: str) -> None:
    _generate(world, count)


@when(parsers.parse("generate-questions --local {count} runs with the fake model"))
def generate(world: dict, count: str) -> None:
    _generate(world, count)


@when("the manifest is loaded")
def load(world: dict) -> None:
    _write_manifest(world)
    try:
        load_manifest(world["kb"], env={})
        world["error"] = None
    except ManifestError as error:
        world["error"] = str(error)


@then("the model received the reference text in French")
def received_french(world: dict) -> None:
    assert world["texts"] and all(FRENCH.strip() in text for text in world["texts"])


@then(parsers.parse('validation.json logs the prompt "{prefix}" and a hash'))
def logs_custom(world: dict, prefix: str) -> None:
    label = _last_prompt(world)
    assert label.startswith(prefix) and len(label) == len(prefix) + 12


@then(parsers.parse('validation.json logs the prompt "{label}"'))
def logs_packaged(world: dict, label: str) -> None:
    assert _last_prompt(world) == label


@then(parsers.parse("the fake model was called {count:d} times"))
def called(world: dict, count: int) -> None:
    assert len(world["texts"]) == count


@then(parsers.parse('loading fails with an error that names "{name}"'))
def fails_naming(world: dict, name: str) -> None:
    assert world["error"] and name in world["error"]


@then("loading fails with an error that lists every prompt key")
def fails_listing(world: dict) -> None:
    assert world["error"]
    for key in PROMPTS:
        assert key in world["error"]
