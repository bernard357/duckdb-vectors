"""Run tagged-retrieval scenarios over a dataset and write a JSON result.

Every condition is a scenario: the projection that ``index`` would use,
``prefix.fields``, ``suffix.fields`` and ``bm25``. A scenario manifest given with
``--scenario FILE`` is one condition, named after the stem of the file. Without
one, the conditions are built from the tag preset of the dataset:

* ``baseline``: no projection.
* ``tags_embedding``: the tags before the embedded text only.
* ``tags_both``: the tags before the embedded text and in the keyword index.
* ``tags_suffix`` (with ``--suffix``): the tags after the embedded text.
* ``without:<label>`` (with ``--ablate``): ``tags_both`` without one tag.

Each condition is searched vector-only and hybrid, at several ``top_k``. Scores
follow the Anthropic cookbook (see :mod:`.metrics`). Every other condition is
compared with the baseline by paired bootstrap on the per-query score and by an
exact McNemar test on "all golden chunks found".

Run from the repository root:

    $ .venv/bin/python -m scripts.benchmark_tagged \\
        --scenario fixtures/scenarios/title.yaml --scenario my-tags.yaml
"""

import argparse
import datetime
import json
import random
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from development.datasets import LOADERS, Dataset
from development.paths import BENCHMARK_CACHE, BENCHMARK_RESULTS, REPO_ROOT
from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.base import embed_queries
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.evaluation import metrics
from duckdb_vectors.evaluation.evaluate import BASELINE, Scenario
from duckdb_vectors.manifest import load_manifest
from duckdb_vectors.store import VectorStore

DEFAULT_BACKEND = "local:minishlab/potion-multilingual-128M"
DEFAULT_KS = (5, 10, 20)
COST_SAMPLE = 100
CONDITIONS = (BASELINE, "tags_embedding", "tags_both")
_REPO = REPO_ROOT
_CACHE = BENCHMARK_CACHE
_RESULTS = BENCHMARK_RESULTS


class CachedEmbedder:
    """Embeds each distinct text once per run and shares it across conditions.

    Conditions overlap heavily: several embed the same text, and every search
    repeats its query for each ``k``.
    The vectors are exactly the ones the wrapped embedder returns.
    """

    def __init__(self, embedder) -> None:
        self._embedder = embedder
        self._cache: dict[str, list[float]] = {}

    @property
    def model_identifier(self) -> str:
        return self._embedder.model_identifier

    @property
    def dimensions(self) -> int:
        return self._embedder.dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        missing = list(dict.fromkeys(t for t in texts if t not in self._cache))
        if missing:
            for text, vector in zip(
                missing, self._embedder.embed(missing), strict=True
            ):
                self._cache[text] = vector
        return [self._cache[text] for text in texts]

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        """Queries are embedded with the query prompt of the model, if any."""
        return embed_queries(self._embedder, texts)


def label_of(spec: str) -> str:
    """The label of a ``label: $.path`` tag spec."""
    return spec.partition(":")[0].strip()


def scenario_from_manifest(path: Path) -> Scenario:
    """The projection of a scenario manifest, named after its stem."""
    manifest = load_manifest(path)
    return Scenario(
        name=path.stem.lstrip("."),
        prefix_fields=manifest.prefix.fields,
        suffix_fields=manifest.suffix.fields,
        bm25=manifest.bm25,
    )


def preset_scenarios(
    tag_fields: list[str], suffix: bool = False, ablate: bool = False
) -> list[Scenario]:
    """The conditions built from a tag preset, after the baseline.

    ``tags_suffix`` puts the tags after the chunk text, an ablation of
    placement. ``without:<label>`` is ``tags_both`` with one tag removed, the
    leave-one-tag-out ablation.
    """
    scenarios = [
        Scenario(name="tags_embedding", prefix_fields=tag_fields),
        Scenario(name="tags_both", prefix_fields=tag_fields, bm25=True),
    ]
    if suffix:
        scenarios.append(Scenario(name="tags_suffix", suffix_fields=tag_fields))
    if ablate:
        for spec in tag_fields:
            kept = [other for other in tag_fields if other != spec]
            scenarios.append(
                Scenario(
                    name=f"without:{label_of(spec)}", prefix_fields=kept, bm25=True
                )
            )
    return scenarios


def reference_of(condition: str) -> str | None:
    """The condition a condition is compared with besides the baseline."""
    if condition.startswith("without:"):
        return "tags_both"
    return {"tags_suffix": "tags_embedding"}.get(condition)


def cold_embed_ms(store: VectorStore, chunks: list, backend: str) -> float:
    """Milliseconds per chunk to embed a sample of this condition's texts.

    Measured with a fresh embedder, because the run shares vectors between
    conditions and so cannot time them. Longer prefixes cost more tokens.
    """
    sample = chunks[:: max(1, len(chunks) // COST_SAMPLE)][:COST_SAMPLE]
    texts = store.embedded_texts(sample)
    fresh = resolve_embedder(backend)
    fresh.embed(texts[:1])  # load the model before timing
    started = time.perf_counter()
    fresh.embed(texts)
    return (time.perf_counter() - started) * 1000 / len(texts)


def cold_query_embed_ms(dataset: Dataset, backend: str) -> float:
    """Milliseconds to embed one query with a fresh embedder.

    Search timings in a run exclude this: the embedder is shared, so a repeated
    query costs nothing. Add it to ``p50_ms`` for the latency a caller sees.
    """
    texts = [query.text for query in dataset.queries[:COST_SAMPLE]]
    fresh = resolve_embedder(backend)
    fresh.embed(texts[:1])
    started = time.perf_counter()
    for text in texts:
        fresh.embed([text])
    return (time.perf_counter() - started) * 1000 / len(texts)


def build_store(
    dataset: Dataset,
    db_path: Path,
    backend: str,
    scenario: Scenario,
    embedder=None,
) -> VectorStore:
    """Index the dataset's chunks under one scenario."""
    settings = Settings(
        db_path=str(db_path),
        backend=backend,
        prefix_fields=scenario.prefix_fields,
        suffix_fields=scenario.suffix_fields,
        bm25=scenario.bm25,
    )
    store = VectorStore(settings=settings, embedder=embedder)
    chunks = dataset.chunks
    texts = store.embedded_texts(chunks)
    vectors = store.embedder.embed(texts)
    rows = [
        (
            chunk,
            compute_etag(text, store.embedder.model_identifier, store.dimensions),
            vector,
        )
        for chunk, text, vector in zip(chunks, texts, vectors, strict=True)
    ]
    store._write_rows(rows, datetime.datetime.now(datetime.UTC))
    store.close()
    return store


def evaluate(
    store: VectorStore, dataset: Dataset, ks: tuple[int, ...], hybrid: bool
) -> dict:
    """Per-query scores and latency at each ``k`` for one search mode."""
    result: dict = {}
    for k in ks:
        scores, reciprocal, passes, timings = [], [], [], []
        for query in dataset.queries:
            started = time.perf_counter()
            hits = store.query(query.text, top_k=k, hybrid=hybrid)
            timings.append((time.perf_counter() - started) * 1000)
            retrieved = [hit.chunk.chunk_id for hit in hits]
            score = (
                metrics.score_alternatives(retrieved, query.alternatives)
                if query.alternatives
                else metrics.score_query(retrieved, query.golden)
            )
            scores.append(score)
            passes.append(score == 1.0)
            reciprocal.append(metrics.reciprocal_rank(retrieved, query.golden))
        result[str(k)] = {
            "pass": metrics.mean(scores),
            "failure": 1 - metrics.mean(scores),
            "mrr": metrics.mean(reciprocal),
            "p50_ms": statistics.median(timings),
            "scores": scores,
            "all_found": passes,
        }
    store.close()
    return result


def compare(baseline: dict, other: dict) -> dict:
    """Paired bootstrap and McNemar of ``other`` against ``baseline``."""
    out = {}
    for k, base in baseline.items():
        diff, low, high = metrics.paired_bootstrap(base["scores"], other[k]["scores"])
        gained, lost, p = metrics.mcnemar(base["all_found"], other[k]["all_found"])
        out[k] = {
            "pass_difference": diff,
            "ci95": [low, high],
            "queries_gained": gained,
            "queries_lost": lost,
            "mcnemar_p": p,
        }
    return out


def _git_state() -> dict:
    def run(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=_REPO, capture_output=True, text=True, check=False
        ).stdout.strip()

    return {
        "sha": run("rev-parse", "HEAD"),
        "dirty": bool(run("status", "--porcelain")),
    }


def run_benchmark(
    dataset: Dataset,
    backend: str,
    scenarios: list[Scenario],
    ks: tuple[int, ...] = DEFAULT_KS,
    sample: dict | None = None,
) -> dict:
    """Run the baseline and every scenario in vector-only and hybrid mode."""
    conditions = [Scenario(name=BASELINE), *scenarios]
    names = [scenario.name for scenario in conditions]
    if len(set(names)) != len(names):
        raise ValueError(f"two scenarios share a name: {names}")
    results: dict = {}
    embedder = CachedEmbedder(resolve_embedder(backend))
    with tempfile.TemporaryDirectory() as directory:
        for number, scenario in enumerate(conditions):
            started = time.perf_counter()
            db = Path(directory) / f"{number}.duckdb"
            store = build_store(dataset, db, backend, scenario, embedder)
            index_seconds = time.perf_counter() - started
            store = VectorStore(settings=store.settings, embedder=embedder)
            results[scenario.name] = {
                "index_seconds": index_seconds,
                "embed_ms_per_chunk": cold_embed_ms(store, dataset.chunks, backend),
                "db_bytes": db.stat().st_size,
                "vector": evaluate(store, dataset, ks, hybrid=False),
                "hybrid": evaluate(store, dataset, ks, hybrid=True),
            }
    for condition, outcome in results.items():
        for key, other in (("versus_baseline", "baseline"), ("versus_reference", None)):
            other = other or reference_of(condition)
            if other is None or other == condition or other not in results:
                continue
            outcome[key] = {
                "against": other,
                **{
                    mode: compare(results[other][mode], outcome[mode])
                    for mode in ("vector", "hybrid")
                },
            }
    return {
        "git": _git_state(),
        "dataset": {
            "name": dataset.name,
            "chunks": len(dataset.chunks),
            "queries": len(dataset.queries),
            "sources": dataset.sources,
            "quality": dataset.quality,
            "query_sample": sample,
        },
        "backend": backend,
        "query_embed_ms": cold_query_embed_ms(dataset, backend),
        "scenarios": {
            scenario.name: scenario.model_dump(exclude={"name"})
            for scenario in conditions
        },
        "tag_fields": _fields_of(scenarios),
        "ks": list(ks),
        "conditions": results,
    }


def _fields_of(scenarios: list[Scenario]) -> list[str]:
    """Every field the scenarios project, once, in order: the tags analysed."""
    fields = [f for s in scenarios for f in s.prefix_fields + s.suffix_fields]
    return list(dict.fromkeys(fields))


def summarize(report: dict) -> str:
    """A short text table of Pass@k and failure@k per condition and mode."""
    ks = report["ks"]
    lines = [
        f"{report['dataset']['name']}  {report['backend']}  "
        f"tags={report['tag_fields']}",
        "condition        mode    " + "  ".join(f"pass@{k:<3}" for k in ks),
    ]
    for condition, outcome in report["conditions"].items():
        for mode in ("vector", "hybrid"):
            cells = "  ".join(f"{outcome[mode][str(k)]['pass']:.3f}  " for k in ks)
            lines.append(f"{condition:<22} {mode:<7} {cells}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dataset", choices=sorted(LOADERS), default="anthropic")
    parser.add_argument("--embeddings", default=DEFAULT_BACKEND)
    parser.add_argument(
        "--scenario",
        dest="scenarios",
        type=Path,
        action="append",
        default=[],
        help="a scenario manifest, one condition named after its stem; repeat",
    )
    parser.add_argument(
        "--conditions",
        nargs="+",
        default=None,
        help="run only these conditions, besides the baseline",
    )
    parser.add_argument("--top-k", nargs="+", type=int, default=list(DEFAULT_KS))
    parser.add_argument("--limit-queries", type=int, default=None)
    parser.add_argument(
        "--sample-queries",
        type=int,
        default=None,
        help="use a seeded random sample of this many queries",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--ablate",
        action="store_true",
        help="add a without:<label> condition per preset tag (leave one tag out)",
    )
    parser.add_argument(
        "--suffix",
        action="store_true",
        help="add the tags_suffix condition (preset tags after the chunk text)",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    dataset = LOADERS[args.dataset](_CACHE)
    scenarios = [scenario_from_manifest(path) for path in args.scenarios] or (
        preset_scenarios(dataset.default_tag_fields, args.suffix, args.ablate)
    )
    if args.conditions is not None:
        scenarios = [s for s in scenarios if s.name in args.conditions]
    sample = None
    if args.limit_queries:
        dataset.queries = dataset.queries[: args.limit_queries]
    if args.sample_queries and args.sample_queries < len(dataset.queries):
        total = len(dataset.queries)
        picked = sorted(
            random.Random(args.seed).sample(range(total), args.sample_queries)
        )
        dataset.queries = [dataset.queries[i] for i in picked]
        sample = {"size": args.sample_queries, "of": total, "seed": args.seed}
    report = run_benchmark(
        dataset, args.embeddings, scenarios, tuple(args.top_k), sample
    )
    _RESULTS.mkdir(parents=True, exist_ok=True)
    name = args.embeddings.replace(":", "_").replace("/", "_")
    stem = f"{report['git']['sha'][:8]}-{dataset.name}-{name}"
    if sample:
        stem += f"-q{sample['size']}"
    if args.scenarios:
        stem += "-" + "-".join(path.stem.lstrip(".") for path in args.scenarios)
    elif args.ablate or args.suffix:
        stem += "-ablation"
    output = args.output or _RESULTS / f"{stem}.json"
    output.write_text(json.dumps(report, indent=1))
    print(summarize(report))
    print(f"\nwrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
