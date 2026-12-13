"""Tests for the offline chunk-attribute benchmark harness (#131)."""

from pathlib import Path

from scripts import benchmark_attributes as bench

SEED_PAGES = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "attribute-benchmark"
    / "pages"
)


def test_write_pages_is_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    digest = bench.write_pages(SEED_PAGES, first, 50, seed=7)
    assert len(list(first.glob("*.md"))) == 50
    assert bench.write_pages(SEED_PAGES, second, 50, seed=7) == digest
    assert bench.corpus_hash(first) == digest


def test_write_pages_varies_with_the_seed(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    bench.write_pages(SEED_PAGES, first, 50, seed=7)
    bench.write_pages(SEED_PAGES, second, 50, seed=8)
    assert bench.corpus_hash(first) != bench.corpus_hash(second)


def test_shapes_cover_the_six_filter_shapes() -> None:
    shapes = bench.shapes({"$.audience", "$.topics[*]", "$.priority"})
    names = {shape.name for shape in shapes}
    assert names == {
        "equality",
        "membership",
        "range",
        "negation",
        "grouped_count",
        "discovery",
    }
    without_old = {shape.name for shape in shapes if shape.old_sql is None}
    assert without_old == {"membership"}


def test_summarise_reports_median_and_p95() -> None:
    summary = bench.summarise([1.0, 2.0, 3.0, 4.0])
    assert summary["median_ms"] == 2.5
    assert 3.0 <= summary["p95_ms"] <= 4.0


def test_evaluate_applies_the_pass_rule() -> None:
    results = {
        "equality": {
            "new": {
                "median_ms": 0.9,
                "plan": "│ Table: derived.main.chunk_attributes │\n"
                "│ Type: Index Scan │",
            },
            "old": {
                "median_ms": 1.0,
                "plan": "│ Table: derived.main.chunks │\n│ Type: Sequential Scan │",
            },
            "expected_scan": False,
        },
        "membership": {
            "new": {
                "median_ms": 1.0,
                "plan": "│ Table: derived.main.chunk_attributes │\n"
                "│ Type: Index Scan │",
            },
            "old": None,
            "expected_scan": False,
        },
        "range": {
            "new": {
                "median_ms": 0.5,
                "plan": "│ Table: derived.main.chunk_attributes │\n"
                "│ Type: Index Scan │",
            },
            "old": {
                "median_ms": 2.0,
                "plan": "│ Table: derived.main.chunks │\n│ Type: Sequential Scan │",
            },
            "expected_scan": False,
        },
        "negation": {
            "new": {
                "median_ms": 0.5,
                "plan": "│ Table: derived.main.chunks │\n│ Type: Sequential Scan │",
            },
            "old": {
                "median_ms": 0.5,
                "plan": "│ Table: derived.main.chunks │\n│ Type: Sequential Scan │",
            },
            "expected_scan": True,
        },
        "grouped_count": {
            "new": {
                "median_ms": 1.0,
                "plan": "│ Table: derived.main.chunk_attributes │\n"
                "│ Type: Index Scan │",
            },
            "old": None,
            "expected_scan": False,
        },
        "discovery": {
            "new": {
                "median_ms": 0.1,
                "plan": "│ Table: derived.main.kb_attribute_stats │\n"
                "│ Type: Sequential Scan │",
            },
            "old": None,
            "expected_scan": False,
        },
    }
    verdict = bench.evaluate(results)
    assert verdict["passes"] is True
    assert verdict["reasons"] == []


def test_evaluate_accepts_the_measured_scalar_slowdown() -> None:
    results = {
        "equality": {
            "new": {
                "median_ms": 0.65,
                "plan": "│ Table: derived.main.chunk_attributes │",
            },
            "old": {"median_ms": 0.3, "plan": "│ Table: derived.main.chunks │"},
            "expected_scan": False,
        }
    }
    verdict = bench.evaluate(results)
    assert verdict["passes"] is True
    assert verdict["failed_shapes"] == []


def test_evaluate_ignores_sub_noise_latency_differences() -> None:
    results = {
        "equality": {
            "new": {
                "median_ms": 1.05,
                "plan": "│ Table: derived.main.chunk_attributes │",
            },
            "old": {
                "median_ms": 1.0,
                "plan": "│ Table: derived.main.chunks │",
            },
            "expected_scan": False,
        }
    }
    assert bench.evaluate(results)["passes"] is True


def test_evaluate_flags_a_scan_of_chunks_on_an_indexed_shape() -> None:
    results = {
        "equality": {
            "new": {
                "median_ms": 2.0,
                "plan": "│ Table: derived.main.chunks │\n│ Type: Sequential Scan │",
            },
            "old": {
                "median_ms": 1.0,
                "plan": "│ Table: derived.main.chunks │\n│ Type: Sequential Scan │",
            },
            "expected_scan": False,
        }
    }
    verdict = bench.evaluate(results)
    assert verdict["passes"] is False
    assert any("scan" in reason for reason in verdict["reasons"])
