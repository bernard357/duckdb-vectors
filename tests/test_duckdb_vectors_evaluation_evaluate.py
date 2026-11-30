"""Tag set evaluation (``duckdb-vectors evaluate-retrieval``)."""

from pathlib import Path

import pytest

from development.kb_testing import HASHING, fake_model
from duckdb_vectors.annotation import annotate as kb_context
from duckdb_vectors.evaluation import evaluate as kb_evaluate
from duckdb_vectors.evaluation import validation as kb_validation
from duckdb_vectors.evaluation.support import chunk_folder
from duckdb_vectors.generation import AnswerCache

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


def test_evaluate_runs_every_condition_per_stratum(kb, tmp_path):
    model = fake_model()
    kb_context.apply_contexts(
        kb,
        kb_context.contextualize_folder(
            kb, model, AnswerCache(tmp_path / "c", model.usage), workers=2
        ),
    )
    chunks = chunk_folder(kb)
    items = [
        kb_validation.Item(
            id=f"q{i}",
            text=chunk.text[:60],
            stratum="local" if i % 2 else "contextual",
            golden=[chunk.chunk_id],
            grades={chunk.chunk_id: 2},
            split="test",
        )
        for i, chunk in enumerate(chunks[:6])
    ]
    report = kb_evaluate.run_evaluation(
        kb,
        items,
        HASHING,
        {"context": ["context: $.retrieval.context"]},
        ks=(5, 10),
    )
    assert list(report["conditions"]) == [
        "baseline",
        "context:embedding",
        "context:bm25",
        "context:both",
    ]
    hybrid = report["versus_baseline"]["context:both"]["hybrid"]["10"]
    assert set(hybrid) == {"all", "contextual", "local"}
    assert hybrid["all"]["queries"] == 6
    assert "failure_reduction" in hybrid["all"]
    # Tags in the keyword index only leave the vectors as in the baseline.
    base = report["conditions"]["baseline"]["vector"]["k"]["10"]["scores"]
    bm25 = report["conditions"]["context:bm25"]["vector"]["k"]["10"]["scores"]
    assert base == bm25
    assert "failure" in kb_evaluate.summary(report, "10")


def test_evaluate_parse_tag_set():
    assert kb_evaluate.parse_tag_set("ctx=context: $.retrieval.context;p: $.p") == (
        "ctx",
        ["context: $.retrieval.context", "p: $.p"],
    )
    with pytest.raises(ValueError):
        kb_evaluate.parse_tag_set("no-equals")


def test_evaluate_free_tags_add_the_conditions_of_the_issue():
    tag_sets = kb_evaluate.with_free_tags(
        {"F": ["topic: $.topic"], "C": ["context: $.retrieval.context"]}
    )
    assert list(tag_sets) == ["T", "H", "P", "TH", "F", "C", "THF", "THC"]
    assert tag_sets["THF"] == [*tag_sets["TH"], "topic: $.topic"]
    conditions = kb_evaluate.conditions_for(tag_sets, ("both",))
    assert list(conditions) == ["baseline"] + [f"{n}:both" for n in tag_sets]


def test_evaluate_free_tags_run_on_a_folder_and_time_the_embedding(tmp_path):

    chunks = chunk_folder(FREE_TAGS)
    items = [
        kb_validation.Item(
            id=f"q{i}",
            text=chunk.text[:60],
            stratum="all",
            golden=[chunk.chunk_id],
            grades={chunk.chunk_id: 2},
            split="test",
        )
        for i, chunk in enumerate(chunks[:4])
    ]
    report = kb_evaluate.run_evaluation(
        FREE_TAGS,
        items,
        HASHING,
        kb_evaluate.with_free_tags({}),
        ks=(5,),
        placements=("both",),
        time_embedding=True,
    )
    assert list(report["conditions"]) == [
        "baseline",
        "T:both",
        "H:both",
        "P:both",
        "TH:both",
    ]
    for outcome in report["conditions"].values():
        assert outcome["embed_seconds"] >= 0


def test_evaluate_kept_indexes_are_reused_by_a_second_run(tmp_path):

    chunks = chunk_folder(FREE_TAGS)
    items = [
        kb_validation.Item(
            id="q0",
            text=chunks[0].text[:60],
            stratum="all",
            golden=[chunks[0].chunk_id],
            grades={chunks[0].chunk_id: 2},
            split="test",
        )
    ]
    embedder = _CountingEmbedder()
    run = {
        "folder": FREE_TAGS,
        "items": items,
        "backend": HASHING,
        "tag_sets": kb_evaluate.with_free_tags({}),
        "ks": (5,),
        "embedder": embedder,
        "placements": ("both",),
        "index_dir": tmp_path / "index",
    }
    first = kb_evaluate.run_evaluation(**run)
    embedded = embedder.texts
    assert embedded > 0
    second = kb_evaluate.run_evaluation(**run)
    # Only the searches embed: one query per item, condition and mode.
    assert embedder.texts - embedded == len(items) * 5 * 2
    assert len(list((tmp_path / "index").glob("*.duckdb"))) == 5
    assert first["conditions"].keys() == second["conditions"].keys()
