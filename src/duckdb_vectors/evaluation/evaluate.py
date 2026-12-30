"""Evaluate tagged retrieval on a prepared knowledge base.

The knowledge base is a folder of pages, possibly carrying section contexts,
breadcrumbs and notes (``annotate``), and a validation set (the question
commands, or a benchmark loader). A run scores one scenario: the projection
that ``index`` would use, ``prefix.fields``, ``suffix.fields`` and ``bm25``, as
the manifest given with ``--manifest`` and the flags resolve it. Every
condition indexes the same chunks:

* ``baseline``: no projection.
* ``scenario``: the prefix and suffix fields in the embedded text, and in the
  keyword index too when ``bm25`` is set, exactly as ``index`` builds it.

Two scenarios are two runs, typically two manifests that share ``pages`` and
``work`` and so the questions and their grades; their result files carry the
scenario name and are compared with :func:`compare_results`. Each condition is
searched vector-only and hybrid; one search at the largest ``k`` gives every
smaller ``k``. Scores per query: Pass@k (share of golden chunks found, as in
the Anthropic cookbook), failure@k, all-found, MRR and graded nDCG@k. The
scenario is compared with the baseline by a paired bootstrap interval and a
sign-flip test, over all queries and per stratum. The run writes one JSON file
keyed by the git SHA of the knowledge base, when it is in a git work tree.

Every condition cuts the pages with the same chunker spec, the ``chunking``
section of the manifest. Two chunkings are compared from two work folders, one
per chunking, judged on the same questions (``import-questions --from``), with
:func:`compare_results` as well.
"""

import subprocess
import tempfile
import time
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.config import Settings
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.evaluation import metrics
from duckdb_vectors.evaluation.quotes import (
    EFFECTIVE,
    FILE_NAME,
    resolve,
    stale_questions,
)
from duckdb_vectors.evaluation.reference import ReferenceSet, load_reference_set
from duckdb_vectors.evaluation.support import (
    CachedEmbedder,
    chunk_folder,
    read_json,
    write_json,
)
from duckdb_vectors.evaluation.validation import Item, ValidationSet, split_digest
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore
from duckdb_vectors.tagging import parse_tag_fields, project_placed, projected_text

DEFAULT_KS = (5, 10, 20)
TIMING_REPEATS = 3
BASELINE = "baseline"
SCENARIO = "scenario"


class Scenario(BaseModel):
    """The projection of one run: what ``index`` would embed and match.

    ``name`` goes into the result file name, so that several scenarios can be
    scored in one work folder: the stem of the manifest, or ``flags``.
    """

    name: str = "flags"
    prefix_fields: list[str] = []
    suffix_fields: list[str] = []
    bm25: bool = False
    skos_scheme: str | None = None


def conditions_for(scenario: Scenario) -> dict[str, Scenario]:
    """Condition name to its projection: the baseline, then the scenario."""
    return {BASELINE: Scenario(name=BASELINE), SCENARIO: scenario}


class Questions(BaseModel):
    """The questions of one run, where they came from, and those left out."""

    validation: ValidationSet
    origin: dict
    stale: list[str] = []
    unreachable: list[str] = []
    placement: dict[str, tuple[str, str]] = {}  # id: (split, stratum)

    def excluded(self, split: str, strata: list[str] | None) -> dict:
        """The stale and unreachable ids in the split and strata asked for."""

        def keep(ids: list[str]) -> list[str]:
            return [
                i
                for i in ids
                if (split == "all" or self.placement[i][0] == split)
                and (not strata or self.placement[i][1] in strata)
            ]

        return {"stale": keep(self.stale), "unreachable": keep(self.unreachable)}


def questions_file(folder: Path, reference_set: Path | None = None) -> Path | None:
    """The reference set given, else ``.questions-and-answers.yaml`` of the
    pages when it exists."""
    if reference_set is not None:
        return Path(reference_set)
    path = Path(folder) / FILE_NAME
    return path if path.is_file() else None


def scored_questions(
    reference: ReferenceSet,
    folder: Path,
    chunks: list[Chunk] | None,
    path: Path | None = None,
    channel: str = EFFECTIVE,
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> Questions:
    """The questions a run scores from a question file.

    The set is checked against the pages under ``folder``, then its quotes are
    resolved into ``chunks``; the stale and the unreachable questions are left
    out and listed. ``channel`` picks the grade that resolves a quote. ``rules``
    and ``recursive`` tell the pages where a quote is searched.
    """
    corpus = Path(folder).name
    origin = {
        "path": str(path) if path else None,
        "digest": reference.digest(),
        "grades": channel,
    }
    placement = {q.id: (q.split, "skos") for q in reference.questions}
    stale = stale_questions(reference, folder, rules, recursive)
    fresh = reference.model_copy(
        update={"questions": [q for q in reference.questions if q.id not in stale]}
    )
    items, unreachable = resolve(fresh, chunks or [], channel)
    every = ValidationSet(
        corpus=corpus,
        items=[
            Item(id=q.id, text=q.question, stratum="skos", split=q.split)
            for q in reference.questions
        ],
    )
    split = {"digest": split_digest(every)}
    return Questions(
        validation=ValidationSet(corpus=corpus, items=items, split=split),
        origin=origin,
        stale=sorted(stale),
        unreachable=unreachable,
        placement=placement,
    )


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


def index_path(index_dir: Path, model_name: str, name: str) -> Path:
    """The kept index of one projection: ``<model>-<name>.duckdb``."""
    safe = name.replace(":", "-").replace("+", "_")
    return index_dir / f"{model_name}-{safe}.duckdb"


def embed_seconds(embedder, chunks: list[Chunk], scenario: Scenario) -> float:
    """Seconds the embedder takes for the texts of one condition, uncached.

    The evaluation shares one caching embedder between conditions, so its own
    index time hides the cost of the longer texts. The texts are rebuilt here the
    way the store builds them and embedded once by the wrapped model.
    """
    prefix = parse_tag_fields(scenario.prefix_fields)
    suffix = parse_tag_fields(scenario.suffix_fields)
    if prefix or suffix:
        heads, tails = project_placed(
            [chunk.metadata for chunk in chunks], prefix, suffix
        )
        texts = [
            projected_text(c.text, h, t)
            for c, h, t in zip(chunks, heads, tails, strict=True)
        ]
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
    scenario: Scenario,
    embedder,
    chunker_spec: str = "composite",
    rules: WalkRules | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
):
    """Index ``folder`` as ``duckdb-vectors index`` does, and return the store.

    This is the indexer itself, so a ``db_path`` kept between runs reuses every
    vector whose etag it already holds. ``rules``, ``recursive`` and ``exclude``
    are those of ``index_folder``.
    """
    settings = Settings(
        db_path=str(db_path),
        backend=backend,
        prefix_fields=scenario.prefix_fields,
        suffix_fields=scenario.suffix_fields,
        bm25=scenario.bm25,
        skos_scheme=scenario.skos_scheme,
    )
    store = VectorStore(settings=settings, embedder=embedder)
    index_folder(
        store,
        folder,
        chunker=resolve_chunker(chunker_spec),
        recursive=recursive,
        exclude=exclude,
        rules=rules,
    )
    return store


def run_evaluation(
    folder: Path,
    items: list[Item],
    backend: str,
    scenario: Scenario,
    ks: tuple[int, ...] = DEFAULT_KS,
    embedder=None,
    time_embedding: bool = False,
    index_dir: Path | None = None,
    chunker_spec: str = "composite",
    chunks: list[Chunk] | None = None,
    rules: WalkRules | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
) -> dict:
    """Index and search the baseline and the scenario; returns the report
    without metadata.

    Each condition is one index of ``folder`` built by the indexer. With
    ``index_dir``, the index is kept there, one file per model and projection,
    named after the scenario, and a later run, on another split or another
    scenario, embeds only the chunks whose etag is not in it. Without it,
    indexes are temporary. ``rules``, ``recursive`` and ``exclude`` tell the files
    to read, as for ``index_folder``.
    """
    return run_conditions(
        folder,
        items,
        backend,
        conditions_for(scenario),
        ks,
        embedder,
        time_embedding,
        index_dir,
        chunker_spec,
        chunks,
        rules,
        recursive,
        exclude,
    )


def run_conditions(
    folder: Path,
    items: list[Item],
    backend: str,
    conditions: dict[str, Scenario],
    ks: tuple[int, ...] = DEFAULT_KS,
    embedder=None,
    time_embedding: bool = False,
    index_dir: Path | None = None,
    chunker_spec: str = "composite",
    chunks: list[Chunk] | None = None,
    rules: WalkRules | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
) -> dict:
    """Index and search every condition once; the first must be the baseline.

    A campaign passes the baseline and all its scenarios here, so the baseline
    is built and searched once and every scenario is scored on the same chunks
    and the same embedder cache.
    """
    if next(iter(conditions), None) != BASELINE:
        raise ValueError("the first condition must be the baseline")
    if chunks is None:
        chunks = chunk_folder(folder, chunker_spec, rules, recursive, exclude)
    plain = embedder or resolve_embedder(backend)
    embedder = embedder or CachedEmbedder(plain)
    if time_embedding:
        plain.embed([chunk.text for chunk in chunks[:8]])  # load and warm up
    results: dict = {}
    model_name = backend.replace(":", "_").replace("/", "_")
    if index_dir:
        index_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        for index, (condition, projection) in enumerate(conditions.items()):
            started = time.perf_counter()
            if index_dir:
                path = index_path(index_dir, model_name, projection.name)
            else:
                path = Path(directory) / f"{index}.duckdb"
            store = open_index(
                folder,
                path,
                backend,
                projection,
                embedder,
                chunker_spec,
                rules,
                recursive,
                exclude,
            )
            results[condition] = {
                "index_seconds": time.perf_counter() - started,
                "vector": evaluate(store, items, ks, hybrid=False),
                "hybrid": evaluate(store, items, ks, hybrid=True),
            }
            if time_embedding:
                results[condition]["embed_seconds"] = embed_seconds(
                    plain, chunks, projection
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
    excluded = report.get("excluded") or {}
    if any(excluded.values()):
        lines.append(
            f"left out: {len(excluded.get('stale', []))} stale, "
            f"{len(excluded.get('unreachable', []))} unreachable"
        )
    return "\n".join(lines)


def evaluate_retrieval(
    folder: Path,
    work: Path,
    embeddings: str,
    scenario: Scenario | None = None,
    split: str = "test",
    strata: list[str] | None = None,
    top_k: tuple[int, ...] = DEFAULT_KS,
    index_dir: Path | None = None,
    time_embedding: bool = False,
    results: Path | None = None,
    chunker_spec: str = "composite",
    reference_set: Path | None = None,
    grades: str = EFFECTIVE,
    rules: WalkRules | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
) -> tuple[dict, Path]:
    """Score one scenario against the baseline on the judged questions.

    The questions come from ``reference_set``, else from
    ``.questions-and-answers.yaml`` at the root of ``folder``, else from
    ``validation.json`` in ``work``. Returns the report and the path of the
    result file, in ``work/results/`` unless ``results`` is given; its name
    carries the scenario name. Raises ``ValueError`` when no questions are found,
    or when no valid item with golden evidence is left in the split.
    """
    scenario = scenario or Scenario()
    questions, chunks = load_questions(
        folder, work, chunker_spec, reference_set, grades, rules, recursive, exclude
    )
    validation = questions.validation
    excluded = questions.excluded(split, strata)
    items = select_items(validation, split, strata)
    if not items:
        raise ValueError(
            "no valid items with golden evidence in that split "
            f"({len(excluded['stale'])} stale, "
            f"{len(excluded['unreachable'])} unreachable)"
        )
    report = run_evaluation(
        folder,
        items,
        embeddings,
        scenario,
        tuple(top_k),
        time_embedding=time_embedding,
        index_dir=index_dir,
        chunker_spec=chunker_spec,
        chunks=chunks,
        rules=rules,
        recursive=recursive,
        exclude=exclude,
    )
    git = git_state(folder)
    report = {
        "git": git,
        "corpus": validation.corpus,
        "questions_from": questions.origin,
        "excluded": excluded,
        "backend": embeddings,
        "chunker": chunker_spec,
        "split": split,
        "split_digest": validation.split.get("digest"),
        "strata": sorted({item.stratum for item in items}),
        "queries": len(items),
        "scenario": scenario.model_dump(),
        "items": [item.id for item in items],
        "item_strata": [item.stratum for item in items],
        **report,
    }
    name = embeddings.replace(":", "_").replace("/", "_")
    stamp = git["sha"][:8] if git else "nogit"
    label = scenario.name.replace("/", "_")
    path = results or (
        work / "results" / f"{stamp}-{validation.corpus}-{label}-{name}-{split}.json"
    )
    write_json(path, report)
    return report, path


def load_questions(
    folder: Path,
    work: Path,
    chunker_spec: str = "composite",
    reference_set: Path | None = None,
    channel: str = EFFECTIVE,
    rules: WalkRules | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
) -> tuple[Questions, list[Chunk] | None]:
    """The questions of a run and the chunks their quotes were resolved on."""
    path = questions_file(folder, reference_set)
    if path is not None:
        reference = load_reference_set(path)
        chunks = chunk_folder(folder, chunker_spec, rules, recursive, exclude)
        return (
            scored_questions(
                reference, folder, chunks, path, channel, rules, recursive
            ),
            chunks,
        )
    validation_file = Path(work) / "validation.json"
    if validation_file.is_file():
        validation = ValidationSet.model_validate(read_json(validation_file))
        origin = {"path": str(validation_file), "version": None, "digest": None}
        return Questions(validation=validation, origin=origin), None
    raise ValueError(
        f"no questions: give --reference-set, or write {Path(folder) / FILE_NAME}, "
        f"or build {validation_file} with generate-questions"
    )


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
    groups: dict[str, list[str]] = {"all": list(shared)}
    for item in shared:
        if strata.get(item, "all") != "all":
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
        "base": {
            "chunker": base.get("chunker"),
            "split": base.get("split"),
            "scenario": (base.get("scenario") or {}).get("name"),
        },
        "other": {
            "chunker": other.get("chunker"),
            "split": other.get("split"),
            "scenario": (other.get("scenario") or {}).get("name"),
        },
        "shared_items": len(shared),
        "comparisons": out,
    }
