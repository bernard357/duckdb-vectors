"""Steps of the section context scenarios in ``features/`` (issues #120, #124)."""

import json
import shutil
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.annotation.documents import write_sidematter
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.cli import app
from duckdb_vectors.cli.annotate import section_context_prompt
from duckdb_vectors.generation import fake, load_prompt
from duckdb_vectors.manifest import ManifestError, load_manifest

ROOT = Path(__file__).resolve().parent.parent
TAGGED = ROOT / "fixtures" / "tagged"
TAGGED_PDF = ROOT / "fixtures" / "tagged-pdf"
MANIFEST = ".duckdb-vectors.yaml"
SHORT = (
    "Please situate this chunk in five words.\n\n"
    "<document>\n{document}\n</document>\n\n"
    "<chunk>\n{chunk}\n</chunk>"
)
runner = CliRunner()

scenarios(str(ROOT / "features" / "contexts-sit-at-context.feature"))
scenarios(str(ROOT / "features" / "the-manifest-tunes-the-context-prompt.feature"))
scenarios(str(ROOT / "features" / "init-shows-the-context-prompt.feature"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    world: dict = {"tmp": tmp_path, "prompt": None, "texts": []}

    def record(system: str, blocks: list[dict], max_tokens: int) -> str:
        world["texts"].append("\n".join(b.get("text", "") for b in blocks))
        return answer(system, blocks, max_tokens)

    answer = fake.fake_invoke
    monkeypatch.setattr(fake, "fake_invoke", record)
    world["refuse"] = lambda: monkeypatch.setattr(fake, "fake_invoke", _refuse)
    return world


def _refuse(system: str, blocks: list[dict], max_tokens: int) -> str:
    raise AssertionError("the model was called")


def _annotate(world: dict, *args: str) -> None:
    kb = world["kb"]
    manifest = {
        "pages": ".",
        "work": str(world["tmp"] / "work"),
        "annotation": {"model": "fake"},
    }
    if world["prompt"] is not None:
        manifest["prompts"] = {"generate-section-context": world["prompt"]}
    (kb / MANIFEST).write_text(yaml.safe_dump(manifest), encoding="utf-8")
    world["texts"].clear()
    world["result"] = runner.invoke(app, ["--manifest", str(kb), "annotate", *args])


def _report(world: dict) -> dict:
    return json.loads((world["tmp"] / "work" / "context-report.json").read_text())


def _sidematters(world: dict) -> list[dict]:
    found = [
        read_sidematter(page)
        for page in sorted(world["kb"].iterdir())
        if page.suffix in (".md", ".pdf")
    ]
    return [side for side in found if side]


# Pages


@given("a copy of the tagged pages")
def tagged_pages(world: dict) -> dict:
    world["kb"] = world["tmp"] / "kb"
    shutil.copytree(TAGGED, world["kb"])
    return world


@given("a copy of the tagged PDF files")
def tagged_pdf_files(world: dict) -> dict:
    world["kb"] = world["tmp"] / "kb"
    shutil.copytree(TAGGED_PDF, world["kb"])
    return world


@given("a copy of the tagged pages, annotated")
def annotated_pages(world: dict) -> dict:
    tagged_pages(world)
    _annotate(world)
    assert world["result"].exit_code == 0, world["result"].output
    return world


@given(parsers.parse('the contexts of "{name}" sit under retrieval.context'))
def legacy_contexts(world: dict, name: str) -> None:
    page = world["kb"] / name
    side = read_sidematter(page)
    world["former"] = {}
    for path, entry in side["sections"].items():
        world["former"][path] = entry["context"]
        entry["retrieval"] = {"context": entry.pop("context")}
    write_sidematter(page, side)
    world["page"] = page


@given(
    parsers.parse(
        'its first section also holds the tag product "{value}" under retrieval'
    )
)
def a_legacy_tag(world: dict, value: str) -> None:
    side = read_sidematter(world["page"])
    next(iter(side["sections"].values()))["retrieval"]["product"] = value
    write_sidematter(world["page"], side)


# Prompts


@given("the manifest sets generate-section-context to the short prompt text")
def short_prompt_text(world: dict) -> None:
    world["prompt"] = SHORT


@given(parsers.parse('the short prompt is in the file "{name}" beside the manifest'))
def short_prompt_file(world: dict, name: str) -> None:
    (world["kb"] / name).write_text(SHORT, encoding="utf-8")


@given(parsers.parse('the manifest sets generate-section-context to "{value}"'))
def prompt_value(world: dict, value: str) -> None:
    world["prompt"] = value


@given("the manifest sets generate-section-context to the default prompt text")
def default_prompt_text(world: dict) -> None:
    world["prompt"] = load_prompt("contextual-header").user


@given("annotate has run with the fake model")
def annotate_has_run(world: dict) -> None:
    _annotate(world)
    assert world["result"].exit_code == 0, world["result"].output


@given(parsers.parse("a manifest whose prompts section is {section}"))
def a_wrong_manifest(world: dict, section: str) -> None:
    world["manifest"] = world["tmp"] / MANIFEST
    world["manifest"].write_text(f"pages: .\nprompts:\n  {section}\n", encoding="utf-8")


# Actions


@when("annotate runs with the fake model")
def annotate_runs(world: dict) -> None:
    _annotate(world)
    assert world["result"].exit_code == 0, world["result"].output


@when("annotate --force runs again with the fake model")
def annotate_runs_again(world: dict) -> None:
    _annotate(world, "--force")
    assert world["result"].exit_code == 0, world["result"].output


@when("annotate runs with a model that refuses every call")
def annotate_runs_without_model(world: dict) -> None:
    world["refuse"]()
    _annotate(world)
    assert world["result"].exit_code == 0, world["result"].output


@when("annotate --check runs")
def annotate_check_runs(world: dict) -> None:
    _annotate(world, "--check")


@when("the manifest is loaded")
def load_the_manifest(world: dict) -> None:
    with pytest.raises(ManifestError) as error:
        load_manifest(world["manifest"], env={})
    world["error"] = str(error.value)


# Outcomes


@then("every section of the sidematter holds a context")
def sections_hold_a_context(world: dict) -> None:
    sections = [
        entry for side in _sidematters(world) for entry in side["sections"].values()
    ]
    assert sections and all(entry.get("context") for entry in sections)
    world["sections"] = sections


@then("no section holds retrieval.context")
def no_legacy_context(world: dict) -> None:
    assert all("context" not in e.get("retrieval", {}) for e in world["sections"])


@then("every PDF page of the sidematter holds a context")
def pdf_pages_hold_a_context(world: dict) -> None:
    pages = [entry for side in _sidematters(world) for entry in side["pages"].values()]
    assert pages and all(entry.get("context") for entry in pages)


@then(parsers.parse("it exits with status {code:d}"))
def exits_with(world: dict, code: int) -> None:
    assert world["result"].exit_code == code, world["result"].output


@then(parsers.parse('the output names "{text}"'))
def output_names(world: dict, text: str) -> None:
    assert text in world["result"].output


@then(parsers.parse('every section of "{name}" holds its former context at context'))
def former_contexts_moved(world: dict, name: str) -> None:
    sections = read_sidematter(world["kb"] / name)["sections"]
    assert {path: e["context"] for path, e in sections.items()} == world["former"]


@then(parsers.parse('only its first section keeps retrieval, with product "{value}"'))
def only_the_tag_stays(world: dict, value: str) -> None:
    first, *others = read_sidematter(world["page"])["sections"].values()
    assert first["retrieval"] == {"product": value}
    assert all("retrieval" not in entry for entry in others)


@then("the model answered the short prompt")
def answered_the_short_prompt(world: dict) -> None:
    assert world["texts"]
    assert all("in five words" in text for text in world["texts"])


@then(parsers.parse('the report names the prompt "{name}" and a hash'))
def report_names_a_custom_prompt(world: dict, name: str) -> None:
    label = _report(world)["prompt"]
    assert label.startswith(name) and len(label) == len(name) + 12


@then(parsers.parse('the report names the prompt "{name}"'))
def report_names_the_prompt(world: dict, name: str) -> None:
    assert _report(world)["prompt"] == name


@then(parsers.parse("the model was called {count:d} times"))
def model_calls(world: dict, count: int) -> None:
    assert _report(world)["usage"]["calls"] == count
    assert len(world["texts"]) == count


@then(parsers.parse('it fails and names "{key}"'))
def fails_and_names(world: dict, key: str) -> None:
    assert f"{key}:" in world["error"]


@then(parsers.parse('the error says "{message}"'))
def error_says(world: dict, message: str) -> None:
    assert message in world["error"]


# init


@given("an empty folder")
def an_empty_folder(world: dict) -> None:
    world["folder"] = world["tmp"] / "new"
    world["folder"].mkdir()


@given(parsers.parse("a page whose sidematter holds a context under {key}"))
def a_page_with_a_context(world: dict, key: str) -> None:
    an_empty_folder(world)
    entry: dict = {"context": "about a"}
    if key == "retrieval.context":
        entry = {"retrieval": entry}
    (world["folder"] / "a.md").write_text("# A\n", encoding="utf-8")
    (world["folder"] / "a.md.sidematter.yaml").write_text(
        yaml.safe_dump({"sections": {"a": entry}}), encoding="utf-8"
    )


@when("init runs")
def init_runs(world: dict) -> None:
    result = runner.invoke(app, ["init", str(world["folder"])])
    assert result.exit_code == 0, result.output
    world["manifest"] = world["folder"] / MANIFEST
    world["text"] = world["manifest"].read_text(encoding="utf-8")


@then("the manifest names each prompt key with its reference file, commented out")
def every_prompt_commented(world: dict) -> None:
    from duckdb_vectors.generation.prompts import PROMPTS

    assert "\n# prompts:\n" in world["text"] and "\nprompts:" not in world["text"]
    for key, entry in PROMPTS.items():
        assert f"#   {key}: {entry.file()}  # {entry.label}" in world["text"]
    world["loaded"] = load_manifest(world["manifest"], env={})
    assert world["loaded"].prompts.generate_section_context is None


@when("the generate-section-context line is uncommented")
def uncomment_context_line(world: dict) -> None:
    text = world["text"].replace("# prompts:", "prompts:")
    text = text.replace("#   generate-section-context:", "  generate-section-context:")
    world["manifest"].write_text(text, encoding="utf-8")
    world["loaded"] = load_manifest(world["manifest"], env={})
    assert world["loaded"].prompts.generate_section_context


@then(parsers.parse('annotate would name the prompt "{name}"'))
def annotate_would_name(world: dict, name: str) -> None:
    assert section_context_prompt(world["loaded"]).label == name


@then(parsers.parse('the manifest proposes "{projection}"'))
def manifest_proposes(world: dict, projection: str) -> None:
    assert f'- "{projection}"' in world["text"]
    assert "retrieval.context" not in world["text"]
