"""Tables and the pre-registered decision over ``kb_evaluate`` result files.

The primary comparison is ``context:both`` against the baseline, hybrid,
Pass@20, in the primary stratum of each corpus (``contextual`` where it exists,
``all`` otherwise). It "helps" when the 95% CI excludes zero and the sign-flip
p-value survives a Holm correction over every primary test given.

    $ .venv/bin/python -m scripts.benchmark_kb_analyze \\
        tmp/kb/*/results/test-*.json

With ``--conditions T:both H:both TH:both``, the tags that cost nothing are
tested instead: every (corpus, embedder, condition) test goes into one Holm
family, and each condition is reported against the rule for a default. A
condition becomes a default when its gain is positive and significant on at
least three corpora with at least two embedders, no corpus and embedder shows a
significant loss, and the time to embed with ``potion-256`` grows by less than
20%.
"""

import argparse
import json
from pathlib import Path

from duckdb_vectors.embedders.registry import canonical_embeddings
from duckdb_vectors.evaluation.metrics import holm

PRIMARY = "context:both"
MODE = "hybrid"
K = "20"
MIN_CORPORA = 3
MIN_EMBEDDERS = 2
MAX_TIME_GROWTH = 0.20
DEFAULT_EMBEDDER = "potion-256"
SHORT = {
    "local:minishlab/potion-multilingual-128M": "potion-256",
    "local:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": ("MiniLM-384"),
    "local:sentence-transformers/paraphrase-multilingual-mpnet-base-v2": "mpnet-768",
    "local:google/embeddinggemma-300m": "gemma-768",
    "local:BAAI/bge-small-en-v1.5": "bge-small-384",
}


def primary_stratum(report: dict) -> str:
    return "contextual" if "contextual" in report["strata"] else "all"


def cell(entry: dict, metric: str = "pass") -> str:
    test = entry[metric]
    low, high = test["ci95"]
    star = " *" if low > 0 or high < 0 else ""
    return f"{test['difference']:+.3f} [{low:+.3f}, {high:+.3f}]{star}"


def decisions(reports: list[dict]) -> dict[str, bool]:
    pvalues = {}
    for report in reports:
        stratum = primary_stratum(report)
        entry = report["versus_baseline"][PRIMARY][MODE][K][stratum]
        pvalues[key(report)] = entry["pass"]["p"]
    rejected = holm(pvalues)
    out = {}
    for report in reports:
        stratum = primary_stratum(report)
        entry = report["versus_baseline"][PRIMARY][MODE][K][stratum]
        low, high = entry["pass"]["ci95"]
        out[key(report)] = rejected[key(report)] and (low > 0 or high < 0)
    return out


def key(report: dict) -> str:
    return f"{report['corpus']} / {embedder_of(report)}"


def embedder_of(report: dict) -> str:
    return SHORT.get(canonical_embeddings(report["backend"]), report["backend"])


def tests(reports: list[dict], conditions: list[str]) -> dict[str, dict]:
    """Every (corpus, embedder, condition) test, with the Holm family verdict.

    Each entry holds the ``difference``, the interval ``low`` and ``high``, the
    ``p`` value and whether Holm over all the tests ``rejected`` the null.
    """
    found: dict[str, dict] = {}
    for report in reports:
        stratum = primary_stratum(report)
        for condition in conditions:
            entry = report["versus_baseline"][condition][MODE][K][stratum]["pass"]
            low, high = entry["ci95"]
            found[f"{key(report)} / {condition}"] = {
                "corpus": report["corpus"],
                "embedder": embedder_of(report),
                "condition": condition,
                "difference": entry["difference"],
                "low": low,
                "high": high,
                "p": entry["p"],
            }
    rejected = holm({name: found[name]["p"] for name in found})
    for name, entry in found.items():
        entry["rejected"] = rejected[name]
        entry["gain"] = entry["rejected"] and entry["low"] > 0
        entry["loss"] = entry["rejected"] and entry["high"] < 0
    return found


def time_growth(reports: list[dict], condition: str) -> float | None:
    """Largest growth of the time to embed against the baseline, default embedder.

    ``None`` when no report of the default embedder recorded ``embed_seconds``.
    """
    growths = []
    for report in reports:
        if embedder_of(report) != DEFAULT_EMBEDDER:
            continue
        results = report["conditions"]
        base = results["baseline"].get("embed_seconds")
        seconds = results[condition].get("embed_seconds")
        if base and seconds:
            growths.append(seconds / base - 1)
    return max(growths) if growths else None


def defaults(reports: list[dict], conditions: list[str]) -> dict[str, dict]:
    """Apply the rule for a default to each condition.

    Returns, per condition, the corpora with a gain per embedder, the losses,
    the time growth and the verdict ``passes``.
    """
    found = tests(reports, conditions)
    out = {}
    for condition in conditions:
        own = [e for e in found.values() if e["condition"] == condition]
        corpora: dict[str, set[str]] = {}
        for entry in own:
            if entry["gain"]:
                corpora.setdefault(entry["embedder"], set()).add(entry["corpus"])
        enough = [m for m, c in corpora.items() if len(c) >= MIN_CORPORA]
        losses = [f"{e['corpus']} / {e['embedder']}" for e in own if e["loss"]]
        growth = time_growth(reports, condition)
        out[condition] = {
            "gains": {m: sorted(c) for m, c in corpora.items()},
            "embedders_with_gain": len(enough),
            "losses": losses,
            "time_growth": growth,
            "passes": len(enough) >= MIN_EMBEDDERS
            and not losses
            and growth is not None
            and growth < MAX_TIME_GROWTH,
        }
    return out


def default_report(verdicts: dict[str, dict]) -> str:
    lines = []
    for condition, verdict in verdicts.items():
        growth = verdict["time_growth"]
        text = "unknown" if growth is None else f"{growth:+.0%}"
        lines.append(
            f"- {condition}: {'default' if verdict['passes'] else 'no default'}; "
            f"gain with {verdict['embedders_with_gain']} embedders, "
            f"{len(verdict['losses'])} significant losses, time to embed {text}"
        )
    return "\n".join(lines)


def table(
    reports: list[dict],
    strata: str | None = None,
    conditions: list[str] | None = None,
) -> str:
    """One row per corpus, embedder and stratum: baseline and gains at k=20."""
    conditions = conditions or [
        c for c in reports[0]["versus_baseline"] if c.endswith((":both", ":embedding"))
    ]
    header = ["Corpus / embedder", "Stratum", "Queries", "Baseline failure@20"]
    header += [f"{c} Pass@20" for c in conditions] + [f"Failure reduction, {PRIMARY}"]
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    for report in reports:
        groups = report["versus_baseline"][conditions[0]][MODE][K]
        for stratum, first in groups.items():
            if strata and stratum not in strata:
                continue
            if len(groups) == 2 and stratum != "all":
                continue  # one stratum only: its row repeats "all"
            row = [key(report), stratum, str(first["queries"])]
            row.append(f"{first['baseline_failure']:.3f}")
            for condition in conditions:
                row.append(cell(report["versus_baseline"][condition][MODE][K][stratum]))
            both = report["versus_baseline"].get(PRIMARY, {}).get(MODE, {})
            reduction = both.get(K, {}).get(stratum, {}).get("failure_reduction")
            row.append("" if reduction is None else f"{reduction:.0%}")
            lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--conditions", nargs="+", default=None)
    args = parser.parse_args(argv)
    reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.results]
    reports.sort(key=key)
    corpora: dict[str, list[dict]] = {}
    for report in reports:  # each corpus has its own tag sets, so its own table
        corpora.setdefault(report["corpus"], []).append(report)
    for group in corpora.values():
        print(table(group, conditions=args.conditions))
        print()
    if args.conditions:
        print(default_report(defaults(reports, args.conditions)))
        return 0
    for name, helps in decisions(reports).items():
        print(f"- {name}: {'helps' if helps else 'not shown'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
