"""The tagged-retrieval benchmark harness, offline on a tiny synthetic set."""

import json
from pathlib import Path

import pytest

from development.datasets import parse_anthropic
from duckdb_vectors import locator as locators
from duckdb_vectors.evaluation import metrics
from duckdb_vectors.evaluation.evaluate import Scenario
from scripts.benchmark_tagged import (
    CONDITIONS,
    build_store,
    preset_scenarios,
    run_benchmark,
    scenario_from_manifest,
    summarize,
)

ROOT = Path(__file__).parent.parent


def test_score_query_is_the_share_of_golden_chunks_found():
    assert metrics.score_query(["a", "b", "c"], ["a"]) == 1.0
    assert metrics.score_query(["a", "b"], ["a", "z"]) == 0.5
    assert metrics.score_query([], ["a"]) == 0.0
    with pytest.raises(ValueError):
        metrics.score_query(["a"], [])


def test_reciprocal_rank():
    assert metrics.reciprocal_rank(["x", "a"], ["a"]) == 0.5
    assert metrics.reciprocal_rank(["x"], ["a"]) == 0.0


def test_paired_bootstrap_is_deterministic_and_brackets_the_difference():
    base = [0.0, 0.0, 1.0, 0.0] * 10
    other = [1.0, 0.0, 1.0, 1.0] * 10
    first = metrics.paired_bootstrap(base, other, resamples=500, seed=1)
    assert first == metrics.paired_bootstrap(base, other, resamples=500, seed=1)
    diff, low, high = first
    assert diff == pytest.approx(0.5)
    assert low <= diff <= high
    with pytest.raises(ValueError):
        metrics.paired_bootstrap([1.0], [1.0, 0.0])


def test_mcnemar_exact_p_value():
    assert metrics.mcnemar([True, False], [True, False]) == (0, 0, 1.0)
    gained, lost, p = metrics.mcnemar([False] * 9 + [True], [True] * 9 + [False])
    assert (gained, lost) == (9, 1)
    assert p == pytest.approx(2 * (1 + 10) / 1024)


CHUNKS = [
    {
        "doc_id": "doc_1",
        "original_uuid": f"u{n}",
        "content": "x",
        "chunks": [
            {"chunk_id": f"doc_{n}_chunk_{i}", "original_index": i, "content": text}
            for i, text in enumerate(texts)
        ],
    }
    for n, texts in enumerate(
        [
            ["alpha needle one", "alpha filler"],
            ["beta needle two", "beta filler"],
            ["gamma needle three"],
        ],
        start=1,
    )
]


def _evaluation():
    rows = []
    for n, (text, index) in enumerate(
        [("alpha needle one", 0), ("beta needle two", 0), ("gamma needle three", 0)],
        start=1,
    ):
        rows.append(
            {
                "query": text,
                "golden_chunk_uuids": [[f"u{n}", index]],
                "golden_documents": [
                    {
                        "uuid": f"u{n}",
                        "meta": {
                            "doctype": "codebase",
                            "relative_path": f"/repo{n}/src/file{n}.rs",
                            "repo_name": f"org/repo{n}",
                            "num_chunks": 2,
                            "source": "codebases/jsonl",
                        },
                    }
                ],
            }
        )
    return "\n".join(json.dumps(row) for row in rows)


@pytest.fixture
def dataset():
    return parse_anthropic(json.dumps(CHUNKS), _evaluation(), {"commit": "test"})


def test_parse_joins_native_tags_and_golden_chunks(dataset):
    assert len(dataset.chunks) == 5
    first = dataset.chunks[0]
    assert first.chunk_id == "u1:0"
    assert first.metadata["repo_name"] == "org/repo1"
    assert first.metadata["directory"] == "/repo1/src"
    assert first.metadata["extension"] == "rs"
    assert [q.golden for q in dataset.queries] == [["u1:0"], ["u2:0"], ["u3:0"]]


def test_parse_rejects_a_golden_chunk_missing_from_the_corpus():
    rows = json.loads("[" + ",".join(_evaluation().splitlines()) + "]")
    rows[0]["golden_chunk_uuids"] = [["u1", 9]]
    evaluation = "\n".join(json.dumps(row) for row in rows)
    with pytest.raises(ValueError, match="missing from the corpus"):
        parse_anthropic(json.dumps(CHUNKS), evaluation)


def test_each_preset_condition_projects_the_tags_where_it_says(tmp_path, dataset):
    fields = ["repo: $.repo_name"]
    scenarios = [Scenario(name="baseline"), *preset_scenarios(fields, suffix=True)]
    vectors = {}
    for scenario in scenarios:
        store = build_store(
            dataset, tmp_path / f"{scenario.name}.duckdb", "hashing", scenario
        )
        rows = store._con.execute(
            "SELECT chunk_id, embedding, tags FROM chunks ORDER BY chunk_id"
        ).fetchall()
        vectors[scenario.name] = {row[0]: (list(row[1]), row[2]) for row in rows}
        store.close()
    assert [s.name for s in scenarios] == list(CONDITIONS) + ["tags_suffix"]
    assert vectors["tags_embedding"]["u1:0"][0] != vectors["baseline"]["u1:0"][0]
    assert vectors["tags_both"]["u1:0"][0] == vectors["tags_embedding"]["u1:0"][0]
    assert vectors["tags_suffix"]["u1:0"][1] == "repo: org/repo1"
    assert vectors["tags_both"]["u1:0"][1] == "repo: org/repo1"
    assert vectors["baseline"]["u1:0"][1] == ""


def test_run_benchmark_reports_every_condition_and_comparison(dataset):
    scenarios = preset_scenarios(["repo: $.repo_name"])
    report = run_benchmark(dataset, "hashing", scenarios, ks=(1, 3))
    assert set(report["conditions"]) == set(CONDITIONS)
    baseline = report["conditions"]["baseline"]
    assert baseline["hybrid"]["3"]["pass"] == 1.0
    compared = report["conditions"]["tags_both"]["versus_baseline"]["hybrid"]["3"]
    assert {"pass_difference", "ci95", "mcnemar_p"} <= set(compared)
    assert report["dataset"]["sources"] == {"commit": "test"}
    assert report["scenarios"]["tags_both"]["bm25"] is True
    assert report["tag_fields"] == ["repo: $.repo_name"]
    assert "tags_both" in summarize(report)


@pytest.mark.parametrize("name", ["title", "breadcrumbs", "path"])
def test_a_ready_made_scenario_manifest_is_one_condition(dataset, name):
    scenario = scenario_from_manifest(ROOT / "fixtures" / "scenarios" / f"{name}.yaml")
    assert scenario.name == name
    assert scenario.prefix_fields and scenario.bm25
    report = run_benchmark(dataset, "hashing", [scenario], ks=(3,))
    assert set(report["conditions"]) == {"baseline", name}
    assert report["conditions"][name]["versus_baseline"]["against"] == "baseline"


def test_two_scenarios_with_one_name_are_refused(dataset):
    twice = [Scenario(name="same"), Scenario(name="same", bm25=True)]
    with pytest.raises(ValueError, match="share a name"):
        run_benchmark(dataset, "hashing", twice, ks=(3,))


@pytest.fixture
def cl100k():
    tiktoken = pytest.importorskip("tiktoken")
    try:
        return tiktoken.get_encoding("cl100k_base")
    except Exception:  # no network and no cached encoding
        pytest.skip("cl100k_base encoding is not available offline")


def _filing(words: int) -> list[dict]:
    text = " ".join(f"word{i}" for i in range(words))
    meta = {
        "company_name": "ACME CORP",
        "form_type": "10-K",
        "period_of_report": "2024-09-28",
    }
    return [{"text": text, "metadata": {"metadata": meta, "section": "Item 1"}}]


def test_ragmate_rechunks_like_the_dataset_and_reports_quality(cl100k):
    from development.datasets import parse_ragmate

    forms = {"ACME_2024_10-K_chunks.json": _filing(400)}
    dataset = parse_ragmate(forms, [], {})
    chunk_ids = [chunk.chunk_id for chunk in dataset.chunks]
    assert len(chunk_ids) >= 2
    assert all("_sec_" in chunk_id for chunk_id in chunk_ids)
    first = dataset.chunks[0]
    assert first.metadata["company_name"] == "ACME CORP"
    assert first.metadata["fiscal_year"] == "2024"
    assert first.metadata["ticker"] == "ACME"
    assert first.metadata["section"] == "Item 1"

    truth = [
        {
            "question": "q1",
            "cited_chunk_ids": [chunk_ids[0], "chunk_id: " + chunk_ids[1], "nope"],
            "cited_chunks": [{"id": chunk_ids[0], "text": first.text}],
        },
        {"question": "q2", "cited_chunk_ids": ["chunk_id"], "cited_chunks": []},
    ]
    dataset = parse_ragmate(forms, truth, {})
    assert [q.golden for q in dataset.queries] == [chunk_ids[:2]]
    assert dataset.quality == {
        "questions": 2,
        "cited": 4,
        "cited_repaired": 1,
        "cited_dropped": 2,
        "texts_checked": 1,
        "texts_identical": 1,
        "questions_used": 1,
    }
    assert dataset.default_tag_fields[0] == "company: $.company_name"


def test_score_alternatives_counts_evidence_items_not_chunks():
    groups = [["a", "b"], ["c"]]
    assert metrics.score_alternatives(["b", "x"], groups) == 0.5
    assert metrics.score_alternatives(["a", "b", "c"], groups) == 1.0
    assert metrics.score_alternatives([], groups) == 0.0
    with pytest.raises(ValueError):
        metrics.score_alternatives(["a"], [["a"], []])


def _article(url, title, words):
    return {
        "title": title,
        "author": "None",
        "source": "Wire",
        "published_at": "2023-11-27T08:45:59+00:00",
        "category": "business",
        "url": url,
        "body": " ".join(words),
    }


def test_multihop_names_an_article_whose_address_ends_with_a_slash():
    from development.datasets import parse_multihop

    url = "https://example.com/news/title/"
    (chunk,) = parse_multihop([_article(url, "One", ["short"])], []).chunks
    assert locators.validate(chunk.locator) == (
        "memory://datasets/example.com/news/title"
    )
    assert chunk.chunk_id == f"{url}#0"  # the results of former runs keep their ids


def test_multihop_maps_facts_to_every_chunk_that_holds_them():
    from development.datasets import parse_multihop

    words = [f"w{i}" for i in range(700)]
    corpus = [_article("u1", "One", words), _article("u2", "Two", ["short", "text"])]
    in_overlap = " ".join(words[270:290])  # in windows 0 and 1 (overlap 40)
    questions = [
        {
            "query": "q1",
            "question_type": "inference_query",
            "evidence_list": [
                {"url": "u1", "fact": in_overlap},
                {"url": "u2", "fact": "short  text"},
                {"url": "u2", "fact": "absent fact"},
            ],
        },
        {"query": "q2", "question_type": "null_query", "evidence_list": []},
        {
            "query": "q3",
            "question_type": "temporal_query",
            "evidence_list": [{"url": "u1", "fact": "not there"}],
        },
    ]
    dataset = parse_multihop(corpus, questions)
    query = dataset.queries[0]
    assert len(dataset.queries) == 1
    assert query.alternatives == [["u1#0", "u1#1"], ["u2#0"]]
    assert query.golden == ["u1#0", "u1#1", "u2#0"]
    assert dataset.chunks[0].metadata == {
        "title": "One",
        "source": "Wire",
        "category": "business",
        "published_at": "2023-11-27T08:45:59+00:00",
    }
    assert dataset.quality == {
        "questions": 3,
        "null_queries": 1,
        "evidence": 4,
        "evidence_dropped": 2,
        "evidence_in_several_chunks": 1,
        "questions_used": 1,
    }


def test_presets_cover_ablation_and_suffix():
    from scripts.benchmark_tagged import label_of, reference_of

    fields = ["repo: $.repo_name", "ext: $.extension"]
    assert label_of(fields[0]) == "repo"
    by_name = {s.name: s for s in preset_scenarios(fields, suffix=True, ablate=True)}
    assert set(by_name) == {
        "tags_embedding",
        "tags_both",
        "tags_suffix",
        "without:repo",
        "without:ext",
    }
    assert by_name["without:repo"].prefix_fields == ["ext: $.extension"]
    assert by_name["without:repo"].bm25 is True
    assert by_name["tags_suffix"].suffix_fields == fields
    assert by_name["tags_suffix"].prefix_fields == []
    assert reference_of("without:repo") == "tags_both"
    assert reference_of("tags_suffix") == "tags_embedding"
    assert reference_of("tags_both") is None


def test_ablation_and_suffix_runs_compare_against_their_references(dataset):
    fields = ["repo: $.repo_name", "ext: $.extension"]
    scenarios = preset_scenarios(fields, suffix=True, ablate=True)
    report = run_benchmark(dataset, "hashing", scenarios, ks=(3,))
    suffix = report["conditions"]["tags_suffix"]
    assert suffix["versus_reference"]["against"] == "tags_embedding"
    assert suffix["versus_baseline"]["against"] == "baseline"
    leave_out = report["conditions"]["without:repo"]["versus_reference"]
    assert leave_out["against"] == "tags_both"
    assert "mcnemar_p" in leave_out["hybrid"]["3"]
    assert "versus_reference" not in report["conditions"]["tags_both"]


def test_suffix_embeds_the_tags_after_the_chunk(tmp_path, dataset):
    scenario = Scenario(name="tags_suffix", suffix_fields=["repo: $.repo_name"])
    store = build_store(dataset, tmp_path / "s.duckdb", "hashing", scenario)
    row = store._con.execute(
        "SELECT embedding FROM chunks WHERE chunk_id = 'u1:0'"
    ).fetchone()
    expected = store.embedder.embed(["alpha needle one\n\nrepo: org/repo1"])[0]
    assert list(row[0]) == pytest.approx(expected)
    store.close()


def test_main_runs_scenario_manifests_and_names_the_file(
    tmp_path, monkeypatch, dataset
):
    from scripts import benchmark_tagged as run

    monkeypatch.setattr(run, "LOADERS", {"tiny": lambda cache: dataset})
    monkeypatch.setattr(run, "_RESULTS", tmp_path)
    title = ROOT / "fixtures" / "scenarios" / "title.yaml"
    scenario = tmp_path / "repo.yaml"
    scenario.write_text('prefix:\n  fields: ["repo: $.repo_name"]\n')
    argv = ["--dataset", "tiny", "--embeddings", "hashing", "--top-k", "3"]
    argv += ["--scenario", str(title), "--scenario", str(scenario)]
    assert run.main(argv) == 0
    (output,) = tmp_path.glob("*-hashing-title-repo.json")
    report = json.loads(output.read_text())
    assert list(report["conditions"]) == ["baseline", "title", "repo"]
    assert report["scenarios"]["repo"]["prefix_fields"] == ["repo: $.repo_name"]


def test_sweep_matrix_runs_large_embedders_on_the_codebase_set_only():
    from scripts import benchmark_tagged_sweep as sweep

    plan = sweep.jobs()
    large = [job for job in plan if job[1] in (sweep.E5_LARGE, sweep.BGE_LARGE)]
    assert {dataset for dataset, _, _ in large} == {"anthropic"}
    ablated = {dataset for dataset, backend, ablate in plan if ablate}
    assert ablated == sweep.ABLATED
    assert all(backend == sweep.POTION for _, backend, ablate in plan if ablate)
    assert "--sample-queries" in sweep.arguments("multihop", sweep.POTION, True)
    assert "--ablate" in sweep.arguments("multihop", sweep.POTION, True)
    assert "--sample-queries" not in sweep.arguments("anthropic", sweep.POTION, False)


def _report(dataset, scores_by_condition, ablation=False, sample=False):
    conditions = {}
    for name, values in scores_by_condition.items():
        entry = {
            "scores": values,
            "all_found": [v == 1.0 for v in values],
            "pass": sum(values) / len(values),
            "p50_ms": 1.0,
        }
        conditions[name] = {"hybrid": {"20": entry}, "vector": {"20": entry}}
    return {
        "dataset": {"name": dataset, "queries": 6, "query_sample": sample},
        "backend": "fastembed:minishlab/potion-multilingual-128M",
        "conditions": conditions,
        "tag_fields": [],
    }


def test_analyze_ranks_correlates_and_tabulates_gains():
    from scripts import benchmark_tagged_analyze as analyze

    assert analyze.rank([3, 1, 1, 2]) == [4.0, 1.5, 1.5, 3.0]
    assert analyze.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert analyze.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert analyze.spearman([1, 2], [1, 2]) is None
    assert analyze.spearman([1, 1, 1], [1, 2, 3]) is None
    base = [0.0, 0.0, 1.0, 0.0, 0.0, 1.0]
    better = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
    results = {
        (
            "multihop-rag",
            "fastembed:minishlab/potion-multilingual-128M",
            False,
            False,
        ): (_report("multihop-rag", {"baseline": base, "tags_both": better}))
    }
    table = analyze.gains_table(results)
    assert "| multihop-rag | potion-256 | 6 | 0.333 |" in table
    assert "+0.333" in table
    diff, low, high, p = analyze.delta(
        results[next(iter(results))], "tags_both", "baseline"
    )
    assert diff == pytest.approx(1 / 3) and low <= diff <= high and 0 < p <= 1
