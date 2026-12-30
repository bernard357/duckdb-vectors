"""A campaign: every projection of a knowledge base, scored on one reference set.

``evaluate-retrieval`` scores one scenario against the baseline. A campaign
scores a folder of scenario manifests in one run: the baseline is indexed and
searched once, every scenario is scored on the same questions, the same chunks
and the same embedder cache, and one Holm correction is applied across the
scenarios, so that ten projections tried at once do not yield one lucky gain.

The baseline manifest owns what every scenario must share: ``pages``, ``work``,
``embeddings``, ``chunking`` and ``annotation``. A scenario manifest sets its
projection (``prefix``, ``suffix``, ``bm25``, ``skos``); when it also sets one
of the shared keys, the value must equal the baseline's, or the campaign is
refused before anything is indexed, with the key and both values.

The campaign writes one result file per scenario, in the shape of
``evaluate-retrieval`` so that ``compare-results`` reads it, and
``campaign.json``, which records the provenance of the run: the reference-set
digest, the digest of each scenario manifest and of each vocabulary file, the
git state, the embedding model, the chunker spec, the prompt versions, the
number of tests, the unadjusted and adjusted p-values, the per-stratum gains
and, with ``--time-embedding``, the growth of the embedding time.
"""

import hashlib
from pathlib import Path

from pydantic import BaseModel

from duckdb_vectors.evaluation import metrics
from duckdb_vectors.evaluation.evaluate import (
    BASELINE,
    DEFAULT_KS,
    SCENARIO,
    Scenario,
    git_state,
    run_conditions,
    scored_questions,
    select_items,
)
from duckdb_vectors.evaluation.reference import ReferenceSet
from duckdb_vectors.evaluation.support import chunk_folder, write_json
from duckdb_vectors.manifest import Manifest, load_manifest

SHARED_KEYS = (
    "pages",
    "work",
    "embeddings",
    "chunking",
    "indexing",
    "recursive",
    "annotation",
)
ALPHA = 0.05
MANIFEST_SUFFIXES = (".yaml", ".yml")
VOCABULARIES = (".skos.ttl", ".skos.yaml", ".topics.yaml")


class CampaignError(ValueError):
    """The campaign cannot run; the message names the scenario and the key."""


class Entry(BaseModel):
    """One scenario of a campaign: its manifest and its projection."""

    name: str
    manifest: str
    digest: str
    scenario: Scenario


def file_digest(path: Path) -> str:
    """SHA-256 of the bytes of a file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def scenario_paths(folder: Path) -> list[Path]:
    """The scenario manifests of a folder, sorted by name."""
    folder = Path(folder)
    if not folder.is_dir():
        raise CampaignError(f"{folder}: not a folder of scenario manifests")
    found = sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix in MANIFEST_SUFFIXES
    )
    if not found:
        raise CampaignError(f"{folder}: no scenario manifest (*.yaml)")
    return found


def vocabulary_digests(folder: Path) -> dict[str, str]:
    """The SHA-256 of each vocabulary file at the root of the pages."""
    return {
        name: file_digest(Path(folder) / name)
        for name in VOCABULARIES
        if (Path(folder) / name).is_file()
    }


def name_of(path: Path) -> str:
    """The name of a scenario: the stem of its manifest, without a leading dot."""
    return Path(path).name.removesuffix(".yaml").removesuffix(".yml").lstrip(".")


def _value(manifest: Manifest, key: str) -> object:
    value: object = manifest
    for part in key.split("."):
        value = getattr(value, part)
    return value.model_dump() if isinstance(value, BaseModel) else value


def divergences(baseline: Manifest, scenario: Manifest) -> list[str]:
    """The shared keys the scenario sets to another value than the baseline."""
    found = []
    leaves = sorted(
        key
        for key in scenario.explicit
        if key.split(".")[0] in SHARED_KEYS
        and not any(other.startswith(key + ".") for other in scenario.explicit)
    )
    for key in leaves:
        try:
            theirs, ours = _value(scenario, key), _value(baseline, key)
        except AttributeError:
            continue
        if theirs != ours:
            found.append(f"{key} is {theirs!r} here and {ours!r} in the baseline")
    return found


def baseline_scheme(baseline: Manifest) -> str | None:
    """The SKOS scheme ``index`` would use with the baseline manifest.

    Its ``skos.scheme``, else the dot file of its pages, as for the settings of
    the command line.
    """
    from duckdb_vectors.config import _convention, resolve_setting

    value = resolve_setting("skos_scheme", None, baseline).value
    return _convention(value, baseline, "skos")


def entries_of(
    baseline: Manifest, paths: list[Path], fallback_skos: str | None
) -> list[Entry]:
    """Load and check every scenario manifest against the baseline.

    A scenario that names no SKOS scheme is scored with ``fallback_skos``, else
    with the scheme of the baseline, so a projection of ``$.skos`` finds the
    labels that ``index`` resolves.
    """
    fallback_skos = fallback_skos or baseline_scheme(baseline)
    entries: list[Entry] = []
    problems: list[str] = []
    names: set[str] = set()
    for path in paths:
        manifest = load_manifest(path)
        name = name_of(path)
        if name in (BASELINE, SCENARIO) or name in names:
            problems.append(f"{path}: the scenario name {name!r} is taken")
            continue
        names.add(name)
        problems += [f"{path}: {text}" for text in divergences(baseline, manifest)]
        skos = manifest.skos.scheme if "skos.scheme" in manifest.explicit else None
        fields = [*manifest.prefix.fields, *manifest.suffix.fields]
        if not (skos or fallback_skos) and any("$.skos" in f for f in fields):
            problems.append(
                f"{path}: projects $.skos, but no SKOS scheme was found: set "
                "skos.scheme in the scenario or the baseline, or put .skos.ttl "
                "beside the pages"
            )
            continue
        entries.append(
            Entry(
                name=name,
                manifest=str(path),
                digest=file_digest(path),
                scenario=Scenario(
                    name=name,
                    prefix_fields=manifest.prefix.fields,
                    suffix_fields=manifest.suffix.fields,
                    bm25=manifest.bm25,
                    skos_scheme=skos or fallback_skos,
                ),
            )
        )
    if problems:
        raise CampaignError(
            "the scenarios disagree with the baseline:\n" + "\n".join(problems)
        )
    return entries


def _mode(scenario: Scenario) -> str:
    """The search a scenario is judged by: hybrid when it feeds the keywords."""
    return "hybrid" if scenario.bm25 else "vector"


def _strata(versus: dict) -> dict:
    return {
        group: {
            "queries": row["queries"],
            "difference": row["pass"]["difference"],
            "ci95": row["pass"]["ci95"],
            "p": row["pass"]["p"],
            "failure_reduction": row["failure_reduction"],
        }
        for group, row in versus.items()
    }


def _own_files(manifest: Manifest) -> list[Path]:
    """What ``index`` never reads: the manifest, its work folder, its database."""
    paths = [Path(manifest.work), Path(manifest.database)]
    paths.append(Path(f"{manifest.database}.wal"))
    return [*paths, manifest.path] if manifest.path else paths


def run_campaign(
    reference: ReferenceSet,
    baseline: Manifest,
    entries: list[Entry],
    split: str = "test",
    k: str = "10",
    ks: tuple[int, ...] = DEFAULT_KS,
    index_dir: Path | None = None,
    results: Path | None = None,
    time_embedding: bool = False,
    embedder=None,
    reference_path: Path | None = None,
    channel: str = "effective",
) -> tuple[dict, Path]:
    """Score every scenario against one baseline; returns the campaign and its
    folder.

    The question file is resolved on the chunks of the baseline: its stale and
    unreachable questions are left out and listed in ``campaign.json``.
    """
    folder = Path(baseline.pages)
    backend = baseline.embeddings.model
    chunker = baseline.chunking.spec()
    rules, recursive = baseline.walk_rules(), baseline.recursive
    exclude = _own_files(baseline)
    chunks = chunk_folder(folder, chunker, rules, recursive, exclude)
    questions = scored_questions(
        reference,
        folder,
        chunks,
        reference_path,
        channel,
        rules,
        recursive,
    )
    validation = questions.validation
    excluded = questions.excluded(split, None)
    items = select_items(validation, split, None)
    if not items:
        raise CampaignError(
            f"no valid question with golden evidence in {split!r} "
            f"({len(excluded['stale'])} stale, "
            f"{len(excluded['unreachable'])} unreachable)"
        )
    if int(k) not in ks:
        ks = tuple(sorted({*ks, int(k)}))
    conditions = {BASELINE: Scenario(name=BASELINE)}
    conditions.update({entry.name: entry.scenario for entry in entries})
    report = run_conditions(
        folder,
        items,
        backend,
        conditions,
        ks,
        embedder=embedder,
        time_embedding=time_embedding,
        index_dir=index_dir,
        chunker_spec=chunker,
        chunks=chunks,
        rules=rules,
        recursive=recursive,
        exclude=exclude,
    )
    git = git_state(folder)
    digest = reference.digest()
    stamp = git["sha"][:8] if git else "nogit"
    target = (
        Path(results)
        if results
        else (
            Path(baseline.work) / "results" / f"campaign-{stamp}-{digest[:8]}-{split}"
        )
    )
    target.mkdir(parents=True, exist_ok=True)
    meta = {
        "git": git,
        "corpus": Path(folder).name,
        "backend": backend,
        "chunker": chunker,
        "split": split,
        "split_digest": validation.split.get("digest"),
        "reference_digest": digest,
        "questions_from": questions.origin,
        "excluded": excluded,
        "strata": sorted({item.stratum for item in items}),
        "queries": len(items),
        "items": [item.id for item in items],
        "item_strata": [item.stratum for item in items],
        "chunks": report["chunks"],
    }
    base = report["conditions"][BASELINE]
    pvalues: dict[str, float] = {}
    rows: list[dict] = []
    for entry in entries:
        mode = _mode(entry.scenario)
        versus = report["versus_baseline"][entry.name]
        overall = versus[mode][k]["all"]
        pvalues[entry.name] = overall["pass"]["p"]
        path = target / f"{entry.name}.json"
        write_json(
            path,
            {
                **meta,
                "scenario": entry.scenario.model_dump(),
                "conditions": {
                    BASELINE: base,
                    SCENARIO: report["conditions"][entry.name],
                },
                "versus_baseline": {SCENARIO: versus},
            },
        )
        row = {
            "name": entry.name,
            "manifest": entry.manifest,
            "manifest_digest": entry.digest,
            "projection": {
                "prefix_fields": entry.scenario.prefix_fields,
                "suffix_fields": entry.scenario.suffix_fields,
                "bm25": entry.scenario.bm25,
                "skos_scheme": entry.scenario.skos_scheme,
            },
            "result": str(path),
            "mode": mode,
            "baseline_failure": overall["baseline_failure"],
            "failure": overall["failure"],
            "failure_reduction": overall["failure_reduction"],
            "difference": overall["pass"]["difference"],
            "ci95": overall["pass"]["ci95"],
            "p": overall["pass"]["p"],
            "strata": _strata(versus[mode][k]),
        }
        if time_embedding:
            seconds = report["conditions"][entry.name]["embed_seconds"]
            row["embed_seconds"] = seconds
            row["embed_growth"] = (
                seconds / base["embed_seconds"] - 1 if base["embed_seconds"] else None
            )
        rows.append(row)
    adjusted = metrics.holm_adjusted(pvalues)
    rejected = metrics.holm(pvalues, ALPHA)
    for row in rows:
        row["p_adjusted"] = adjusted[row["name"]]
        row["significant"] = rejected[row["name"]]
    campaign = {
        **{key: meta[key] for key in ("git", "corpus", "backend", "chunker", "split")},
        "split_digest": meta["split_digest"],
        "questions_from": meta["questions_from"],
        "excluded": meta["excluded"],
        "reference_set": {
            "digest": digest,
            "questions": len(reference.questions),
        },
        "vocabularies": vocabulary_digests(baseline.vocabulary_folder),
        "baseline": {
            "manifest": str(baseline.path) if baseline.path else None,
            "manifest_digest": file_digest(baseline.path) if baseline.path else None,
            "embed_seconds": base.get("embed_seconds"),
        },
        "queries": len(items),
        "k": k,
        "metric": "pass",
        "correction": "holm",
        "alpha": ALPHA,
        "tests": len(pvalues),
        "scenarios": rows,
    }
    write_json(target / "campaign.json", campaign)
    return campaign, target


def summary(campaign: dict) -> str:
    """One line per scenario: the gain, its interval and both p-values.

    A negative or insignificant gain is printed like any other: the table never
    hides a scenario.
    """
    k = campaign["k"]
    lines = [
        f"{'scenario':24} {'mode':7} {'failure@' + k:>11} {'gain':>7} "
        f"{'95% interval':>17} {'p':>7} {'p(holm)':>8}"
    ]
    for row in campaign["scenarios"]:
        low, high = row["ci95"]
        lines.append(
            f"{row['name']:24} {row['mode']:7} {row['failure']:11.3f} "
            f"{row['difference']:+7.3f} [{low:+.3f}, {high:+.3f}] "
            f"{row['p']:7.4f} {row['p_adjusted']:8.4f}"
            + (" *" if row["significant"] else "")
        )
    lines.append(
        f"{campaign['tests']} tests, Holm at {campaign['alpha']}; reference set "
        f"{campaign['reference_set']['digest'][:16]}"
    )
    excluded = campaign.get("excluded") or {}
    if any(excluded.values()):
        lines.append(
            f"left out: {len(excluded.get('stale', []))} stale, "
            f"{len(excluded.get('unreachable', []))} unreachable"
        )
    return "\n".join(lines)
