"""Steps of the annotations federation scenarios in ``features/`` (issue #110).

Each scenario works on a copy of a fixture under ``tmp_path``, with an offline
manifest: the ``hashing`` embedder and, when a step asks for one, the ``fake``
annotation model. Commands run in-process through Typer's runner, the skill
scripts and the benchmark as an agent runs them.
"""

import ast
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.annotation.documents import documents, pages
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.cli import app
from duckdb_vectors.evaluation.reference import (
    ReferenceError,
    ReferenceSet,
    load_reference_set,
)
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.store import VectorStore
from duckdb_vectors.tagging import parse_tag_field, project_placed, projected_text

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"
DOCUMENTATION = ROOT / "documentation"
SKILLS = ROOT / "skills"
REFERENCE = ROOT / "fixtures" / "evaluation" / "tagged" / "reference-set.yaml"
VOCABULARIES = (".skos.ttl", ".skos.yaml", ".topics.yaml")
OFFLINE = "version: 1\nembeddings: local:hashing\n"
runner = CliRunner()

sys.path.insert(0, str(ROOT / "scripts"))

import docs_site  # noqa: E402

from scripts import benchmark_annotations  # noqa: E402

scenarios(
    str(FEATURES / "a-collection-proposes-its-own-vocabulary.feature"),
    str(FEATURES / "sections-carry-the-topics-of-the-collection.feature"),
    str(FEATURES / "free-annotations-need-no-model.feature"),
    str(FEATURES / "verified-questions-travel-with-the-corpus.feature"),
    str(FEATURES / "a-campaign-measures-every-projection.feature"),
    str(FEATURES / "one-page-says-which-annotation-to-try.feature"),
    str(FEATURES / "agents-annotate-and-evaluate-with-skills.feature"),
    str(FEATURES / "a-benchmark-repeats-the-campaign.feature"),
)


class Outcome:
    """The exit status and the text of a command, a script or the benchmark."""

    def __init__(self, status: int, output: str) -> None:
        self.status = status
        self.output = output


def _names(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _files(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def _expand(world: dict, text: str) -> str:
    """Fill the paths of a command line with ``/``, which ``shlex`` keeps on Windows."""
    return text.format(
        kb=world["kb"].as_posix(),
        reference=REFERENCE.as_posix(),
        results=(world["tmp"] / "results").as_posix(),
        root=ROOT.as_posix(),
    )


def _manifest(world: dict) -> Path:
    return world["kb"] / ".duckdb-vectors.yaml"


def _sections(world: dict, page: str) -> dict:
    return read_sidematter(world["kb"] / page).get("sections", {})


def _work(world: dict) -> Path:
    return world["kb"] / ".duckdb-vectors"


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    return {"tmp": tmp_path}


# Copies, manifests and edits


@given(parsers.re(r'a copy of "(?P<fixture>[^"]+)"$'))
def a_copy(world: dict, fixture: str) -> None:
    kb = world["tmp"] / "kb"
    shutil.copytree(ROOT / fixture, kb)
    if not (kb / ".duckdb-vectors.yaml").exists():
        (kb / ".duckdb-vectors.yaml").write_text(OFFLINE, encoding="utf-8")
    world["kb"] = kb
    world["before"] = _files(kb)


@given(parsers.re(r'the vocabulary files of the documentation in "(?P<folder>[^"]+)"$'))
def vocabulary_files(world: dict, folder: str) -> None:
    for name in VOCABULARIES:
        shutil.copy(DOCUMENTATION / name, world["kb"] / folder / name)


@given(parsers.re(r'the manifest sets the model "(?P<model>[^"]+)"$'))
@when(parsers.re(r'the manifest sets the model "(?P<model>[^"]+)"$'))
def manifest_model(world: dict, model: str) -> None:
    data = yaml.safe_load(_manifest(world).read_text(encoding="utf-8"))
    data["annotation"] = {"model": model}
    _manifest(world).write_text(yaml.safe_dump(data), encoding="utf-8")


@when(parsers.re(r'the file "(?P<name>[^"]+)" is removed$'))
def remove_file(world: dict, name: str) -> None:
    (world["kb"] / name).unlink()


@when(
    parsers.re(
        r'the label "(?P<old>[^"]+)" of "(?P<name>[^"]+)" becomes "(?P<new>[^"]+)"$'
    )
)
def relabel(world: dict, old: str, name: str, new: str) -> None:
    path = world["kb"] / name
    text = path.read_text(encoding="utf-8")
    assert f"label: {old}\n" in text
    path.write_text(text.replace(f"label: {old}\n", f"label: {new}\n"), "utf-8")


# Commands


@when(parsers.re(r'duckdb-vectors runs "(?P<args>[^"]+)"$'))
def run_command(world: dict, args: str) -> None:
    result = runner.invoke(
        app,
        ["--manifest", str(_manifest(world)), *shlex.split(_expand(world, args))],
    )
    world["outcome"] = Outcome(result.exit_code, result.output)


@when(
    parsers.re(
        r'the skill script "(?P<skill>[^/"]+)/(?P<name>[^"]+)" '
        r'runs with "(?P<args>[^"]+)"$'
    )
)
def run_script(world: dict, skill: str, name: str, args: str) -> None:
    done = subprocess.run(
        [
            sys.executable,
            str(SKILLS / skill / "scripts" / name),
            *shlex.split(_expand(world, args)),
        ],
        capture_output=True,
        text=True,
        cwd=world["kb"],
        check=False,
    )
    world["outcome"] = Outcome(done.returncode, done.stdout + done.stderr)


@then(parsers.re(r"it exits with status (?P<status>\d+)$"))
def exits_with(world: dict, status: str) -> None:
    outcome = world["outcome"]
    assert outcome.status == int(status), outcome.output


@then("it exits with an error")
def exits_with_error(world: dict) -> None:
    assert world["outcome"].status != 0, world["outcome"].output


@then(parsers.re(r'the output says "(?P<text>[^"]+)"$'))
def output_says(world: dict, text: str) -> None:
    assert text in world["outcome"].output, world["outcome"].output


# Files


@then(parsers.re(r'the file "(?P<name>[^"]+)" equals "(?P<expected>[^"]+)"$'))
def file_equals(world: dict, name: str, expected: str) -> None:
    actual = (world["kb"] / name).read_text(encoding="utf-8")
    assert actual == (ROOT / expected).read_text(encoding="utf-8")


@then(parsers.re(r'the file "(?P<name>[^"]+)" is unchanged$'))
def file_unchanged(world: dict, name: str) -> None:
    assert (world["kb"] / name).read_bytes() == world["before"][name]


@then(parsers.re(r'the file "(?P<name>[^"]+)" has changed$'))
def file_changed(world: dict, name: str) -> None:
    assert (world["kb"] / name).read_bytes() != world["before"][name]


@then(parsers.re(r'the file "(?P<name>[^"]+)" does not exist$'))
def file_absent(world: dict, name: str) -> None:
    assert not (world["kb"] / name).exists()


@then(parsers.re(r'the file "(?P<name>[^"]+)" holds (?P<count>\d+) topics$'))
def holds_topics(world: dict, name: str, count: str) -> None:
    data = yaml.safe_load((world["kb"] / name).read_text(encoding="utf-8"))
    assert len(data["topics"]) == int(count)


# Index and page lists


@when(parsers.re(r'the folder "(?P<folder>[^"]+)" is indexed$'))
def index(world: dict, folder: str) -> None:
    store = VectorStore(db_path=str(world["tmp"] / "kb.duckdb"), backend="hashing")
    index_folder(store, world["kb"] / folder)
    world["sources"] = {Path(chunk.source).name for chunk in store.list_vectors()}
    store.close()


@then("no chunk comes from a vocabulary file")
def no_vocabulary_chunk(world: dict) -> None:
    assert world["sources"]
    assert not world["sources"] & set(VOCABULARIES)


@then(
    parsers.re(r'the pages of the folder "(?P<folder>[^"]+)" are "(?P<names>[^"]+)"$')
)
def pages_are(world: dict, folder: str, names: str) -> None:
    path = world["kb"] / folder
    listed = {item.name for item in [*pages(path), *documents(path)]}
    assert listed == set(_names(names))


# Sidematter and chunks


@then(
    parsers.re(
        r'the section "(?P<section>[^"]+)" of "(?P<page>[^"]+)" has the topics '
        r'"(?P<topics>[^"]+)"$'
    )
)
def section_topics(world: dict, section: str, page: str, topics: str) -> None:
    assert _sections(world, page)[section]["topics"] == _names(topics)


@then(
    parsers.re(
        r'the section "(?P<section>[^"]+)" of "(?P<page>[^"]+)" has breadcrumbs$'
    )
)
def section_breadcrumbs(world: dict, section: str, page: str) -> None:
    assert _sections(world, page)[section]["breadcrumbs"]


@then(parsers.re(r'no section of "(?P<page>[^"]+)" has topics$'))
def no_section_topics(world: dict, page: str) -> None:
    assert not any("topics" in entry for entry in _sections(world, page).values())


@then(parsers.re(r'no section of "(?P<page>[^"]+)" has a context$'))
def no_section_context(world: dict, page: str) -> None:
    sections = _sections(world, page)
    assert sections
    assert not any("retrieval" in entry for entry in sections.values())


@then(
    parsers.re(r'every chunk of "(?P<page>[^"]+)" has the topics "(?P<topics>[^"]+)"$')
)
def chunk_topics(world: dict, page: str, topics: str) -> None:
    chunks = MarkdownChunker().chunk_file(world["kb"] / page)
    assert chunks
    for chunk in chunks:
        assert chunk.metadata["topics"] == _names(topics)


@then(
    parsers.re(
        r'the chunks of "(?P<folder>[^"]+)" projected with "(?P<field>[^"]+)" read '
        r'as "(?P<expected>[^"]+)"$'
    )
)
def chunks_read_as(world: dict, folder: str, field: str, expected: str) -> None:
    fields = [parse_tag_field(field)]
    blocks = []
    for page in pages(world["kb"] / folder):
        for chunk in MarkdownChunker().chunk_file(page):
            prefix, suffix = project_placed([chunk.metadata], fields, [])
            text = projected_text(chunk.text, prefix[0], suffix[0])
            blocks.append(f"===== {chunk.metadata['section_path']}\n{text}")
    assert "\n".join(blocks) + "\n" == (ROOT / expected).read_text(encoding="utf-8")


# Reference sets


@then("the questions of the work folder keep the split of the reference set")
def split_kept(world: dict) -> None:
    validation = json.loads((_work(world) / "validation.json").read_text("utf-8"))
    expected = {q.id: q.split for q in load_reference_set(REFERENCE).questions}
    assert {item["id"]: item["split"] for item in validation["items"]} == expected


@then(parsers.re(r'the reference set "(?P<name>[^"]+)" has the digest of the fixture$'))
def same_digest(world: dict, name: str) -> None:
    exported = load_reference_set(world["kb"] / name)
    assert exported.digest() == load_reference_set(REFERENCE).digest()


@when("the split of the work folder is removed")
def remove_split(world: dict) -> None:
    path = _work(world) / "validation.json"
    validation = json.loads(path.read_text("utf-8"))
    validation.pop("split", None)
    for item in validation["items"]:
        item.pop("split", None)
    path.write_text(json.dumps(validation), "utf-8")


@given("the reference set of the fixture")
def reference_data(world: dict) -> None:
    world["data"] = yaml.safe_load(REFERENCE.read_text(encoding="utf-8"))


def _digest(data: dict) -> str:
    return ReferenceSet.model_validate(data).digest()


@then(
    "its digest is unchanged when the questions are reversed and the provenance "
    "replaced"
)
def digest_ignores_order(world: dict) -> None:
    data = world["data"]
    other = {
        **data,
        "questions": list(reversed(data["questions"])),
        "provenance": {"other": "a different note"},
    }
    assert _digest(other) == _digest(data)


@then("its digest changes when a grade changes")
def digest_follows_grades(world: dict) -> None:
    data = yaml.safe_load(REFERENCE.read_text(encoding="utf-8"))
    evidence = data["questions"][0]["evidence"][0]
    evidence["grade"] = 1 if evidence["grade"] == 2 else 2
    assert _digest(data) != _digest(world["data"])


@when(parsers.re(r"it is broken by (?P<change>.+)$"))
def break_set(world: dict, change: str) -> None:
    data = world["data"]
    first = data["questions"][0]
    if change == "an unrated question":
        first["valid"] = None
    elif change == "a question with no golden":
        first["valid"] = True
        first["evidence"] = [{"chunk": "pricing.md:0", "grade": 0}]
    elif change == "a repeated id":
        data["questions"][1]["id"] = first["id"]
    elif change == "an undeclared stratum":
        first["stratum"] = "undeclared"
    elif change == "a split named later":
        first["split"] = "later"
    elif change == "no licence":
        data.pop("licence")
    else:
        raise AssertionError(change)
    path = world["tmp"] / "broken.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    world["broken"] = path


@then(parsers.re(r'loading it fails with "(?P<message>[^"]+)"$'))
def loading_fails(world: dict, message: str) -> None:
    with pytest.raises(ReferenceError, match=message):
        load_reference_set(world["broken"])


# Campaigns


def _scenarios(world: dict) -> Path:
    folder = world["tmp"] / "scenarios"
    folder.mkdir(exist_ok=True)
    return folder


@given(parsers.re(r'the scenarios "(?P<names>[^"]+)"$'))
def copy_scenarios(world: dict, names: str) -> None:
    for name in _names(names):
        source = ROOT / "fixtures" / "scenarios" / f"{name}.yaml"
        shutil.copy(source, _scenarios(world) / source.name)


@given(
    parsers.re(
        r'a scenario "(?P<name>[^"]+)" that sets the embeddings to "(?P<model>[^"]+)"$'
    )
)
def embedder_scenario(world: dict, name: str, model: str) -> None:
    text = f"version: 1\nembeddings: {model}\n"
    (_scenarios(world) / f"{name}.yaml").write_text(text, encoding="utf-8")


@when("the campaign runs")
def run_campaign(world: dict) -> None:
    run_command(
        world,
        f"evaluate-campaign --reference-set {REFERENCE.as_posix()} --scenarios "
        f"{_scenarios(world).as_posix()} --split all --results {{results}} "
        f"--index-dir {(world['tmp'] / 'indexes').as_posix()}",
    )


def _campaign(world: dict) -> dict:
    return json.loads((world["tmp"] / "results" / "campaign.json").read_text("utf-8"))


@then(
    parsers.re(
        r'the campaign counts (?P<count>\d+) tests corrected with "(?P<how>[^"]+)"$'
    )
)
def campaign_tests(world: dict, count: str, how: str) -> None:
    campaign = _campaign(world)
    assert campaign["tests"] == int(count) and campaign["correction"] == how


@then(
    "the campaign records the digests of the reference set, the manifests and the "
    "git state"
)
def campaign_digests(world: dict) -> None:
    campaign = _campaign(world)
    assert len(campaign["reference_set"]["digest"]) == 64
    assert all(len(row["manifest_digest"]) == 64 for row in campaign["scenarios"])
    assert "git" in campaign


@then(
    parsers.re(
        r'compare-results reads the result files of "(?P<first>[^"]+)" and '
        r'"(?P<second>[^"]+)"$'
    )
)
def compare(world: dict, first: str, second: str) -> None:
    rows = {row["name"]: row["result"] for row in _campaign(world)["scenarios"]}
    result = runner.invoke(app, ["compare-results", rows[first], rows[second]])
    assert result.exit_code == 0, result.output


@then("nothing was indexed")
def nothing_indexed(world: dict) -> None:
    indexes = world["tmp"] / "indexes"
    assert not indexes.exists() or not any(indexes.iterdir())


@then(parsers.re(r'the campaign records the digests of "(?P<names>[^"]+)"$'))
def vocabulary_digests(world: dict, names: str) -> None:
    recorded = _campaign(world)["vocabularies"]
    assert sorted(recorded) == sorted(_names(names))
    assert all(len(digest) == 64 for digest in recorded.values())


@then(parsers.re(r'the campaign lists "(?P<names>[^"]+)"$'))
def campaign_lists(world: dict, names: str) -> None:
    listed = [row["name"] for row in _campaign(world)["scenarios"]]
    assert listed == _names(names)


@then("the output names the digest of the reference set")
def names_digest(world: dict) -> None:
    digest = load_reference_set(REFERENCE).digest()
    assert digest in world["outcome"].output


# Documentation


@given("the sidebar of the documentation")
def sidebar(world: dict) -> None:
    world["sidebar"] = docs_site.read_sidebar(DOCUMENTATION)


@then(parsers.re(r'the group "(?P<group>[^"]+)" lists "(?P<stems>[^"]+)"$'))
def group_lists(world: dict, group: str, stems: str) -> None:
    found = [g for g in world["sidebar"] if g.text == group]
    assert len(found) == 1
    assert [item.stem for item in found[0].items] == _names(stems)


@then(parsers.re(r'the pages "(?P<stems>[^"]+)" say "(?P<text>[^"]+)"$'))
def pages_say(world: dict, stems: str, text: str) -> None:
    linked = docs_site.sidebar_stems(world["sidebar"])
    for stem in _names(stems):
        assert stem in linked
        page = (DOCUMENTATION / f"{stem}.md").read_text(encoding="utf-8")
        assert text in page.lower(), stem


# Skills


@given(parsers.re(r'the scripts of the skills "(?P<skills>[^"]+)"$'))
def skill_scripts(world: dict, skills: str) -> None:
    world["scripts"] = [
        path
        for skill in _names(skills)
        for path in sorted((SKILLS / skill / "scripts").glob("*.py"))
    ]


@then("each script imports only the standard library, yaml and duckdb_vectors")
def imports_only(world: dict) -> None:
    allowed = set(sys.stdlib_module_names) | {"yaml", "duckdb_vectors"}
    assert world["scripts"]
    for path in world["scripts"]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots = [(node.module or "").split(".")[0]]
            else:
                continue
            assert set(roots) <= allowed, (path.name, roots)


# Benchmark


@when(parsers.re(r'the annotation benchmark runs with "(?P<args>[^"]+)"$'))
def run_benchmark(world: dict, args: str, capsys) -> None:
    status = benchmark_annotations.main(
        [
            "--baseline",
            str(_manifest(world)),
            "--reference-set",
            str(REFERENCE),
            "--split",
            "all",
            "--results",
            str(world["tmp"] / "results"),
            "--index-dir",
            str(world["tmp"] / "indexes"),
            *shlex.split(args),
        ]
    )
    captured = capsys.readouterr()
    world["outcome"] = Outcome(status, captured.out + captured.err)


@then("nothing was written in the results")
def nothing_written(world: dict) -> None:
    assert not (world["tmp"] / "results").exists()
    nothing_indexed(world)


@then(parsers.re(r"the results hold (?P<count>\d+) campaigns$"))
def results_hold(world: dict, count: str) -> None:
    found = sorted((world["tmp"] / "results").glob("*/campaign.json"))
    assert len(found) == int(count)
