"""Scenario evaluation (``duckdb-vectors evaluate-retrieval``)."""

from pathlib import Path

import pytest

from development.kb_testing import HASHING, fake_model
from duckdb_vectors.annotation import annotate as kb_context
from duckdb_vectors.evaluation import evaluate as kb_evaluate
from duckdb_vectors.evaluation import validation as kb_validation
from duckdb_vectors.evaluation.support import chunk_folder
from duckdb_vectors.generation import AnswerCache
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.store import VectorStore

FREE_TAGS = Path(__file__).parent.parent / "fixtures" / "free-tags"


class _CountingEmbedder:
    """Wraps the hashing embedder and counts the texts it is asked to embed."""

    def __init__(self) -> None:
        from duckdb_vectors.embedders.registry import resolve_embedder

        self._embedder = resolve_embedder("hashing")
        self.texts = 0

    @property
    def model_identifier(self) -> str:
        return self._embedder.model_identifier

    @property
    def dimensions(self) -> int:
        return self._embedder.dimensions

    def embed(self, texts):
        self.texts += len(texts)
        return self._embedder.embed(texts)


CONTEXT = kb_evaluate.Scenario(
    name="context", prefix_fields=["context: $.context"], bm25=True
)
FREE = kb_evaluate.Scenario(
    name="free",
    prefix_fields=["title: $.document.title"],
    suffix_fields=["path: $.document.path"],
)


def _items(chunks, count, strata=("all",)):
    return [
        kb_validation.Item(
            id=f"q{i}",
            text=chunk.text[:60],
            stratum=strata[i % len(strata)],
            golden=[chunk.chunk_id],
            grades={chunk.chunk_id: 2},
            split="test",
        )
        for i, chunk in enumerate(chunks[:count])
    ]


def test_evaluate_runs_the_scenario_against_the_baseline_per_stratum(kb, tmp_path):
    model = fake_model()
    kb_context.apply_contexts(
        kb,
        kb_context.contextualize_folder(
            kb, model, AnswerCache(tmp_path / "c", model.usage), workers=2
        ),
    )
    items = _items(chunk_folder(kb), 6, ("contextual", "local"))
    report = kb_evaluate.run_evaluation(kb, items, HASHING, CONTEXT, ks=(5, 10))
    assert list(report["conditions"]) == ["baseline", "scenario"]
    hybrid = report["versus_baseline"]["scenario"]["hybrid"]["10"]
    assert set(hybrid) == {"all", "contextual", "local"}
    assert hybrid["all"]["queries"] == 6
    assert "failure_reduction" in hybrid["all"]
    assert "failure" in kb_evaluate.summary(report, "10")


def test_the_conditions_are_the_baseline_then_the_scenario():
    conditions = kb_evaluate.conditions_for(CONTEXT)
    assert list(conditions) == ["baseline", "scenario"]
    assert conditions["baseline"].prefix_fields == []
    assert conditions["baseline"].bm25 is False
    assert conditions["scenario"] == CONTEXT


def test_evaluate_runs_on_a_folder_and_times_the_embedding():
    items = _items(chunk_folder(FREE_TAGS), 4)
    report = kb_evaluate.run_evaluation(
        FREE_TAGS, items, HASHING, FREE, ks=(5,), time_embedding=True
    )
    assert list(report["conditions"]) == ["baseline", "scenario"]
    for outcome in report["conditions"].values():
        assert outcome["embed_seconds"] >= 0


def test_evaluate_kept_indexes_are_reused_by_a_second_run(tmp_path):
    items = _items(chunk_folder(FREE_TAGS), 1)
    embedder = _CountingEmbedder()
    run = {
        "folder": FREE_TAGS,
        "items": items,
        "backend": HASHING,
        "scenario": FREE,
        "ks": (5,),
        "embedder": embedder,
        "index_dir": tmp_path / "index",
    }
    first = kb_evaluate.run_evaluation(**run)
    embedded = embedder.texts
    assert embedded > 0
    second = kb_evaluate.run_evaluation(**run)
    # Only the searches embed: one query per item, condition and mode.
    assert embedder.texts - embedded == len(items) * 2 * 2
    assert sorted(p.stem for p in (tmp_path / "index").glob("*.duckdb")) == [
        "hashing-baseline",
        "hashing-free",
    ]
    assert first["conditions"].keys() == second["conditions"].keys()
    kb_evaluate.run_evaluation(**{**run, "scenario": CONTEXT})
    assert len(list((tmp_path / "index").glob("*.duckdb"))) == 3


def test_two_scenarios_write_two_result_files_that_compare(tmp_path):
    work = tmp_path / "work"
    validation = kb_validation.ValidationSet(corpus="free")
    validation.items = _items(chunk_folder(FREE_TAGS), 4)
    kb_validation.save_set(work, validation)
    paths = []
    for scenario in (FREE, CONTEXT):
        report, path = kb_evaluate.evaluate_retrieval(
            FREE_TAGS, work, HASHING, scenario, top_k=(5,)
        )
        assert report["scenario"]["name"] == scenario.name
        assert f"-{scenario.name}-" in path.name
        paths.append(path)
    assert paths[0] != paths[1] and all(path.is_file() for path in paths)
    reports = [kb_evaluate.read_json(path) for path in paths]
    compared = kb_evaluate.compare_results(*reports)
    assert compared["base"]["scenario"] == "free"
    assert compared["other"]["scenario"] == "context"
    assert set(compared["comparisons"]) == {"baseline", "scenario"}
    row = compared["comparisons"]["scenario"]["hybrid"]["5"]
    assert set(row) == {"all"} and row["all"]["queries"] == 4


FOOTNOTES = Path(__file__).parent.parent / "fixtures" / "markdown" / "footnotes.md"
DEEP = "composite"
SHALLOW = "composite:max_depth=1"


def test_two_chunkings_are_judged_and_compared_on_the_same_questions(tmp_path):
    from duckdb_vectors.generation import Model

    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "footnotes.md").write_text(
        FOOTNOTES.read_text(encoding="utf-8"), encoding="utf-8"
    )
    model = Model("fake")
    cache = AnswerCache(tmp_path / "cache", model.usage)
    kb_validation.set_min_words(20)
    try:
        deep = kb_validation.ValidationSet(corpus="pages")
        kb_validation.generate_footnote(
            deep, pages, chunk_folder(pages, DEEP), model, cache, 10
        )
        kb_validation.generate_local(deep, chunk_folder(pages, DEEP), model, cache, 3)
    finally:
        kb_validation.set_min_words(60)
    kb_validation.freeze_split(deep, dev_share=0.0)
    shallow = kb_validation.ValidationSet(corpus="pages")
    kb_validation.import_set(shallow, deep)
    reports = []
    for validation, spec in ((deep, DEEP), (shallow, SHALLOW)):
        chunks = chunk_folder(pages, spec)
        kb_validation.pool(validation, chunks, [HASHING], depth=5)
        kb_validation.judge(validation, chunks, model, cache, workers=1)
        items = kb_evaluate.select_items(validation, "test", None)
        report = kb_evaluate.run_evaluation(
            pages, items, HASHING, kb_evaluate.Scenario(), ks=(5,), chunker_spec=spec
        )
        report["items"] = [item.id for item in items]
        report["item_strata"] = [item.stratum for item in items]
        reports.append(report)
    assert len(chunk_folder(pages, SHALLOW)) < len(chunk_folder(pages, DEEP))
    compared = kb_evaluate.compare_results(*reports)
    shared = set(reports[0]["items"]) & set(reports[1]["items"])
    assert compared["shared_items"] == len(shared) > 0
    row = compared["comparisons"]["baseline"]["hybrid"]["5"]["all"]
    assert row["queries"] == len(shared)
    assert set(compared["comparisons"]["baseline"]["hybrid"]["5"]) <= {
        "all",
        "footnote",
        "local",
    }


def test_compare_results_needs_shared_items():
    empty = {"items": ["a"], "conditions": {}}
    with pytest.raises(ValueError, match="share no item"):
        kb_evaluate.compare_results(empty, {"items": ["b"], "conditions": {}})


def test_summary_falls_back_to_the_largest_k_of_the_run():
    k = {"10": {"failure": 0.25}}
    report = {
        "conditions": {"baseline": {"vector": {"k": k}, "hybrid": {"k": k}}},
        "versus_baseline": {},
    }
    text = kb_evaluate.summary(report)
    assert "failure@10" in text and "0.250" in text


def test_a_scenario_with_a_scheme_projects_the_concepts(skos_kb, tmp_path):
    from duckdb_vectors.annotation.skos import apply_subjects
    from duckdb_vectors.embedders.registry import resolve_embedder
    from duckdb_vectors.skos import load_scheme

    scheme = skos_kb / ".skos.ttl"
    apply_subjects(skos_kb, load_scheme(scheme))
    scenario = kb_evaluate.Scenario(
        name="hierarchy",
        suffix_fields=["broader: $.skos.broader[*]"],
        bm25=True,
        skos_scheme=str(scheme),
    )
    store = kb_evaluate.open_index(
        skos_kb, tmp_path / "h.duckdb", HASHING, scenario, resolve_embedder(HASHING)
    )
    tags = store._connection.execute(
        "SELECT tags FROM chunks WHERE chunk_id = 'extensions.md:0'"
    ).fetchone()[0]
    store.close()
    assert "database" in tags


# Questions and answers at the root of the pages (#117)

TAGGED = Path(__file__).parent.parent / "fixtures" / "tagged"


@pytest.fixture
def tagged(tmp_path):
    import shutil

    pages = tmp_path / "tagged"
    shutil.copytree(TAGGED, pages)
    return pages


def test_the_file_at_the_root_of_the_pages_is_used_by_default(tagged, tmp_path):
    report, _ = kb_evaluate.evaluate_retrieval(
        tagged, tmp_path / "work", HASHING, split="dev", top_k=(5,)
    )
    origin = report["questions_from"]
    assert origin["path"].endswith(".questions-and-answers.yaml")
    assert origin["grades"] == "effective"
    assert report["queries"] == 5
    assert report["excluded"] == {"stale": [], "unreachable": []}


def test_a_given_reference_set_wins_over_the_file(tagged, tmp_path):
    other = tmp_path / "other.yaml"
    other.write_text(
        (tagged / ".questions-and-answers.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    report, _ = kb_evaluate.evaluate_retrieval(
        tagged, tmp_path / "work", HASHING, top_k=(5,), reference_set=other
    )
    assert report["questions_from"]["path"] == str(other)


def test_two_chunkings_score_the_same_file(tagged, tmp_path):
    reports = [
        kb_evaluate.evaluate_retrieval(
            tagged,
            tmp_path / "work",
            HASHING,
            split="all",
            top_k=(5,),
            chunker_spec=spec,
            results=tmp_path / f"{index}.json",
        )[0]
        for index, spec in enumerate((DEEP, SHALLOW))
    ]
    first, second = reports
    assert first["questions_from"]["digest"] == second["questions_from"]["digest"]
    for report in reports:
        kept = set(report["items"]) | set(report["excluded"]["unreachable"])
        assert len(kept) == 14


def test_a_stale_question_is_left_out(tagged, tmp_path):
    page = tagged / "refund-policy.md"
    page.write_text(page.read_text().replace("30 days", "31 days"))
    report, _ = kb_evaluate.evaluate_retrieval(
        tagged, tmp_path / "work", HASHING, split="all", top_k=(5,)
    )
    assert report["excluded"]["stale"] == ["contextual-39939ca7e4"]
    assert "contextual-39939ca7e4" not in report["items"]
    assert "left out: 1 stale, 0 unreachable" in kb_evaluate.summary(report)


def test_a_split_with_only_stale_questions_is_refused(tagged, tmp_path):
    for name in ("incident-response.md", "onboarding.md", "pricing.md"):
        (tagged / name).unlink()
    with pytest.raises(ValueError, match="stale"):
        kb_evaluate.evaluate_retrieval(
            tagged, tmp_path / "work", HASHING, split="dev", top_k=(5,)
        )


def test_without_the_file_the_work_folder_is_used_then_refused(tagged, tmp_path):
    (tagged / ".questions-and-answers.yaml").unlink()
    with pytest.raises(ValueError, match="no questions"):
        kb_evaluate.evaluate_retrieval(tagged, tmp_path / "work", HASHING)
    from duckdb_vectors.evaluation.validation import Item, ValidationSet

    work = tmp_path / "work"
    kb_validation.save_set(
        work,
        ValidationSet(
            corpus="tagged",
            items=[
                Item(
                    id="q-1",
                    text="How long does a refund take?",
                    stratum="local",
                    golden=["refund-policy.md:0"],
                    split="test",
                    valid=True,
                )
            ],
            split={"digest": "test"},
        ),
    )
    report, _ = kb_evaluate.evaluate_retrieval(tagged, work, HASHING, top_k=(5,))
    assert report["questions_from"]["path"].endswith("validation.json")


# The files of the evaluation are those of index (#187)


@pytest.fixture
def site(tmp_path):
    folder = tmp_path / "site"
    for name in ("a.md", "sub/b.md", "archive/old.md", ".github/w.md", "out/r.md"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(f"# {name}\n\nThe policy of {name}.\n")
    return folder


def _locators(db_path) -> set[str]:
    with VectorStore(db_path=str(db_path), backend="hashing") as store:
        rows = store._con.execute("SELECT DISTINCT locator FROM chunks").fetchall()
    return {row[0].removeprefix("file://") for row in rows}


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
@pytest.mark.parametrize(
    "recursive, kept",
    [(True, {"a.md", "sub/b.md", ".github/w.md"}), (False, {"a.md"})],
)
def test_the_evaluation_reads_the_files_that_index_keeps(
    site, tmp_path, recursive, kept
):
    options = {
        "rules": WalkRules(ignore=("archive/",), include=(".github/",)),
        "recursive": recursive,
        "exclude": (site / "out",),
    }
    with VectorStore(db_path=str(tmp_path / "i.duckdb"), backend="hashing") as store:
        index_folder(store, site, **options)
    assert _locators(tmp_path / "i.duckdb") == kept
    chunks = chunk_folder(site, **options)
    assert {chunk.locator.removeprefix("file://") for chunk in chunks} == kept
    kb_evaluate.open_index(
        site,
        tmp_path / "e.duckdb",
        HASHING,
        kb_evaluate.Scenario(),
        _CountingEmbedder(),
        **options,
    ).close()
    assert _locators(tmp_path / "e.duckdb") == kept


def test_a_kept_index_loses_a_page_that_is_now_ignored(site, tmp_path):
    index = tmp_path / "index"
    items = _items(chunk_folder(site), 1)
    for ignore, there in (((), True), (("archive/",), False)):
        report = kb_evaluate.run_evaluation(
            site,
            items,
            HASHING,
            FREE,
            ks=(5,),
            index_dir=index,
            rules=WalkRules(ignore=ignore),
        )
        assert report["chunks"] == (4 if there else 3)
        for path in index.glob("*.duckdb"):
            assert ("archive/old.md" in _locators(path)) is there
