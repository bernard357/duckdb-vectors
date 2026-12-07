"""Steps of the footnote chunking scenarios in ``features/`` (issue #103)."""

import json
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.chunkers.footnotes import CALL
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.evaluation import evaluate as ev
from duckdb_vectors.evaluation import validation as v
from duckdb_vectors.generation import AnswerCache, Model
from duckdb_vectors.manifest import ManifestError, load_manifest

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"

scenarios(
    str(FEATURES / "a-footnote-travels-with-its-call.feature"),
    str(FEATURES / "one-chunking-setting-everywhere.feature"),
    str(FEATURES / "measure-footnotes.feature"),
)


@pytest.fixture
def world() -> dict:
    return {}


@given(parsers.parse('the page "{path}"'))
def the_page(world: dict, path: str) -> None:
    world["text"] = (ROOT / path).read_text(encoding="utf-8")


def _chunk(world: dict, mode: str, **options) -> None:
    chunker = MarkdownChunker(footnotes=mode, **options)
    try:
        world["chunks"] = chunker.chunk(world["text"], "footnotes.md")
    finally:
        chunker.end_indexing()


@when(parsers.parse('the page is chunked with footnotes "{mode}"'))
def chunked(world: dict, mode: str) -> None:
    _chunk(world, mode)


@when(
    parsers.parse(
        'the page is chunked with footnotes "{mode}" and {count:d} words per chunk'
    )
)
def chunked_small(world: dict, mode: str, count: int) -> None:
    _chunk(world, mode, target_words=count, overlap_words=5)


@when(
    parsers.parse(
        'the page is chunked with footnotes "{mode}" and notes of {count:d} words'
    )
)
def chunked_short_notes(world: dict, mode: str, count: int) -> None:
    _chunk(world, mode, note_words=count)


def _body(text: str) -> str:
    return text.split("\n\nNotes:\n", 1)[0]


def _trailer(text: str) -> str:
    parts = text.split("\n\nNotes:\n", 1)
    return parts[1] if len(parts) == 2 else ""


def _callers(world: dict, call: str) -> list:
    return [c for c in world["chunks"] if call in _body(c.text)]


@then(
    parsers.parse(
        'the chunk that calls "{call}" ends with a "{marker}" trailer holding "{token}"'
    )
)
def ends_with_trailer(world: dict, call: str, marker: str, token: str) -> None:
    chunk = _callers(world, call)[0]
    assert f"\n\n{marker}\n" in chunk.text
    assert token in _trailer(chunk.text)


@then(parsers.parse('{count:d} chunks hold "{token}"'))
def chunks_hold(world: dict, count: int, token: str) -> None:
    assert sum(token in c.text for c in world["chunks"]) == count


@then(parsers.parse('the chunk that calls "{call}" holds "{token}" once'))
def holds_once(world: dict, call: str, token: str) -> None:
    assert _callers(world, call)[0].text.count(token) == 1


@then(parsers.parse('the chunk that calls "{call}" holds "{first}" and "{second}"'))
def holds_both(world: dict, call: str, first: str, second: str) -> None:
    text = _callers(world, call)[0].text
    assert first in text and second in text


@then(parsers.parse('every chunk of the section "{title}" holds "{token}"'))
def section_holds(world: dict, title: str, token: str) -> None:
    chunks = [c for c in world["chunks"] if c.title == title]
    assert len(chunks) > 1
    assert all(token in c.text for c in chunks)


@then(parsers.parse('no chunk has the title "{title}"'))
def no_title(world: dict, title: str) -> None:
    assert all(c.title != title for c in world["chunks"])


@then(parsers.parse('a chunk still holds "{text}"'))
def still_holds(world: dict, text: str) -> None:
    assert any(text in _body(c.text) for c in world["chunks"])


@then(parsers.parse('no chunk has a trailer holding "{token}"'))
def no_trailer(world: dict, token: str) -> None:
    assert all(token not in _trailer(c.text) for c in world["chunks"])


@then(parsers.parse('the trailer line of "{call}" has {count:d} words of note'))
def trailer_words(world: dict, call: str, count: int) -> None:
    trailer = _trailer(_callers(world, call)[0].text)
    line = next(ln for ln in trailer.splitlines() if ln.startswith(call + ":"))
    assert len(line[len(call) + 1 :].split()) == count


@then("every definition stays in the chunks and no chunk has a Notes trailer")
def kept_in_place(world: dict) -> None:
    text = "\n".join(c.text for c in world["chunks"])
    for label in ("shared", "twice", "orphan", "long", "outer", "code", "head"):
        assert f"[^{label}]:" in text
    assert all("\nNotes:\n" not in c.text for c in world["chunks"])


@given(
    parsers.parse('a manifest with footnotes "{mode}" and note_words {count:d}'),
)
def manifest_with(world: dict, tmp_path: Path, mode: str, count: int) -> None:
    path = tmp_path / ".duckdb-vectors.yaml"
    path.write_text(
        f"version: 1\nchunking:\n  footnotes: {mode}\n  note_words: {count}\n",
        encoding="utf-8",
    )
    world["manifest"] = path


@given(parsers.parse('a manifest with the chunking key "{key}" set to "{value}"'))
def manifest_unknown(world: dict, tmp_path: Path, key: str, value: str) -> None:
    path = tmp_path / ".duckdb-vectors.yaml"
    path.write_text(f"version: 1\nchunking:\n  {key}: {value}\n", encoding="utf-8")
    world["manifest"] = path


@when("the manifest is loaded")
def load(world: dict) -> None:
    try:
        world["loaded"] = load_manifest(world["manifest"], env={})
    except ManifestError as error:
        world["error"] = str(error)


@then(parsers.parse('the chunker spec is "{spec}"'))
def chunker_spec(world: dict, spec: str) -> None:
    assert world["loaded"].chunking.spec() == spec


@then(parsers.parse('loading fails and names "{key}"'))
def loading_fails(world: dict, key: str) -> None:
    assert key in world["error"]


@when(parsers.parse('the sections are listed with footnotes "{mode}"'))
def list_sections(world: dict, mode: str) -> None:
    chunker = MarkdownChunker(footnotes=mode)
    try:
        world["sections"] = [path for path, _, _ in chunker.sections(world["text"])]
    finally:
        chunker.end_indexing()


@then(parsers.parse('no section has the path "{path}"'))
def no_section(world: dict, path: str) -> None:
    assert world["sections"]
    assert path not in world["sections"]


@given(parsers.parse('the page "{path}" in a knowledge base'))
def page_in_kb(world: dict, tmp_path: Path, path: str) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "footnotes.md").write_text(
        (ROOT / path).read_text(encoding="utf-8"), encoding="utf-8"
    )
    world["pages"] = pages
    world["work"] = tmp_path / "work"


@when(parsers.parse("{count:d} footnote questions are generated with the fake model"))
def generate(world: dict, count: int) -> None:
    from duckdb_vectors.evaluation.support import chunk_folder

    model = Model("fake")
    validation = v.ValidationSet(corpus="pages")
    world["chunks"] = chunk_folder(world["pages"])
    v.generate_footnote(
        validation,
        world["pages"],
        world["chunks"],
        model,
        AnswerCache(world["work"] / "cache", model.usage),
        count,
    )
    world["validation"] = validation


@then("the origin chunks of every footnote item hold a call and its definition")
def origin_chunks(world: dict) -> None:
    by_id = {c.chunk_id: c for c in world["chunks"]}
    items = [i for i in world["validation"].items if i.stratum == "footnote"]
    assert items
    for item in items:
        text = "\n".join(by_id[c].text for c in item.origin)
        labels = CALL.findall(text)
        assert any(f"[^{label}]:" in text for label in labels)


@given("a work folder with judged questions and a frozen split")
def judged_work(world: dict) -> None:
    validation = v.ValidationSet(corpus="pages")
    for index in range(4):
        validation.items.append(
            v.Item(
                id=f"footnote-{index}",
                text=f"question {index}",
                stratum="footnote",
                source=f"page-{index}.md",
                origin=[f"page-{index}.md:0"],
                pooled=[f"page-{index}.md:0"],
                grades={f"page-{index}.md:0": 2},
                golden=[f"page-{index}.md:0"],
            )
        )
    v.freeze_split(validation)
    world["source"] = validation


@when("its questions are imported into a new work folder")
def import_them(world: dict) -> None:
    world["copy"] = v.ValidationSet(corpus="pages")
    v.import_set(world["copy"], world["source"])


@then(
    "the new items have the same ids and split, and no pool, grades, golden or origin"
)
def imported(world: dict) -> None:
    source, copy = world["source"], world["copy"]
    assert [(i.id, i.split) for i in copy.items] == [
        (i.id, i.split) for i in source.items
    ]
    assert copy.split == source.split
    assert all(not (i.pooled or i.grades or i.golden or i.origin) for i in copy.items)


def _cache(folder: Path) -> Path:
    return folder / "cache" / "validation"


@given(parsers.parse("a work folder with {count:d} cached answers of the judge"))
def cached_work(world: dict, tmp_path: Path, count: int) -> None:
    source = tmp_path / "keep"
    _cache(source).mkdir(parents=True)
    for index in range(count):
        (_cache(source) / f"answer-{index}.json").write_text(
            json.dumps({"grade": 2}), encoding="utf-8"
        )
    world["source_folder"] = source


@given(
    parsers.parse(
        "a new work folder that already caches {count:d} of them with another answer"
    )
)
def partly_cached(world: dict, tmp_path: Path, count: int) -> None:
    target = tmp_path / "attach"
    _cache(target).mkdir(parents=True)
    for index in range(count):
        (_cache(target) / f"answer-{index}.json").write_text(
            json.dumps({"grade": 0}), encoding="utf-8"
        )
    world["target_folder"] = target


@when("its judge cache is copied into the new work folder")
def copy_judge_cache(world: dict) -> None:
    world["copied"] = v.copy_cache(world["source_folder"], world["target_folder"])


@then(parsers.parse("{count:d} answer is copied and the answer already cached is kept"))
def cache_copied(world: dict, count: int) -> None:
    assert world["copied"] == count
    cache = _cache(world["target_folder"])
    kept = json.loads((cache / "answer-0.json").read_text(encoding="utf-8"))
    copied = json.loads((cache / "answer-1.json").read_text(encoding="utf-8"))
    assert kept == {"grade": 0}
    assert copied == {"grade": 2}


def _result(items: list[str], scores: list[float]) -> dict:
    k = {"10": {"scores": scores, "ndcg_scores": scores}}
    return {
        "items": items,
        "item_strata": ["footnote"] * len(items),
        "conditions": {"baseline": {"vector": {"k": k}, "hybrid": {"k": k}}},
    }


@given(parsers.parse("two result files that share {count:d} items"))
def two_results(world: dict, count: int) -> None:
    world["base"] = _result(["a", "b", "c"], [0.0, 1.0, 0.0])
    world["other"] = _result(["b", "c", "d"], [1.0, 1.0, 0.0])
    world["shared"] = count


@when("they are compared")
def compared(world: dict) -> None:
    world["report"] = ev.compare_results(world["base"], world["other"])


@then("the comparison covers 2 queries for each shared condition")
def covers(world: dict) -> None:
    report = world["report"]
    assert report["shared_items"] == world["shared"]
    row = report["comparisons"]["baseline"]["vector"]["10"]["all"]
    assert row["queries"] == world["shared"]
    assert json.dumps(report)
