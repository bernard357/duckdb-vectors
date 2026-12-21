"""Steps of the SKOS concept scenarios in ``features/`` (issue #109)."""

import builtins
import json
import logging
import re
import shutil
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.annotation.skos import apply_subjects, stale_subjects
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.manifest import load_manifest
from duckdb_vectors.skos import SkosError, load_scheme
from duckdb_vectors.store import VectorStore

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"
KB = "urn:local:fixture:"
runner = CliRunner()

scenarios(
    str(FEATURES / "a-knowledge-base-starts-a-concept-scheme.feature"),
    str(FEATURES / "pages-are-annotated-with-concepts.feature"),
    str(FEATURES / "concepts-are-projected-into-the-embedded-text.feature"),
    str(FEATURES / "the-knowledge-base-is-a-graph.feature"),
    str(FEATURES / "a-broken-scheme-does-not-reach-the-embeddings.feature"),
)


def _names(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@pytest.fixture
def world(caplog, monkeypatch, tmp_path):
    pytest.importorskip("rdflib")
    caplog.set_level(logging.WARNING)
    monkeypatch.chdir(tmp_path)
    state: dict = {"caplog": caplog}
    yield state
    if "store" in state:
        state["store"].close()


def _files(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): path.read_text(encoding="utf-8")
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


# Knowledge bases


@given("a knowledge base with a manifest and no scheme")
def bare_kb(world: dict, tmp_path: Path) -> None:
    folder = tmp_path / "bare"
    folder.mkdir()
    (folder / ".duckdb-vectors.yaml").write_text(
        "# A knowledge base.\nversion: 1\nembeddings: hashing\n", encoding="utf-8"
    )
    world["pages"] = folder


@given(parsers.re(r'the file "(?P<name>[^"]+)" exists$'))
def file_exists(world: dict, name: str) -> None:
    (world["pages"] / name).write_text("kept: true\n", encoding="utf-8")


@given('the knowledge base "fixtures/skos"')
def skos_given(world: dict, skos_kb: Path) -> None:
    world["pages"] = skos_kb


@given('the knowledge base "fixtures/skos" without a scheme')
def skos_without_scheme(world: dict, skos_kb: Path) -> None:
    manifest = skos_kb / ".duckdb-vectors.yaml"
    data = yaml.safe_load(manifest.read_text())
    data.pop("skos")
    manifest.write_text(yaml.safe_dump(data))
    for name in (".skos.ttl", ".skos.yaml", "skos.ttl", "skos.yaml"):
        (skos_kb / name).unlink(missing_ok=True)
    world["pages"] = skos_kb


@given(
    parsers.re(r'the knowledge base "fixtures/skos" with the scheme "(?P<path>[^"]+)"$')
)
def skos_with_scheme(world: dict, skos_kb: Path, path: str) -> None:
    target = skos_kb / path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "fixtures" / "skos" / path, target)
    manifest = skos_kb / ".duckdb-vectors.yaml"
    manifest.write_text(manifest.read_text().replace(".skos.ttl", path))
    world["pages"] = skos_kb


@given(
    parsers.re(
        r'the front matter of "(?P<page>[^"]+)" sets the subject "(?P<name>[^"]+)"$'
    )
)
def front_matter_subject(world: dict, page: str, name: str) -> None:
    path = world["pages"] / page
    path.write_text(f"---\nskos:\n  subject: [{name}]\n---\n{path.read_text()}")


# Settings


@given(parsers.re(r'a manifest whose scheme is "(?P<name>[^"]+)"$'))
def manifest_scheme(world: dict, tmp_path: Path, name: str) -> None:
    folder = tmp_path / "manifest"
    folder.mkdir()
    path = folder / ".duckdb-vectors.yaml"
    path.write_text(f"version: 1\nskos:\n  scheme: {name}\n", encoding="utf-8")
    world["manifest"] = path


@given(parsers.re(r'the environment sets the scheme to "(?P<name>[^"]+)"$'))
def env_scheme(monkeypatch, name: str) -> None:
    monkeypatch.setenv("DUCKDB_VECTORS_SKOS_SCHEME", name)


@when(parsers.re(r'the settings resolve with the scheme flag "(?P<name>[^"]+)"$'))
def resolve_flag(world: dict, name: str) -> None:
    world["settings"] = Settings(skos_scheme=name, manifest=world["manifest"])


@when("the settings resolve")
def resolve_plain(world: dict) -> None:
    world["settings"] = Settings(manifest=world["manifest"])


@then(parsers.re(r'the scheme is "(?P<name>[^"]+)"$'))
def scheme_is(world: dict, name: str) -> None:
    assert world["settings"].skos_scheme == name


@then(parsers.re(r'the scheme is "(?P<name>[^"]+)" in the manifest folder$'))
def scheme_in_folder(world: dict, name: str) -> None:
    expected = (world["manifest"].parent / name).resolve()
    assert world["settings"].skos_scheme == str(expected)


# assess-skos


@when("assess-skos writes a blank scheme")
def assess_skos_template(world: dict) -> None:
    world["before"] = _files(world["pages"])
    world["result"] = runner.invoke(
        app, ["--manifest", str(world["pages"]), "assess-skos", "--template"]
    )


@then(
    parsers.re(
        r'"(?P<scheme>[^"]+)" and "(?P<policy>[^"]+)" are at the root of the '
        r"knowledge base$"
    )
)
def files_at_root(world: dict, scheme: str, policy: str) -> None:
    assert world["result"].exit_code == 0, world["result"].output
    assert (world["pages"] / scheme).is_file()
    assert (world["pages"] / policy).is_file()


@then(parsers.re(r'the manifest sets the scheme to "(?P<name>[^"]+)"$'))
def manifest_sets(world: dict, name: str) -> None:
    manifest = load_manifest(world["pages"])
    assert manifest.skos.scheme == str((world["pages"] / name).resolve())
    assert (
        "# A knowledge base." in (world["pages"] / ".duckdb-vectors.yaml").read_text()
    )


@then("the scheme parses")
def scheme_parses(world: dict) -> None:
    assert load_scheme(world["pages"] / ".skos.ttl").check() == []


@then("it fails and changes no file")
def fails_unchanged(world: dict) -> None:
    assert world["result"].exit_code != 0
    assert _files(world["pages"]) == world["before"]


# Annotate


def _annotate(world: dict) -> int:
    path = world["pages"] / ".skos.ttl"
    if not path.is_file():
        return 0  # no scheme in use: annotate writes no subject
    return apply_subjects(world["pages"], load_scheme(path))


@when("annotate derives the subjects")
def annotate_subjects(world: dict) -> None:
    world["changed"] = _annotate(world)


@when("annotate derives the subjects again")
def annotate_again(world: dict) -> None:
    world["second"] = _annotate(world)


def _section(world: dict, page: str, path: str) -> dict:
    sections = read_sidematter(world["pages"] / page).get("sections") or {}
    return sections.get(path) or {}


@then(
    parsers.re(
        r'the sidematter of "(?P<page>[^"]+)" holds the subjects "(?P<names>[^"]+)" '
        r'for the section "(?P<path>[^"]+)"$'
    )
)
def holds_subjects(world: dict, page: str, names: str, path: str) -> None:
    assert _section(world, page, path)["skos"]["subject"] == _names(names)


@then(
    parsers.re(
        r'the sidematter of "(?P<page>[^"]+)" holds no subject for the section '
        r'"(?P<path>[^"]+)"$'
    )
)
def holds_no_subject(world: dict, page: str, path: str) -> None:
    assert "skos" not in _section(world, page, path)


@then(parsers.re(r'the shared label "(?P<label>[^"]+)" is reported$'))
def shared_reported(world: dict, label: str) -> None:
    assert f"match none: {label}" in world["caplog"].text


@then("the second run changes no file")
def second_unchanged(world: dict) -> None:
    assert world["second"] == 0


@when(
    parsers.re(r'the label "(?P<old>[^"]+)" is renamed "(?P<new>[^"]+)" in the scheme$')
)
def rename_label(world: dict, old: str, new: str) -> None:
    path = world["pages"] / ".skos.ttl"
    path.write_text(path.read_text().replace(f'"{old}"@en', f'"{new}"@en'))


def _stale(world: dict) -> list[str]:
    return stale_subjects(world["pages"], load_scheme(world["pages"] / ".skos.ttl"))


@then(parsers.re(r'annotate --check lists "(?P<page>[^"]+)"$'))
def check_lists(world: dict, page: str) -> None:
    assert _stale(world) == [page]


@then("after annotate runs again, annotate --check lists nothing")
def check_clean(world: dict) -> None:
    _annotate(world)
    assert _stale(world) == []


# Index


def _index(world: dict, manifest: str = ".duckdb-vectors.yaml") -> None:
    if "store" in world:
        world["store"].close()
    settings = Settings(manifest=world["pages"] / manifest)
    store = VectorStore(settings=settings)
    world["store"] = store
    try:
        world["report"] = index_folder(store, world["pages"], recursive=True)
    except SkosError as error:
        world["error"] = error


@when("the knowledge base is indexed")
def index_kb(world: dict) -> None:
    _index(world)


@when(parsers.re(r'the knowledge base is indexed with the manifest "(?P<name>[^"]+)"$'))
def index_with(world: dict, name: str) -> None:
    _index(world, name)


@when("the pages are chunked")
def chunk_pages(world: dict) -> None:
    chunker = resolve_chunker("composite")
    try:
        world["chunks"] = list(chunker.chunk_folder(world["pages"]))
    finally:
        chunker.end_indexing()


def _chunks(world: dict) -> list:
    if "chunks" in world:
        return world["chunks"]
    return world["store"].list_vectors()


def _chunk(world: dict, path: str):
    found = [c for c in _chunks(world) if c.metadata.get("section_path") == path]
    assert found, path
    return found[0]


@then('no chunk comes from ".skos.ttl" or ".skos.yaml"')
def no_scheme_chunks(world: dict) -> None:
    sources = {local_path(chunk.locator) for chunk in _chunks(world)}
    assert sources and not sources & {".skos.ttl", ".skos.yaml"}


@then(
    parsers.re(
        r'the chunk of "(?P<path>[^"]+)" carries the subjects "(?P<names>[^"]+)"$'
    )
)
def carries_subjects(world: dict, path: str, names: str) -> None:
    assert _chunk(world, path).metadata["skos"]["subject"] == _names(names)


@then(
    parsers.re(
        r'the chunk of "(?P<path>[^"]+)" resolves the (?P<kind>labels|broader|'
        r'narrower|related) "(?P<names>[^"]+)"$'
    )
)
def resolves(world: dict, path: str, kind: str, names: str) -> None:
    assert _chunk(world, path).metadata["skos"][kind] == _names(names)


@then(parsers.re(r'no chunk resolves the label "(?P<label>[^"]+)"$'))
def no_label(world: dict, label: str) -> None:
    for chunk in _chunks(world):
        assert label not in chunk.metadata.get("skos", {}).get("labels", [])


@then("no chunk resolves a label")
def no_labels(world: dict) -> None:
    assert not any("labels" in c.metadata.get("skos", {}) for c in _chunks(world))


def _embedded(world: dict, path: str) -> str:
    return world["store"].embedded_texts([_chunk(world, path)])[0]


@then(
    parsers.re(r'the embedded text of "(?P<path>[^"]+)" starts with "(?P<text>[^"]+)"$')
)
def starts_with(world: dict, path: str, text: str) -> None:
    assert _embedded(world, path).startswith(text + "\n\n")


@then(
    parsers.re(r'the embedded text of "(?P<path>[^"]+)" ends with "(?P<text>[^"]+)"$')
)
def ends_with(world: dict, path: str, text: str) -> None:
    assert _embedded(world, path).endswith("\n" + text)


@then(
    parsers.re(
        r'the embedded text of "(?P<path>[^"]+)" holds the line "(?P<line>[^"]+)" '
        r"after the body$"
    )
)
def line_after(world: dict, path: str, line: str) -> None:
    chunk = _chunk(world, path)
    _, _, tail = _embedded(world, path).partition(chunk.text)
    assert line in tail.splitlines()


@then(parsers.re(r"(?P<count>\d+) chunks? (?:is|are) embedded again$"))
def embedded_again(world: dict, count: str) -> None:
    assert world["report"].embedded == int(count)


@then(parsers.re(r'the unknown subject "(?P<name>[^"]+)" is reported$'))
def unknown_reported(world: dict, name: str) -> None:
    assert f"subjects not in the SKOS scheme: {name}" in world["caplog"].text


# Graph


def _rows(world: dict, sql: str, params: list | None = None) -> list[tuple]:
    return world["store"]._con.execute(sql, params or []).fetchall()


@then(parsers.re(r'the table "(?P<table>[^"]+)" has (?P<count>\d+) rows$'))
def table_rows(world: dict, table: str, count: str) -> None:
    assert _rows(world, f"SELECT count(*) FROM {table}")[0][0] == int(count)


@then(
    parsers.re(
        r'the table "chunk_subjects" links "(?P<path>[^"]+)" to "(?P<names>[^"]+)"$'
    )
)
def table_links(world: dict, path: str, names: str) -> None:
    chunk_id = _chunk(world, path).chunk_id
    rows = _rows(world, "SELECT iri FROM chunk_subjects WHERE chunk_id = ?", [chunk_id])
    expected = {name.replace("kb:", KB) for name in _names(names)}
    assert {row[0] for row in rows} == expected


@then(
    parsers.re(
        r'the chunks below "(?P<name>[^"]+)" include "(?P<first>[^"]+)" and '
        r'"(?P<second>[^"]+)"$'
    )
)
def chunks_below(world: dict, name: str, first: str, second: str) -> None:
    rows = _rows(
        world,
        """
        WITH RECURSIVE expanded(iri, depth) AS (
          SELECT ?, 0
          UNION
          SELECT e.from_iri, x.depth + 1
          FROM concept_edges e JOIN expanded x ON e.to_iri = x.iri
          WHERE e.kind = 'broader' AND x.depth < 3
        )
        SELECT DISTINCT c.metadata->>'$.section_path'
        FROM chunk_subjects s
        JOIN expanded x ON s.iri = x.iri
        JOIN chunks c USING (chunk_id)
        """,
        [name.replace("kb:", KB)],
    )
    found = {row[0] for row in rows}
    assert {first, second} <= found


@when(
    parsers.re(
        r'the page "(?P<page>[^"]+)" is removed and the knowledge base is indexed '
        r"again$"
    )
)
def remove_page(world: dict, page: str) -> None:
    (world["pages"] / page).unlink()
    (world["pages"] / f"{page}.sidematter.yaml").unlink(missing_ok=True)
    _index(world)


@then(parsers.re(r'the table "chunk_subjects" has no row for "(?P<page>[^"]+)"$'))
def no_rows_for(world: dict, page: str) -> None:
    rows = _rows(world, "SELECT chunk_id FROM chunk_subjects")
    assert rows and not [row for row in rows if row[0].startswith(page)]


@when(parsers.re(r'graph runs with the format "(?P<format>[^"]+)"$'))
def run_graph(world: dict, format: str) -> None:
    world.pop("store").close()
    world["result"] = runner.invoke(
        app, ["--manifest", str(world["pages"]), "graph", "--format", format]
    )
    assert world["result"].exit_code == 0, world["result"].output


@then(parsers.re(r'the output starts with "(?P<text>[^"]+)"$'))
def output_starts(world: dict, text: str) -> None:
    assert world["result"].stdout.startswith(text)


def _node(output: str, label: str) -> str:
    match = re.search(rf'^\s+(\w+)\[/?"{re.escape(label)}"/?\]$', output, re.M)
    assert match, label
    return match.group(1)


@then(
    parsers.re(r'the output has an arrow from "(?P<high>[^"]+)" to "(?P<low>[^"]+)"$')
)
def output_arrow(world: dict, high: str, low: str) -> None:
    out = world["result"].stdout
    assert f"{_node(out, high)} --> {_node(out, low)}" in out


@then(parsers.re(r'the output links "(?P<page>[^"]+)" to "(?P<label>[^"]+)"$'))
def output_link(world: dict, page: str, label: str) -> None:
    out = world["result"].stdout
    assert f"{_node(out, page)} -.-> {_node(out, label)}" in out


def _turtle(world: dict):
    import rdflib

    return rdflib, rdflib.Graph().parse(data=world["result"].stdout, format="turtle")


@then(parsers.re(r"the output parses as Turtle with (?P<count>\d+) concepts$"))
def turtle_concepts(world: dict, count: str) -> None:
    rdflib, graph = _turtle(world)
    concept = rdflib.URIRef("http://www.w3.org/2004/02/skos/core#Concept")
    assert len(set(graph.subjects(rdflib.RDF.type, concept))) == int(count)


@then(
    parsers.re(
        r'the output has a subject triple from "(?P<page>[^"]+)" to "(?P<name>[^"]+)"$'
    )
)
def turtle_subject(world: dict, page: str, name: str) -> None:
    rdflib, graph = _turtle(world)
    triple = (
        rdflib.URIRef(f"{KB}page/{page}"),
        rdflib.URIRef("http://purl.org/dc/terms/subject"),
        rdflib.URIRef(name.replace("kb:", KB)),
    )
    assert triple in graph


# A broken scheme


@given(parsers.re(r'the scheme "(?P<path>[^"]+)"$'))
def given_scheme(world: dict, path: str) -> None:
    world["scheme"] = str(ROOT / path)


@when("assess-skos --check runs")
def run_check(world: dict) -> None:
    world["result"] = runner.invoke(
        app, ["assess-skos", "--check", "--skos-scheme", world["scheme"]]
    )


@then(parsers.re(r"it exits with status (?P<code>\d+)$"))
def exits_with(world: dict, code: str) -> None:
    assert world["result"].exit_code == int(code), world["result"].output


@then(parsers.re(r'the output mentions "(?P<text>[^"]+)"$'))
def output_mentions(world: dict, text: str) -> None:
    assert text in world["result"].output


@then(parsers.re(r'it fails with a message naming "(?P<name>[^"]+)"$'))
def fails_naming(world: dict, name: str) -> None:
    assert name in str(world["error"])


@when("status runs")
def run_status(world: dict) -> None:
    result = runner.invoke(app, ["--manifest", str(world["pages"]), "status"])
    assert result.exit_code == 0, result.output
    world["status"] = json.loads(result.stdout)


@then(parsers.re(r"the status reports (?P<count>\d+) concepts and no finding$"))
def status_reports(world: dict, count: str) -> None:
    assert world["status"]["skos"]["concepts"] == int(count)
    assert world["status"]["skos"]["findings"] == []


@given("the Turtle parser is not installed")
def no_rdflib(monkeypatch) -> None:
    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "rdflib":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)


@when("a scheme is loaded")
def load_any(world: dict) -> None:
    try:
        load_scheme(ROOT / "fixtures" / "skos" / ".skos.ttl")
    except SkosError as error:
        world["error"] = error


@then(parsers.re(r'it fails with a message naming the "(?P<extra>[^"]+)" extra$'))
def names_extra(world: dict, extra: str) -> None:
    assert f"duckdb-vectors[{extra}]" in str(world["error"])
