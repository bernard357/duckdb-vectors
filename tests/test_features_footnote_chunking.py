"""Steps of the chunking and footnote measure scenarios in ``features/`` (#103).

The notes of a section are derived by ``annotate`` since #108: their scenarios
are bound in ``test_features_section_attributes.py``.
"""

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
    str(FEATURES / "one-chunking-setting-everywhere.feature"),
    str(FEATURES / "measure-footnotes.feature"),
)


@pytest.fixture
def world() -> dict:
    return {}


@given(parsers.parse('the page "{path}"'))
def the_page(world: dict, path: str) -> None:
    world["text"] = (ROOT / path).read_text(encoding="utf-8")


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


@when("the sections are listed")
def list_sections(world: dict) -> None:
    chunker = MarkdownChunker()
    try:
        world["sections"] = [path for path, _, _ in chunker.sections(world["text"])]
        world["chunk_paths"] = {
            c.metadata["section_path"]
            for c in chunker.chunk(world["text"], "footnotes.md")
        }
    finally:
        chunker.end_indexing()


@then("the sections are those of the chunks")
def sections_of_chunks(world: dict) -> None:
    assert set(world["sections"]) == world["chunk_paths"]


@then(parsers.parse('a section has the path "{path}"'))
def has_section(world: dict, path: str) -> None:
    assert path in world["sections"]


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
