"""Benchmark materialized chunk attributes against the pre-change JSON path.

Measures the six filter shapes of issue #131 on small, medium and large local
corpora: scalar equality, array membership, range, negation, grouped count and
attribute discovery. Each shape is timed on the current compiled predicate over
``chunk_attributes`` and, where a faithful equivalent exists, on the old
``json_extract_string(metadata, ...)`` path over ``chunks``. The harness also
times the build with and without materialization and compares the file sizes.

Run from the repository root, offline, with the dependency-free embedder:

    $ python -m scripts.benchmark_attributes
    $ python -m scripts.benchmark_attributes --corpus small --repeats 5
    $ python -m scripts.benchmark_attributes --output tmp/attributes.json

The passive seed pages are in ``fixtures/attribute-benchmark/pages``. The small
corpus reuses ``fixtures/typed-metadata/pages``; the larger ones are written to
``tmp/`` with a fixed seed and are never committed. Every figure is written as
JSON under ``tmp/benchmarks/results/``.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import random
import shutil
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from development.paths import BENCHMARK_RESULTS, FIXTURES  # noqa: E402
from duckdb_vectors import (  # noqa: E402
    Chunk,
    VectorStore,
    indexer,  # noqa: E402
)
from duckdb_vectors.attribute_stats import (  # noqa: E402
    ATTRIBUTES_TABLE,
    VOCABULARY_TABLE,
    rebuild,
)
from duckdb_vectors.config import Settings  # noqa: E402
from duckdb_vectors.filters import compile_filters  # noqa: E402
from duckdb_vectors.indexer import index_folder  # noqa: E402

SMALL_PAGES = FIXTURES / "typed-metadata" / "pages"
SEED_PAGES = FIXTURES / "attribute-benchmark" / "pages"
CORPUS_SIZES = {"small": 3, "medium": 50, "large": 250}
DERIVED_TABLES = ("chunk_attributes", ATTRIBUTES_TABLE, VOCABULARY_TABLE)
BACKEND = "hashing"
QUERY_TEXT = "sql"
# A sub-millisecond difference has no practical cost, so a shape fails only
# when it is both relatively and absolutely slower (decision on #131).
MATERIAL_DELTA_MS = 0.5


@dataclass(frozen=True)
class Shape:
    """One filter shape and the two SQL statements that measure it."""

    name: str
    tool: str
    new_sql: str
    old_sql: str | None
    expected_scan: bool


class PlainStore(VectorStore):
    """A store that skips attribute rows, for the un-materialized build."""

    def sync_attributes(self, chunks: list[Chunk]) -> None:
        """Keep the baseline free of derived rows."""
        return None


def corpus_hash(folder: Path) -> str:
    """Hash the relative paths and bytes of every file, in path order."""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def write_pages(source: Path, target: Path, count: int, seed: int) -> str:
    """Copy passive pages into ``target`` deterministically and return its hash."""
    templates = sorted(source.glob("*.md"))
    if not templates:
        raise ValueError(f"no passive Markdown pages in {source}")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    rng = random.Random(seed)
    for index in range(count):
        template = rng.choice(templates)
        page = target / f"page-{index:04d}.md"
        page.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
    return corpus_hash(target)


def summarise(samples: list[float]) -> dict[str, float]:
    """Return latency percentiles in milliseconds from raw samples."""
    ordered = sorted(samples)
    rank = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return {
        "median_ms": statistics.median(ordered),
        "p95_ms": ordered[rank],
        "min_ms": ordered[0],
        "max_ms": ordered[-1],
    }


def git_sha() -> str:
    """The commit the report was measured on, or ``unknown`` outside git."""
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def shapes(known: set[str]) -> list[Shape]:
    """The six filter shapes, compiled with the paths the index actually has."""

    def select(filters: dict[str, Any]) -> str:
        return (
            f"SELECT chunk_id FROM chunks WHERE {compile_filters(filters, known=known)}"
        )

    match = select({"audience": {"eq": "staff"}})
    membership = select({"topics": {"in": ["sql", "duckdb"]}})
    range_sql = select({"priority": {"gte": 2}})
    negation = select({"audience": {"ne": "public"}})
    grouped = (
        "WITH matching AS (SELECT chunk_id FROM chunks WHERE "
        f"{compile_filters({'audience': {'eq': 'staff'}}, known=known)}) "
        "SELECT a.value, count(DISTINCT a.chunk_id) AS n "
        "FROM chunk_attributes AS a JOIN matching AS m ON a.chunk_id = m.chunk_id "
        "WHERE a.path = '$.topics[*]' GROUP BY a.value "
        "ORDER BY n DESC, a.value LIMIT 21"
    )
    discovery = f"SELECT * FROM {ATTRIBUTES_TABLE} WHERE path = '$.audience'"
    return [
        Shape(
            "equality",
            "search",
            match,
            "SELECT chunk_id FROM chunks WHERE "
            "json_extract_string(metadata, '$.audience') = 'staff'",
            False,
        ),
        Shape("membership", "list_chunks", membership, None, False),
        Shape(
            "range",
            "list_chunks",
            range_sql,
            "SELECT chunk_id FROM chunks WHERE "
            "json_extract_string(metadata, '$.priority') >= '2'",
            False,
        ),
        Shape(
            "negation",
            "list_chunks",
            negation,
            "SELECT chunk_id FROM chunks WHERE "
            "json_extract_string(metadata, '$.audience') <> 'public'",
            True,
        ),
        Shape(
            "grouped_count",
            "list_values",
            grouped,
            "SELECT j.value AS value, count(DISTINCT c.chunk_id) AS n "
            "FROM chunks AS c, json_each(c.metadata->'topics') AS j "
            "WHERE json_extract_string(c.metadata, '$.audience') = 'staff' "
            "GROUP BY value ORDER BY n DESC, value LIMIT 21",
            False,
        ),
        Shape(
            "discovery",
            "describe_attributes",
            discovery,
            "SELECT DISTINCT j.key FROM chunks AS c, json_each(c.metadata) AS j",
            False,
        ),
    ]


def scans_chunks(plan: str) -> bool:
    """Whether a ``EXPLAIN ANALYZE`` text plan sequentially scans ``chunks``."""
    lines = plan.splitlines()
    for index, line in enumerate(lines):
        if "Table:" not in line:
            continue
        table = line.split("Table:", 1)[1].rstrip("│ ").strip()
        if table.endswith(".chunks") and "Sequential Scan" in " ".join(
            lines[index + 1 : index + 3]
        ):
            return True
    return False


def evaluate(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Apply the pass rule recorded in issue #131."""
    reasons: list[str] = []
    failed: set[str] = set()
    for name, result in results.items():
        new = result["new"]
        old = result["old"]
        if not result["expected_scan"] and scans_chunks(new["plan"]):
            failed.add(name)
            reasons.append(f"{name}: full scan of chunks in the new path")
        if not result["expected_scan"] and old is not None:
            delta = new["median_ms"] - old["median_ms"]
            if delta > old["median_ms"] * 0.1 and delta > MATERIAL_DELTA_MS:
                failed.add(name)
                reasons.append(
                    f"{name}: new median {new['median_ms']:.3f} ms exceeds "
                    f"the old {old['median_ms']:.3f} ms by {delta:.3f} ms, "
                    f"above 10% and {MATERIAL_DELTA_MS} ms"
                )
    return {
        "passes": not failed,
        "reasons": reasons,
        "failed_shapes": sorted(failed),
    }


def build(
    pages: Path, db_path: Path, plain: bool
) -> tuple[VectorStore, dict[str, float]]:
    """Build one database and time the store init and the indexing run."""
    db_path.unlink(missing_ok=True)
    settings = Settings(db_path=str(db_path), backend=BACKEND)
    started = time.perf_counter()
    store = PlainStore(settings=settings) if plain else VectorStore(settings=settings)
    init_s = time.perf_counter() - started
    saved = indexer.rebuild_stats
    if plain:
        indexer.rebuild_stats = lambda *args, **kwargs: None
    try:
        started = time.perf_counter()
        index_folder(store, pages, recursive=True)
        index_s = time.perf_counter() - started
    finally:
        indexer.rebuild_stats = saved
    return store, {"init_s": init_s, "index_s": index_s}


def time_sql(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    repeats: int,
    warmups: int,
) -> dict[str, Any]:
    """Time a statement with a warm cache and capture its ``EXPLAIN ANALYZE``."""
    for _ in range(warmups):
        con.execute(sql).fetchall()
    samples: list[float] = []
    for _ in range(repeats):
        started = time.perf_counter()
        con.execute(sql).fetchall()
        samples.append((time.perf_counter() - started) * 1000)
    plan = "\n".join(
        str(row[1]) for row in con.execute(f"EXPLAIN ANALYZE {sql}").fetchall()
    )
    structure = "\n".join(
        "Total Time: <omitted>" if "Total Time" in line else line
        for line in plan.splitlines()
    )
    return {**summarise(samples), "plan": plan, "plan_structure": structure}


def time_search(store: VectorStore, repeats: int, warmups: int) -> dict[str, float]:
    """Time filtered and unfiltered search at the same ``top_k``."""
    output: dict[str, float] = {}
    for label, filters in (("plain", None), ("filtered", {"audience": "staff"})):
        for _ in range(warmups):
            store.query(QUERY_TEXT, top_k=5, filter=filters)
        samples: list[float] = []
        for _ in range(repeats):
            started = time.perf_counter()
            store.query(QUERY_TEXT, top_k=5, filter=filters)
            samples.append((time.perf_counter() - started) * 1000)
        output[f"{label}_median_ms"] = statistics.median(samples)
    return output


def strip_derived_tables(path: Path) -> int:
    """Drop the materialized tables and return the compacted file size."""
    con = duckdb.connect(str(path))
    try:
        for table in DERIVED_TABLES:
            con.execute(f"DROP TABLE IF EXISTS {table}")
        con.execute("VACUUM")
    finally:
        con.close()
    return path.stat().st_size


def measure_corpus(
    name: str,
    pages: Path,
    repeats: int,
    warmups: int,
    seed: int,
    work: Path,
) -> dict[str, Any]:
    """Build both paths over one corpus and measure every filter shape."""
    folder = work / name
    folder.mkdir(parents=True, exist_ok=True)
    if name == "small":
        corpus_digest = corpus_hash(pages)
    else:
        corpus_digest = write_pages(pages, folder / "pages", CORPUS_SIZES[name], seed)
    derived_path = folder / "derived.duckdb"
    plain_path = folder / "plain.duckdb"
    store, derived_timing = build(
        pages if name == "small" else folder / "pages", derived_path, False
    )
    plain, plain_timing = build(
        pages if name == "small" else folder / "pages", plain_path, True
    )
    started = time.perf_counter()
    rebuild(store, stamp=datetime.datetime.now(datetime.UTC))
    stats_s = time.perf_counter() - started
    rows = store._con.execute("SELECT DISTINCT path FROM chunk_attributes").fetchall()
    known = {row[0] for row in rows}
    measured: dict[str, Any] = {}
    for shape in shapes(known):
        result: dict[str, Any] = {
            "new": time_sql(store._con, shape.new_sql, repeats, warmups),
            "old": None,
            "expected_scan": shape.expected_scan,
            "tool": shape.tool,
        }
        if shape.old_sql is not None:
            result["old"] = time_sql(plain._con, shape.old_sql, repeats, warmups)
        measured[shape.name] = result
    search = time_search(store, repeats, warmups)
    chunks = store.count()
    store.close()
    plain.close()
    derived_size = derived_path.stat().st_size
    plain_size = strip_derived_tables(plain_path)
    return {
        "corpus": name,
        "pages": CORPUS_SIZES[name],
        "chunks": chunks,
        "corpus_sha256": corpus_digest,
        "seed": seed,
        "repeats": repeats,
        "warmups": warmups,
        "build": {
            "derived_init_s": derived_timing["init_s"],
            "derived_index_s": derived_timing["index_s"],
            "plain_init_s": plain_timing["init_s"],
            "plain_index_s": plain_timing["index_s"],
            "stats_rebuild_s": stats_s,
        },
        "size": {
            "derived_bytes": derived_size,
            "plain_bytes": plain_size,
            "delta_bytes": derived_size - plain_size,
        },
        "search": search,
        "shapes": measured,
        "verdict": evaluate(measured),
    }


def report(corpora: list[str], repeats: int, warmups: int, seed: int) -> dict[str, Any]:
    """Run the chosen corpora and assemble the JSON report."""
    work = BENCHMARK_RESULTS / "attributes"
    work.mkdir(parents=True, exist_ok=True)
    measured = [
        measure_corpus(name, SMALL_PAGES, repeats, warmups, seed, work)
        for name in corpora
    ]
    return {
        "issue": 131,
        "git_sha": git_sha(),
        "duckdb_version": duckdb.__version__,
        "backend": BACKEND,
        "seed": seed,
        "pass_rule": "a shape fails only when its median is both over 10% "
        "slower and over 0.5 ms slower than the old path, or when an indexed "
        "shape scans chunks in full",
        "corpora": measured,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--corpus",
        nargs="+",
        choices=sorted(CORPUS_SIZES),
        default=sorted(CORPUS_SIZES),
    )
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.repeats < 1 or args.warmups < 0:
        parser.error("--repeats must be positive and --warmups non-negative")
    result = report(args.corpus, args.repeats, args.warmups, args.seed)
    BENCHMARK_RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S")
    output = args.output or BENCHMARK_RESULTS / (
        f"attributes-{result['git_sha'][:8]}-{stamp}.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=1), encoding="utf-8")
    for corpus in result["corpora"]:
        print(
            f"{corpus['corpus']}: {corpus['chunks']} chunks, "
            f"build {corpus['build']['derived_index_s']:.2f} s vs "
            f"{corpus['build']['plain_index_s']:.2f} s, "
            f"file +{corpus['size']['delta_bytes'] / 1024:.0f} KB, "
            f"pass={corpus['verdict']['passes']}"
        )
        for name, shape in corpus["shapes"].items():
            old = shape["old"]
            old_ms = f"{old['median_ms']:.3f}" if old else "n/a"
            print(
                f"  {name:14s} new {shape['new']['median_ms']:.3f} ms old {old_ms} ms"
            )
    print(f"Report: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
