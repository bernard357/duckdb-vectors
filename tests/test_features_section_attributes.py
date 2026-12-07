"""Steps of the section attribute scenarios in ``features/`` (issue #108)."""

import json
import re
import shutil
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.annotation.sections import (
    apply_attributes,
    section_attributes,
    stale_attributes,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.evaluation import validation as v
from duckdb_vectors.evaluation.support import chunk_folder
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.manifest import ManifestError, load_manifest
from duckdb_vectors.store import VectorStore
from duckdb_vectors.tagging import parse_tag_fields, project_placed, projected_text

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"
FREE_TAGS = ROOT / "fixtures" / "free-tags"
runner = CliRunner()

scenarios(
    str(FEATURES / "a-footnote-travels-with-its-call.feature"),
    str(FEATURES / "breadcrumbs-follow-the-section-boundary.feature"),
    str(FEATURES / "attributes-are-placed-before-or-after-the-chunk.feature"),
    str(FEATURES / "old-settings-name-their-replacement.feature"),
    str(FEATURES / "a-scenario-is-a-manifest.feature"),
)


def _text(value: str) -> str:
    """A quoted feature value, with ``\\n`` read as a line break."""
    return value.replace("\\n", "\n")


@pytest.fixture
def world():
    state: dict = {}
    yield state
    if "store" in state:
        state["store"].close()


# Pages


@given(parsers.re(r'the page "(?P<path>[^"]+)"$'))
def the_page(world: dict, path: str) -> None:
    world["text"] = (ROOT / path).read_text(encoding="utf-8")


@given(parsers.re(r'the page "(?P<path>[^"]+)" in a knowledge base$'))
def page_in_kb(world: dict, tmp_path: Path, path: str) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    shutil.copy(ROOT / path, pages / Path(path).name)
    world["pages"] = pages
    world["text"] = (ROOT / path).read_text(encoding="utf-8")


@given(
    parsers.re(r'the page "(?P<path>[^"]+)" and its sidematter in a knowledge base$')
)
def page_and_sidematter(world: dict, tmp_path: Path, path: str) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    source = ROOT / path
    for file in source.parent.glob(f"{source.name}*"):
        shutil.copy(file, pages / file.name)
    world["pages"] = pages


# Annotate


def _derive(world: dict, depth: int) -> None:
    chunker = MarkdownChunker(max_depth=depth)
    try:
        world["attributes"] = section_attributes(world["text"], chunker)
    finally:
        chunker.end_indexing()
    if "pages" in world:
        apply_attributes(world["pages"], {"max_depth": depth})


@when("annotate derives the section attributes")
def derive(world: dict) -> None:
    _derive(world, 3)


@when(parsers.parse("annotate derives the section attributes at depth {depth:d}"))
def derive_at(world: dict, depth: int) -> None:
    _derive(world, depth)


@when("annotate writes the section attributes")
def write(world: dict) -> None:
    world["changed"] = apply_attributes(world["pages"])


def _notes(world: dict, path: str) -> str:
    return world["attributes"][path].get("notes", "")


@then(
    parsers.re(r'the notes of the section "(?P<path>[^"]+)" hold "(?P<token>[^"]+)"$')
)
def notes_hold(world: dict, path: str, token: str) -> None:
    assert token in _notes(world, path)


@then(
    parsers.re(
        r'the notes of the section "(?P<path>[^"]+)" hold "(?P<token>[^"]+)" once$'
    )
)
def notes_hold_once(world: dict, path: str, token: str) -> None:
    assert _notes(world, path).count(token) == 1


@then(
    parsers.re(
        r'the notes of the section "(?P<path>[^"]+)" hold '
        r'"(?P<first>[^"]+)" and "(?P<second>[^"]+)"$'
    )
)
def notes_hold_both(world: dict, path: str, first: str, second: str) -> None:
    notes = _notes(world, path)
    assert first in notes and second in notes


@then(
    parsers.re(
        r'the notes of the section "(?P<path>[^"]+)" start with "(?P<start>[^"]+)"$'
    )
)
def notes_start(world: dict, path: str, start: str) -> None:
    assert _notes(world, path).startswith(start)


@then(parsers.re(r'(?P<count>\d+) sections have notes holding "(?P<token>[^"]+)"$'))
def sections_hold(world: dict, count: str, token: str) -> None:
    found = [p for p, e in world["attributes"].items() if token in e.get("notes", "")]
    assert len(found) == int(count)


@then(parsers.re(r'no notes hold "(?P<token>[^"]+)"$'))
def no_notes_hold(world: dict, token: str) -> None:
    assert all(token not in e.get("notes", "") for e in world["attributes"].values())


@then(parsers.parse("the deepest breadcrumbs have {lines:d} lines"))
def deepest(world: dict, lines: int) -> None:
    counts = [len(e["breadcrumbs"].split("\n")) for e in world["attributes"].values()]
    assert max(counts) == lines


@then(parsers.re(r'a breadcrumb line is "(?P<line>[^"]+)"$'))
def breadcrumb_line(world: dict, line: str) -> None:
    lines = {
        item
        for entry in world["attributes"].values()
        for item in entry["breadcrumbs"].split("\n")
    }
    assert line in lines
    assert not any("[^" in item for item in lines)


@then(parsers.re(r'the sidematter holds no breadcrumbs for "(?P<path>[^"]+)"$'))
def no_breadcrumbs(world: dict, path: str) -> None:
    page = next(world["pages"].glob("*.md"))
    entry = read_sidematter(page)["sections"].get(path, {})
    assert "breadcrumbs" not in entry


@then(
    parsers.re(
        r'the chunks of "(?P<path>[^"]+)" carry the breadcrumbs "(?P<value>[^"]+)"$'
    )
)
def chunks_carry(world: dict, path: str, value: str) -> None:
    chunks = [
        c
        for c in MarkdownChunker().chunk_folder(world["pages"])
        if c.metadata["section_path"] == path
    ]
    assert chunks and {c.metadata["breadcrumbs"] for c in chunks} == {value}


@then("a second run changes no file")
def second_run(world: dict) -> None:
    assert world["changed"] == 1
    assert apply_attributes(world["pages"]) == 0
    assert stale_attributes(world["pages"]) == []


@then(parsers.parse("the check reports the page at depth {depth:d}"))
def check_reports(world: dict, depth: int) -> None:
    assert stale_attributes(world["pages"], {"max_depth": depth})


# Chunks and projection


@when("the page is chunked")
def chunked(world: dict) -> None:
    chunker = MarkdownChunker()
    try:
        world["chunks"] = chunker.chunk(world["text"], "page.md")
    finally:
        chunker.end_indexing()


@then(parsers.re(r'a chunk still holds "(?P<text>[^"]+)"$'))
def still_holds(world: dict, text: str) -> None:
    assert any(text in chunk.text for chunk in world["chunks"])


@then("no chunk ends with a Notes trailer")
def no_trailer(world: dict) -> None:
    assert all("\nNotes:\n" not in chunk.text for chunk in world["chunks"])


@when(
    parsers.re(
        r"the knowledge base is indexed in windows of (?P<words>\d+) words "
        r'with the suffix "(?P<spec>[^"]+)"$'
    )
)
def indexed_in_windows(world: dict, tmp_path: Path, words: str, spec: str) -> None:
    store = VectorStore(
        settings=Settings(
            db_path=str(tmp_path / "db.duckdb"), backend="hashing", suffix_fields=[spec]
        )
    )
    world["store"] = store
    chunker = MarkdownChunker(target_words=int(words), overlap_words=5)
    chunks = list(chunker.chunk_folder(world["pages"]))
    world["embedded"] = list(zip(chunks, store.embedded_texts(chunks), strict=True))


@then(
    parsers.re(
        r'every embedded window of the section "(?P<path>[^"]+)" '
        r'ends with notes holding "(?P<token>[^"]+)"$'
    )
)
def windows_end_with_notes(world: dict, path: str, token: str) -> None:
    windows = [t for c, t in world["embedded"] if c.metadata["section_path"] == path]
    assert len(windows) > 1
    for text in windows:
        body, _, notes = text.rpartition("\n\nnotes: ")
        assert body and token in notes


@given(
    parsers.re(
        r'a chunk "(?P<text>[^"]+)" with the metadata breadcrumbs '
        r'"(?P<crumbs>[^"]+)" and notes "(?P<notes>[^"]+)"$'
    )
)
def a_chunk(world: dict, text: str, crumbs: str, notes: str) -> None:
    world["chunk"] = (text, {"breadcrumbs": _text(crumbs), "notes": _text(notes)})


@when(
    parsers.re(
        r'it is projected with the prefix "(?P<prefix>[^"]+)" '
        r'and the suffix "(?P<suffix>[^"]+)"$'
    )
)
def projected(world: dict, prefix: str, suffix: str) -> None:
    text, metadata = world["chunk"]
    heads, tails = project_placed(
        [metadata], parse_tag_fields([prefix]), parse_tag_fields([suffix])
    )
    world["embedded_text"] = projected_text(text, heads[0], tails[0])


@then(parsers.re(r'the embedded text is "(?P<text>[^"]+)"$'))
def embedded_text(world: dict, text: str) -> None:
    assert world["embedded_text"] == _text(text)


@given(parsers.re(r'a manifest with the suffix "(?P<spec>[^"]+)"$'))
def manifest_with_suffix(world: dict, tmp_path: Path, spec: str) -> None:
    path = tmp_path / ".duckdb-vectors.yaml"
    path.write_text(f'version: 1\nsuffix:\n  fields: ["{spec}"]\n', encoding="utf-8")
    world["manifest"] = path


@given(parsers.re(r'the environment sets the suffix fields to "(?P<spec>[^"]+)"$'))
def environment_suffix(monkeypatch: pytest.MonkeyPatch, spec: str) -> None:
    monkeypatch.setenv("DUCKDB_VECTORS_SUFFIX_FIELDS", spec)


@when(parsers.re(r'the settings resolve with the suffix flag "(?P<spec>[^"]+)"$'))
def resolve_with_flag(world: dict, tmp_path: Path, spec: str) -> None:
    world["settings"] = Settings(
        db_path=str(tmp_path / "db.duckdb"),
        backend="hashing",
        suffix_fields=[spec],
        manifest=world["manifest"],
    )


@then(parsers.re(r'the suffix fields are "(?P<spec>[^"]+)"$'))
def suffix_fields(world: dict, spec: str) -> None:
    assert world["settings"].suffix_fields == [spec]


@when(
    parsers.re(
        r'the knowledge base is indexed with the suffix "(?P<spec>[^"]+)" and bm25$'
    )
)
def indexed_with_bm25(world: dict, tmp_path: Path, spec: str) -> None:
    store = VectorStore(
        settings=Settings(
            db_path=str(tmp_path / "db.duckdb"),
            backend="hashing",
            suffix_fields=[spec],
            bm25=True,
        )
    )
    world["store"] = store
    index_folder(store, world["pages"], recursive=True)


@then(
    parsers.re(
        r'a keyword search for "(?P<token>[^"]+)" '
        r'returns the section "(?P<path>[^"]+)"$'
    )
)
def keyword_search(world: dict, token: str, path: str) -> None:
    hits = world["store"].query(token, top_k=3, hybrid=True)
    assert path in {hit.chunk.metadata["section_path"] for hit in hits}


@then("the stored text of every chunk is raw")
def stored_raw(world: dict) -> None:
    chunks = world["store"].list_vectors()
    assert chunks and all("\n\nnotes: " not in chunk.text for chunk in chunks)


# Manifests and chunkers


@given(parsers.re(r'a manifest with "(?P<yaml>[^"]+)"$'))
def manifest_with(world: dict, tmp_path: Path, yaml: str) -> None:
    path = tmp_path / ".duckdb-vectors.yaml"
    path.write_text(f"version: 1\n{yaml}\n", encoding="utf-8")
    world["manifest"] = path


@when("the manifest is loaded")
def load(world: dict) -> None:
    try:
        world["loaded"] = load_manifest(world["manifest"], env={})
    except ManifestError as error:
        world["error"] = str(error)


@then(parsers.re(r'loading fails and names "(?P<key>[^"]+)"$'))
def loading_fails(world: dict, key: str) -> None:
    assert re.search(rf": {re.escape(key)}: ", world["error"])


@then(parsers.re(r'the error names "(?P<text>[^"]+)"$'))
def error_names(world: dict, text: str) -> None:
    assert text in world["error"]


@when(parsers.re(r'the chunker "(?P<spec>[^"]+)" is resolved$'))
def resolve(world: dict, spec: str) -> None:
    try:
        resolve_chunker(spec)
    except ValueError as error:
        world["error"] = str(error)


@then(parsers.re(r'resolving fails and names "(?P<text>[^"]+)"$'))
def resolving_fails(world: dict, text: str) -> None:
    assert text in world["error"]


# Scenarios


@given("a knowledge base with judged questions")
def judged_kb(world: dict, tmp_path: Path) -> None:
    pages = tmp_path / "pages"
    shutil.copytree(FREE_TAGS, pages)
    validation = v.ValidationSet(corpus="free")
    for index, chunk in enumerate(chunk_folder(pages)[:4]):
        validation.items.append(
            v.Item(
                id=f"q{index}",
                text=chunk.text[:60],
                stratum="local",
                golden=[chunk.chunk_id],
                grades={chunk.chunk_id: 2},
                split="test",
            )
        )
    v.save_set(tmp_path / "work", validation)
    world.update(pages=pages, work=tmp_path / "work", manifests={})


@given(
    parsers.re(
        r'a scenario manifest "(?P<name>[^"]+)" with the '
        r'(?P<place>prefix|suffix) "(?P<spec>[^"]+)"$'
    )
)
def scenario_manifest(world: dict, name: str, place: str, spec: str) -> None:
    path = world["work"].parent / "scenarios" / f"{name}.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        f"version: 1\npages: {world['pages']}\nwork: {world['work']}\n"
        f'embeddings: hashing\n{place}:\n  fields: ["{spec}"]\n',
        encoding="utf-8",
    )
    world["manifests"][name] = path


@when("evaluate-retrieval runs with each manifest")
def evaluate_each(world: dict) -> None:
    world["results"] = {}
    for name, path in world["manifests"].items():
        result = runner.invoke(
            app, ["--manifest", str(path), "evaluate-retrieval", "--top-k", "5"]
        )
        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout[result.stdout.index("{") :])
        world["results"][name] = Path(payload["results"])


@then(
    parsers.re(
        r'each result holds the conditions "(?P<first>[^"]+)" and "(?P<second>[^"]+)"$'
    )
)
def result_conditions(world: dict, first: str, second: str) -> None:
    for path in world["results"].values():
        report = json.loads(path.read_text(encoding="utf-8"))
        assert list(report["conditions"]) == [first, second]


@then(
    parsers.re(
        r'the result files are named after "(?P<first>[^"]+)" and "(?P<second>[^"]+)"$'
    )
)
def result_names(world: dict, first: str, second: str) -> None:
    for name in (first, second):
        assert f"-{name}-" in world["results"][name].name
    assert len(set(world["results"].values())) == 2


@then("compare-results pairs the two files")
def compare(world: dict) -> None:
    base, other = world["results"].values()
    result = runner.invoke(app, ["compare-results", str(base), str(other)])
    assert result.exit_code == 0, result.output


@when(parsers.re(r'evaluate-retrieval runs with "(?P<option>[^"]+)"$'))
def evaluate_with(world: dict, option: str) -> None:
    world["result"] = runner.invoke(app, ["evaluate-retrieval", option, "x"])


@then("the option is unknown")
def unknown_option(world: dict) -> None:
    assert world["result"].exit_code == 2
    assert "No such option" in world["result"].output
