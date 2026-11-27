"""The pre-registered decision (scripts/benchmark_kb_analyze.py)."""

import pytest


def test_kb_analyze_applies_holm_and_the_ci_to_the_primary_stratum():
    from scripts import benchmark_kb_analyze as kb_analyze

    def report(corpus, p, low, strata=("contextual", "local")):
        entry = {
            "queries": 10,
            "baseline_failure": 0.4,
            "failure_reduction": 0.25,
            "pass": {"difference": 0.1, "ci95": [low, 0.2], "p": p},
        }
        groups = {"all": entry, **{s: entry for s in strata}}
        return {
            "corpus": corpus,
            "backend": "hashing",
            "strata": list(strata),
            "versus_baseline": {"context:both": {"hybrid": {"20": groups}}},
        }

    reports = [
        report("a", 0.001, 0.05),
        report("b", 0.06, 0.01),
        report("c", 0.001, -0.01),
    ]
    assert kb_analyze.decisions(reports) == {
        "a / hashing": True,
        "b / hashing": False,  # p above 0.05 fails Holm
        "c / hashing": False,  # the interval crosses zero
    }
    assert "contextual" in kb_analyze.table(reports)


def _free_report(corpus, backend, difference, low, high, p, seconds):
    entry = {
        "queries": 10,
        "baseline_failure": 0.4,
        "failure_reduction": 0.25,
        "pass": {"difference": difference, "ci95": [low, high], "p": p},
    }
    return {
        "corpus": corpus,
        "backend": backend,
        "strata": [],
        "versus_baseline": {"T:both": {"hybrid": {"20": {"all": entry}}}},
        "conditions": {
            "baseline": {"embed_seconds": 10.0},
            "T:both": {"embed_seconds": seconds},
        },
    }


POTION = "fastembed:minishlab/potion-multilingual-128M"
MINILM = "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
BGE = "fastembed:BAAI/bge-small-en-v1.5"


def _grid(gain_models, loss=None, seconds=11.0):
    reports = []
    for corpus in ("a", "b", "c", "d"):
        for backend in (POTION, MINILM, BGE):
            if backend in gain_models and corpus != "d":
                args = (0.1, 0.05, 0.15, 0.0001)
            elif (corpus, backend) == loss:
                args = (-0.1, -0.15, -0.05, 0.0001)
            else:
                args = (0.0, -0.05, 0.05, 0.9)
            reports.append(_free_report(corpus, backend, *args, seconds))
    return reports


def test_kb_analyze_a_default_needs_three_corpora_with_two_embedders():
    from scripts import benchmark_kb_analyze as kb_analyze

    verdict = kb_analyze.defaults(_grid({POTION, MINILM}), ["T:both"])["T:both"]
    assert verdict["passes"] is True
    assert verdict["embedders_with_gain"] == 2
    one = kb_analyze.defaults(_grid({POTION}), ["T:both"])["T:both"]
    assert one["passes"] is False


def test_kb_analyze_a_significant_loss_blocks_a_default():
    from scripts import benchmark_kb_analyze as kb_analyze

    reports = _grid({POTION, MINILM}, loss=("d", BGE))
    verdict = kb_analyze.defaults(reports, ["T:both"])["T:both"]
    assert verdict["losses"] == ["d / bge-small-384"]
    assert verdict["passes"] is False


def test_kb_analyze_time_to_embed_must_grow_by_less_than_twenty_percent():
    from scripts import benchmark_kb_analyze as kb_analyze

    slow = kb_analyze.defaults(_grid({POTION, MINILM}, seconds=12.5), ["T:both"])
    assert slow["T:both"]["time_growth"] == pytest.approx(0.25)
    assert slow["T:both"]["passes"] is False
    assert "no default" in kb_analyze.default_report(slow)
