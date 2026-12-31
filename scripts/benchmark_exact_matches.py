"""Time exact strings and regular expressions through the MCP tools (#191).

It answers one question: is a scan of the text fast enough, or do the chunks need
a field that is computed when they are indexed? Each corpus holds the paragraphs of
``documentation/``, repeated, with a random mark that makes every text distinct:
without it, DuckDB would compress the copies and flatter the figures. The rows are
written with SQL, with empty vectors, since neither the vectors nor the keyword
index are read by these calls.

Run from the repository root, offline:

    $ python -m scripts.benchmark_exact_matches
    $ python -m scripts.benchmark_exact_matches --sizes 5000 100000

The figures are printed, and written under ``tmp/benchmarks/results/``. The corpora
are temporary. The default sizes take one to two minutes.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

from development.paths import REPO_ROOT
from duckdb_vectors import VectorStore
from duckdb_vectors.config import Settings
from duckdb_vectors.mcp_server import build_server

SIZES = (5_000, 100_000, 1_000_000)
REPEATS = 3
CHUNKS_PER_DOCUMENT = 20
RESULTS = REPO_ROOT / "tmp" / "benchmarks" / "results"

STRING = {"contains": "chunk_attributes"}
WORD = {"matches": r"\bchunk_attributes\b"}
PATTERN = {"matches": r"DUCKDB_VECTORS_[A-Z_]+|raise \w+Error\("}
SHAPES: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {
    "absent string, count": ("count_documents", {"contains": "zzqxv-9981"}, {}),
    "string, count": ("count_documents", STRING, {}),
    "string, list": ("list_chunks", STRING, {}),
    "string, excerpts": ("list_chunks", STRING, {"excerpts": True}),
    "string without case, list": (
        "list_chunks",
        {**STRING, "caseInsensitive": True},
        {},
    ),
    "word, list": ("list_chunks", WORD, {}),
    "string and word, list": ("list_chunks", {**STRING, **WORD}, {}),
    "pattern, list": ("list_chunks", PATTERN, {}),
    "pattern, excerpts": ("list_chunks", PATTERN, {"excerpts": True}),
}


def paragraphs() -> list[str]:
    """Texts of about 700 characters, as the chunks of a real corpus."""
    texts: list[str] = []
    for page in sorted((REPO_ROOT / "documentation").glob("*.md")):
        held = ""
        for block in page.read_text("utf-8").split("\n\n"):
            held = f"{held}\n\n{block}".strip()
            if len(held) >= 500:
                texts.append(held[:2000])
                held = ""
    return texts


def build(path: Path, size: int) -> None:
    with VectorStore(db_path=str(path), embeddings="hashing") as store:
        store.add_texts(["seed"], ["seed"], locator="memory://seed")
        con = store._con
        con.execute(
            "CREATE TEMP TABLE seeds AS SELECT unnest(?) AS text", [paragraphs()]
        )
        con.execute(
            f"""
            INSERT INTO chunks BY NAME
            SELECT 'c' || i AS chunk_id,
                   'file://d' || (i // {CHUNKS_PER_DOCUMENT}) || '.md' AS locator,
                   i % {CHUNKS_PER_DOCUMENT} AS position,
                   'Section' AS title,
                   md5(i::VARCHAR) || ' ' || s.text || ' ' || md5((i * 7)::VARCHAR)
                       AS text,
                   (SELECT embedding FROM chunks LIMIT 1) AS embedding,
                   (SELECT stamped_at FROM chunks LIMIT 1) AS stamped_at
            FROM range({size}) AS r(i)
            JOIN (SELECT text, row_number() OVER () - 1 AS n FROM seeds) AS s
              ON s.n = i % (SELECT count(*) FROM seeds)
            """
        )


def measure(path: Path) -> dict[str, dict[str, Any]]:
    server = build_server(Settings(db_path=str(path), backend="hashing"))

    def call(tool: str, condition: dict[str, Any], options: dict[str, Any]) -> Any:
        arguments = {"filters": {"text": condition}, **options}
        started = time.perf_counter()
        answer = asyncio.run(server.call_tool(tool, arguments)).structured_content
        return (time.perf_counter() - started) * 1000, answer

    figures = {}
    for name, (tool, condition, options) in SHAPES.items():
        times = []
        for _ in range(REPEATS):
            elapsed, answer = call(tool, condition, options)
            times.append(elapsed)
        figures[name] = {
            "first_ms": round(times[0], 1),
            "median_ms": round(statistics.median(times), 1),
            "matches": answer.get("total", answer.get("documents")),
            "characters": len(json.dumps(answer, ensure_ascii=False)),
        }
    return figures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--sizes", type=int, nargs="+", default=SIZES)
    sizes = parser.parse_args().sizes
    report: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as folder:
        for size in sizes:
            path = Path(folder) / f"{size}.duckdb"
            build(path, size)
            report[str(size)] = measure(path)
            print(f"\n{size:,} chunks, {path.stat().st_size / 1e6:,.0f} MB")
            for name, row in report[str(size)].items():
                print(
                    f"  {name:28} {row['median_ms']:9.1f} ms  first "
                    f"{row['first_ms']:9.1f} ms  {row['matches']:>8} matches"
                    f"  {row['characters']:>7} characters"
                )
            path.unlink()
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    target = RESULTS / f"exact-matches-{stamp}.json"
    target.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"\nWritten to {target.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
