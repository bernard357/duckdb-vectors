"""Evaluate tagged retrieval on a prepared knowledge base.

The knowledge base is a folder of pages, possibly carrying section contexts
(``annotate``), and a validation set (the question commands, or a benchmark
loader). Every condition indexes the same chunks:

* ``baseline``: no tags.
* ``<set>:embedding``: the tag set in front of the embedded text.
* ``<set>:bm25``: the tag set in the keyword index only.
* ``<set>:both``: the tag set in the embedding and the keyword index.

A tag set is ``NAME=label: $.path;label: $.path``, for example
``context=context: $.retrieval.context``. ``free_tags`` adds the tag sets that
cost nothing to produce, from the reserved metadata keys: ``T`` (title), ``H``
(section headings), ``P`` (file path) and ``TH``; and for each tag set you name,
``TH<NAME>``, the title and headings with that set. Name your sets ``F`` for
existing front matter and ``C`` for section tags written by a model to get the
conditions ``THF`` and ``THC``. ``placements=("both",)`` keeps one condition per
set, as pre-registered. Each condition is searched vector-only and hybrid; one
search at the largest ``k`` gives every smaller ``k``. Scores per query: Pass@k
(share of golden chunks found, as in the Anthropic cookbook), failure@k,
all-found, MRR and graded nDCG@k. Every condition is compared with the baseline
by a paired bootstrap interval and a sign-flip test, over all queries and per
stratum. The run writes one JSON file keyed by the git SHA of the knowledge
base, when it is in a git work tree.

Every condition cuts the pages with the same chunker spec, the ``chunking``
section of the manifest. Two chunkings are compared from two work folders, one
per chunking, judged on the same questions (``import-questions --from``):
:func:`compare_results` pairs the scores of two result files on the items they
share.
"""

import subprocess
import tempfile
import time
from pathlib import Path

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.evaluation import metrics
from duckdb_vectors.evaluation.support import (
    CachedEmbedder,
    build_index,
    chunk_folder,
    read_json,
    write_json,
)
from duckdb_vectors.evaluation.validation import Item, ValidationSet
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore
from duckdb_vectors.tagging import parse_tag_fields, project_many, tagged_text

DEFAULT_KS = (5, 10, 20)
PLACEMENTS = ("embedding", "bm25", "both")
TIMING_REPEATS = 3
FREE_TAGS = {
    "T": ["title: $.document.title"],
    "H": ["headings: $.section.headings"],
    "P": ["path: $.document.path"],
    "TH": ["title: $.document.title", "headings: $.section.headings"],
}


def parse_tag_set(spec: str) -> tuple[str, list[str]]:
    """``NAME=spec;spec`` into ``(NAME, [spec, ...])``."""
    name, equals, fields = spec.partition("=")
    items = [item.strip() for item in fields.split(";") if item.strip()]
    if not equals or not name.strip() or not items:
        raise ValueError(f"expected NAME=label: $.path[;...], got {spec!r}")
    return name.strip(), items


def with_free_tags(tag_sets: dict[str, list[str]]) -> dict[str, list[str]]:
    """The free tag sets, the given ones, and ``TH`` plus each given one."""
    combined = {**FREE_TAGS, **tag_sets}
    for name, fields in tag_sets.items():
        combined[f"TH{name}"] = [*FREE_TAGS["TH"], *fields]
    return combined


def conditions_for(
    tag_sets: dict[str, list[str]], placements: tuple[str, ...] = PLACEMENTS
) -> dict[str, tuple[list[str], str]]:
    """Condition name to ``(tag_fields, placement)``, baseline first."""
    conditions: dict[str, tuple[list[str], str]] = {"baseline": ([], "none")}
    for name, fields in tag_sets.items():
        for placement in placements:
            conditions[f"{name}:{placement}"] = (fields, placement)
    return conditions


def select_items(
    validation: ValidationSet, split: str, strata: list[str] | None
) -> list[Item]:
    """Valid items with golden chunks, in the split and strata asked for."""
    return [
        item
        for item in validation.items
        if item.valid
        and (item.golden or item.alternatives)
        and (split == "all" or item.split == split)
        and (not strata or item.stratum in strata)
    ]


def grades_of(item: Item) -> dict[str, int]:
    """Graded relevance: judged grades, or 1 for each native golden chunk."""
    judged = {c: g for c, g in item.grades.items() if g > 0}
    if judged and item.stratum != "native":
        return judged
    native = {c: 1 for c in item.golden}
    for group in item.alternatives:
        native.update({c: 1 for c in group})
    return native or judged


def score(item: Item, retrieved: list[str], k: int) -> dict:
    top = retrieved[:k]
    share = (
        metrics.score_alternatives(top, item.alternatives)
        if item.alternatives
        else metrics.score_query(top, item.golden)
    )
    wanted = item.golden or [c for group in item.alternatives for c in group]
    return {
        "pass": share,
        "all_found": share == 1.0,
        "rr": metrics.reciprocal_rank(top, wanted),
        "ndcg": metrics.ndcg(top, grades_of(item), k),
    }


def evaluate(store, items: list[Item], ks: tuple[int, ...], hybrid: bool) -> dict:
    """Per-query scores at every ``k`` from one search at the largest ``k``."""
    deepest = max(ks)
    per_k: dict[str, dict[str, list]] = {
        str(k): {"pass": [], "all_found": [], "rr": [], "ndcg": []} for k in ks
    }
    timings = []
    for item in items:
        started = time.perf_counter()
        hits = store.query(item.text, top_k=deepest, hybrid=hybrid)
        timings.append((time.perf_counter() - started) * 1000)
        retrieved = [hit.chunk.chunk_id for hit in hits]
        for k in ks:
            for key, value in score(item, retrieved, k).items():
                per_k[str(k)][key].append(value)
    timings.sort()
    return {
        "p50_ms": timings[len(timings) // 2] if timings else 0.0,
        "k": {
            k: {
                "pass": metrics.mean(values["pass"]),
                "failure": 1 - metrics.mean(values["pass"]),
                "mrr": metrics.mean(values["rr"]),
                "ndcg": metrics.mean(values["ndcg"]),
                "scores": values["pass"],
                "ndcg_scores": values["ndcg"],
                "all_found": values["all_found"],
            }
            for k, values in per_k.items()
        },
    }


def compare(base: list[float], other: list[float]) -> dict:
    diff, low, high = metrics.paired_bootstrap(base, other)
    return {
        "difference": diff,
        "ci95": [low, high],
        "p": metrics.sign_flip_p(base, other),
    }


def comparisons(results: dict, items: list[Item]) -> dict:
    """Every condition against the baseline, over all queries and per stratum."""
    strata = sorted({item.stratum for item in items})
    groups = {"all": list(range(len(items)))}
    for stratum in strata:
        groups[stratum] = [i for i, item in enumerate(items) if item.stratum == stratum]
    out: dict = {}
    for condition, outcome in results.items():
        if condition == "baseline":
            continue
        out[condition] = {}
        for mode in ("vector", "hybrid"):
            out[condition][mode] = {}
            for k, values in outcome[mode]["k"].items():
                base = results["baseline"][mode]["k"][k]
                out[condition][mode][k] = {}
                for group, indexes in groups.items():
                    if not indexes:
                        continue
                    pick = [values["scores"][i] for i in indexes]
                    ref = [base["scores"][i] for i in indexes]
                    base_failure = 1 - metrics.mean(ref)
                    other_failure = 1 - metrics.mean(pick)
                    out[condition][mode][k][group] = {
                        "queries": len(indexes),
                        "baseline_failure": base_failure,
                        "failure": other_failure,
                        "failure_reduction": (base_failure - other_failure)
                        / base_failure
                        if base_failure
                        else 0.0,
                        "pass": compare(ref, pick),
                        "ndcg": compare(
                            [base["ndcg_scores"][i] for i in indexes],
                            [values["ndcg_scores"][i] for i in indexes],
                        ),
                    }
    return out


def git_state(folder: Path) -> dict | None:
    """The git state of ``folder`` when it is in a git work tree, else ``None``."""

    def run(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", *args],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    if run("rev-parse", "--is-inside-work-tree") != "true":
        return None
    return {
        "sha": run("rev-parse", "HEAD") or "",
        "dirty": bool(run("status", "--porcelain", "--", ".")),
    }


def index_path(index_dir: Path, model_name: str, condition: str) -> Path:
    """The kept index of one condition: ``<model>-<condition>.duckdb``."""
    safe = condition.replace(":", "-").replace("+", "_")
    return index_dir / f"{model_name}-{safe}.duckdb"


def embed_seconds(
    embedder, chunks: list[Chunk], fields: list[str], placement: str
) -> float:
    """Seconds the embedder takes for the texts of one condition, uncached.

    The evaluation shares one caching embedder between conditions, so its own
    index time hides the cost of the longer texts. The texts are rebuilt here the
    way the store builds them and embedded once by the wrapped model.
    """
    parsed = parse_tag_fields(fields)
    if parsed and placement in ("embedding", "both"):
        tags = project_many([chunk.metadata for chunk in chunks], parsed)
        texts = [tagged_text(c.text, t) for c, t in zip(chunks, tags, strict=True)]
    else:
        texts = [chunk.text for chunk in chunks]
    best = float("inf")
    for _ in range(TIMING_REPEATS):
        started = time.perf_counter()
        embedder.embed(texts)
        best = min(best, time.perf_counter() - started)
    return best


def open_index(
    folder: Path,
    db_path: Path,
    backend: str,
    fields: list[str],
    tag_bm25: bool,
    embedder,
    chunker_spec: str = "composite",
):
    """Index ``folder`` as ``duckdb-vectors index`` does, and return the store.

    This is the indexer itself, so a ``db_path`` kept between runs reuses every
    vector whose etag it already holds.
    """
    settings = Settings(
        db_path=str(db_path), backend=backend, tag_fields=fields, tag_bm25=tag_bm25
    )
    store = VectorStore(settings=settings, embedder=embedder)
    index_folder(store, folder, chunker=resolve_chunker(chunker_spec), recursive=True)
    return store


def run_evaluation(
    folder: Path,
    items: list[Item],
    backend: str,
    tag_sets: dict[str, list[str]],
    ks: tuple[int, ...] = DEFAULT_KS,
    embedder=None,
    placements: tuple[str, ...] = PLACEMENTS,
    time_embedding: bool = False,
    index_dir: Path | None = None,
    chunker_spec: str = "composite",
) -> dict:
    """Index and search every condition; returns the report without metadata.

    Each condition is one index of ``folder`` built by the indexer. With
    ``index_dir``, the index is kept there, one file per model and condition, and
    a later run, on another split for instance, embeds only the chunks whose etag
    is not in it. Without it, indexes are temporary. A tag set placed in the
    keyword index only (``bm25``) is the one case the indexer does not cover, and
    uses ``build_index`` on a temporary file.
    """
    chunks = chunk_folder(folder, chunker_spec)
    plain = embedder or resolve_embedder(backend)
    embedder = embedder or CachedEmbedder(plain)
    if time_embedding:
        plain.embed([chunk.text for chunk in chunks[:8]])  # load and warm up
    results: dict = {}
    model_name = backend.replace(":", "_").replace("/", "_")
    if index_dir:
        index_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        for index, (condition, (fields, placement)) in enumerate(
            conditions_for(tag_sets, placements).items()
        ):
            started = time.perf_counter()
            temporary = Path(directory) / f"{index}.duckdb"
            if placement == "bm25" or not index_dir:
                path = temporary
            else:
                path = index_path(index_dir, model_name, condition)
            if placement == "bm25":
                store = build_index(
                    chunks,
                    path,
                    backend,
                    tag_fields=fields,
                    tag_bm25=True,
                    embedder=embedder,
                    embed_tags=False,
                )
            else:
                store = open_index(
                    folder,
                    path,
                    backend,
                    fields,
                    placement == "both",
                    embedder,
                    chunker_spec,
                )
            results[condition] = {
                "index_seconds": time.perf_counter() - started,
                "vector": evaluate(store, items, ks, hybrid=False),
                "hybrid": evaluate(store, items, ks, hybrid=True),
            }
            if time_embedding:
                results[condition]["embed_seconds"] = embed_seconds(
                    plain, chunks, fields, placement
                )
            store.close()
    return {
        "chunks": len(chunks),
        "conditions": results,
        "versus_baseline": comparisons(results, items),
    }


def summary(report: dict, k: str = "20") -> str:
    """Failure@k and its reduction per condition, hybrid and vector-only.

    When the run did not score ``k``, the largest k of the run is shown.
    """
    first = next(iter(report["conditions"].values()), None)
    if first is not None and k not in first["vector"]["k"]:
        k = max(first["vector"]["k"], key=int)
    lines = [f"{'condition':24} {'mode':7} {'failure@' + k:>11} {'reduction':>10}"]
    for condition, outcome in report["conditions"].items():
        for mode in ("vector", "hybrid"):
            failure = outcome[mode]["k"][k]["failure"]
            versus = report["versus_baseline"].get(condition, {})
            reduction = versus.get(mode, {}).get(k, {}).get("all", {})
            text = f"{reduction['failure_reduction']:.0%}" if reduction else ""
            lines.append(f"{condition:24} {mode:7} {failure:11.3f} {text:>10}")
    return "\n".join(lines)


def evaluate_retrieval(
    folder: Path,
    work: Path,
    embeddings: str,
    tag_specs: list[str] | None = None,
    free_tags: bool = False,
    split: str = "test",
    strata: list[str] | None = None,
    top_k: tuple[int, ...] = DEFAULT_KS,
    placements: tuple[str, ...] = PLACEMENTS,
    index_dir: Path | None = None,
    time_embedding: bool = False,
    results: Path | None = None,
    manifest_fields: list[str] | None = None,
    chunker_spec: str = "composite",
) -> tuple[dict, Path]:
    """Score retrieval with and without tags on the judged questions of ``work``.

    ``tag_specs`` are ``NAME=spec;spec`` sets; ``manifest_fields`` are the
    ``tags.fields`` of the manifest, measured as the set ``manifest``. Returns
    the report and the path of the result file, in ``work/results/`` unless
    ``results`` is given. Raises ``ValueError`` when no valid item with golden
    chunks is in the split.
    """
    validation = ValidationSet.model_validate(read_json(work / "validation.json"))
    items = select_items(validation, split, strata)
    if not items:
        raise ValueError("no valid items with golden chunks in that split")
    tag_sets = dict(parse_tag_set(spec) for spec in tag_specs or [])
    if manifest_fields:
        tag_sets = {"manifest": list(manifest_fields), **tag_sets}
    if free_tags:
        tag_sets = with_free_tags(tag_sets)
    report = run_evaluation(
        folder,
        items,
        embeddings,
        tag_sets,
        tuple(top_k),
        placements=tuple(placements),
        time_embedding=time_embedding,
        index_dir=index_dir,
        chunker_spec=chunker_spec,
    )
    git = git_state(folder)
    report = {
        "git": git,
        "corpus": validation.corpus,
        "backend": embeddings,
        "chunker": chunker_spec,
        "split": split,
        "split_digest": validation.split.get("digest"),
        "strata": sorted({item.stratum for item in items}),
        "queries": len(items),
        "tag_sets": tag_sets,
        "items": [item.id for item in items],
        "item_strata": [item.stratum for item in items],
        **report,
    }
    name = embeddings.replace(":", "_").replace("/", "_")
    stamp = git["sha"][:8] if git else "nogit"
    path = results or (
        work / "results" / f"{stamp}-{validation.corpus}-{name}-{split}.json"
    )
    write_json(path, report)
    return report, path


def compare_results(base: dict, other: dict) -> dict:
    """Compare two result files of ``evaluate-retrieval`` on their shared items.

    Typically the same questions judged and scored under two chunkings. Every
    condition present in both is compared, ``other`` against ``base``, per mode,
    k and stratum, with a paired bootstrap interval and a sign-flip test. Raises
    ``ValueError`` when the files share no item.
    """
    base_index = {item: i for i, item in enumerate(base["items"])}
    other_index = {item: i for i, item in enumerate(other["items"])}
    shared = [item for item in base["items"] if item in other_index]
    if not shared:
        raise ValueError("the two result files share no item")
    strata = dict(zip(base["items"], base.get("item_strata", []), strict=False))
    groups: dict[str, list[str]] = {"all": shared}
    for item in shared:
        if item in strata:
            groups.setdefault(strata[item], []).append(item)
    out: dict = {}
    for condition in base["conditions"]:
        if condition not in other["conditions"]:
            continue
        out[condition] = {}
        for mode in ("vector", "hybrid"):
            out[condition][mode] = {}
            for k, values in base["conditions"][condition][mode]["k"].items():
                theirs = other["conditions"][condition][mode]["k"].get(k)
                if theirs is None:
                    continue
                out[condition][mode][k] = {}
                for group, items in groups.items():
                    ref = [values["scores"][base_index[i]] for i in items]
                    pick = [theirs["scores"][other_index[i]] for i in items]
                    out[condition][mode][k][group] = {
                        "queries": len(items),
                        "base_failure": 1 - metrics.mean(ref),
                        "failure": 1 - metrics.mean(pick),
                        "pass": compare(ref, pick),
                        "ndcg": compare(
                            [values["ndcg_scores"][base_index[i]] for i in items],
                            [theirs["ndcg_scores"][other_index[i]] for i in items],
                        ),
                    }
    return {
        "base": {"chunker": base.get("chunker"), "split": base.get("split")},
        "other": {"chunker": other.get("chunker"), "split": other.get("split")},
        "shared_items": len(shared),
        "comparisons": out,
    }
