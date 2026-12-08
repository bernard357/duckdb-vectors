"""Print the result of a campaign as Markdown, with its provenance.

Reads ``campaign.json`` from a campaign folder and prints, for every scenario in
the order of the campaign, the failure rate, the gain with its 95% interval,
the p-value and the Holm-adjusted p-value, then the gains per stratum, then
the provenance a reader needs to replay the run. A negative or insignificant
gain is printed like any other: nothing is hidden or reordered by gain.

    python summarize_campaign.py CAMPAIGN_FOLDER [--stratum contextual]

Exit 1 when the folder holds no campaign.json.
"""

import argparse
import io
import json
import sys
from pathlib import Path


def verdict(row: dict) -> str:
    """Counts, not shown, or a loss: the words of the evaluation standard."""
    low, high = row["ci95"]
    if row["significant"]:
        return "counts" if row["difference"] > 0 else "counted loss"
    if low > 0 or high < 0:
        return "not shown after correction"
    return "no effect shown"


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="The campaign folder.")
    parser.add_argument("--stratum", help="Also print this stratum's gains.")
    args = parser.parse_args(argv)
    path = args.folder / "campaign.json"
    if not path.is_file():
        print(f"{path}: not found", file=sys.stderr)
        return 1
    campaign = json.loads(path.read_text(encoding="utf-8"))
    k = campaign["k"]
    print(f"# Campaign on {campaign['corpus']}, {campaign['split']} split\n")
    print(
        f"{campaign['queries']} questions, Pass@{k}, {campaign['tests']} tests, "
        f"{campaign['correction']} at {campaign['alpha']}.\n"
    )
    print(
        f"| Scenario | Mode | Failure@{k} | Gain | 95% interval | p | p (Holm) | "
        "Verdict |\n| --- | --- | --- | --- | --- | --- | --- | --- |"
    )
    for row in campaign["scenarios"]:
        low, high = row["ci95"]
        print(
            f"| {row['name']} | {row['mode']} | {row['failure']:.3f} | "
            f"{row['difference']:+.3f} | [{low:+.3f}, {high:+.3f}] | "
            f"{row['p']:.4f} | {row['p_adjusted']:.4f} | {verdict(row)} |"
        )
    strata = sorted(
        {name for row in campaign["scenarios"] for name in row["strata"]} - {"all"}
    )
    chosen = [args.stratum] if args.stratum else strata
    for stratum in chosen:
        print(f"\n## Stratum {stratum}\n")
        print("| Scenario | Questions | Gain | 95% interval | p |")
        print("| --- | --- | --- | --- | --- |")
        for row in campaign["scenarios"]:
            cell = row["strata"].get(stratum)
            if not cell:
                print(f"| {row['name']} | 0 | - | - | - |")
                continue
            low, high = cell["ci95"]
            print(
                f"| {row['name']} | {cell['queries']} | {cell['difference']:+.3f} | "
                f"[{low:+.3f}, {high:+.3f}] | {cell['p']:.4f} |"
            )
    if any("embed_growth" in row for row in campaign["scenarios"]):
        print("\n## Time to embed\n")
        for row in campaign["scenarios"]:
            growth = row.get("embed_growth")
            shown = "n/a" if growth is None else f"{growth:+.0%}"
            print(f"- {row['name']}: {shown}")
    git = campaign.get("git") or {}
    reference = campaign["reference_set"]
    print("\n## Provenance\n")
    print(
        f"- reference set: {reference['digest']} "
        f"({reference['questions']} questions, {reference['licence']})"
    )
    print(f"- split digest: {campaign.get('split_digest')}")
    print(f"- embeddings: {campaign['backend']}; chunker: {campaign['chunker']}")
    print(
        f"- git: {git.get('sha', 'not a git work tree')}"
        + (" (dirty)" if git.get("dirty") else "")
    )
    print(f"- baseline: {campaign['baseline']['manifest']}")
    for name, digest in (campaign.get("vocabularies") or {}).items():
        print(f"- {name}: {digest}")
    for name, version in (campaign.get("prompt_versions") or {}).items():
        print(f"- prompt {name}: {version}")
    for row in campaign["scenarios"]:
        print(f"- scenario {row['name']}: {row['manifest_digest'][:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
