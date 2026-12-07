"""Write one manifest per measured strategy and heading variant (#104).

Four strategies are measured, each with the body only and with the prefix of
its headings: the baseline, B (adaptive), C (paragraphs) and E (parent-child).
A (fixed depth) is covered by B, D (breakpoints) rarely beats C on pages with
headings, F (model boundaries) only runs on two chapters, and ``as-is`` sits
between ``none`` and ``prefixed``: their prototypes stay in
``scripts/benchmark_chunking_strategies.py``, unmeasured.

Every manifest indexes the chapter pages of the footnote measure (#103) with
the same embedder and ``chunking.footnotes: keep``, and has its own database
and work folder, so each strategy is pooled, judged and scored apart. The
strategy is set in the ``chunking`` section, next to ``max_depth``, with the
keys that the runner of ``scripts/benchmark_chunking_strategies.py`` reads:

    $ .venv/bin/python -m scripts.make_chunking_manifests
    $ .venv/bin/python -m scripts.benchmark_chunking_strategies \\
        -- --manifest tmp/footnotes/chunking/adaptive-prefixed.yaml pool-passages

Keys given with ``--chunking`` win over the manifest: use them for the sweep
of a size limit on dev. With ``--batch-bucket`` and ``--batch-role-arn``,
the manifests get a ``batch`` section, and ``judge-passages`` submits Bedrock
batch jobs at half the price of online calls.
"""

import argparse
from pathlib import Path

from scripts.benchmark_chunking_strategies import chunker_from_spec

FOLDER = Path("tmp/footnotes/chunking")
WORK_ROOT = Path("~/Public/pot42/fixtures/questions/HSVH-3.0.2")
EMBEDDER = "local:minishlab/potion-multilingual-128M"
JUDGE = "bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0"

# Name of the strategy in file names, and its keys before the headings option.
STRATEGY_KEYS: dict[str, dict[str, int]] = {
    "baseline": {},
    "adaptive": {"budget": 400, "min_words": 80},
    "paragraph": {"budget": 300},
    "parent": {"child_words": 120},
}
HEADINGS = ("none", "prefixed")

TEMPLATE = """\
# yaml-language-server: $schema=https://bernard357.github.io/duckdb-vectors/manifest.schema.json
# Chunking benchmark of issue #104: {name}, headings {headings}.
# Written by scripts/make_chunking_manifests.py; run every command through
# scripts/benchmark_chunking_strategies.py, which reads the strategy keys of
# the chunking section.
version: 1
pages: {pages}
recursive: false
database: {name}.duckdb
work: {work}
top_k: 20
embeddings:
  model: {embedder}
chunking:
{keys}  footnotes: keep
  note_words: 60
  max_depth: 5
annotation:
  model: {judge}
  bedrock_region: ${{AWS_REGION:-eu-central-1}}
  write_to: sidematter
  workers: 8
"""
BATCH = """\
batch:
  bedrock_bucket: {bucket}
  bedrock_role_arn: {role}
"""


def keys_of(strategy: str, headings: str) -> str:
    """The strategy keys of the ``chunking`` section, as YAML lines."""
    keys = {"strategy": strategy, **STRATEGY_KEYS[strategy], "headings": headings}
    return "".join(f"  {key}: {value}\n" for key, value in keys.items())


def spec_of(strategy: str, headings: str) -> str:
    """The spec that the runner makes of these keys."""
    options = [f"{k}={v}" for k, v in STRATEGY_KEYS[strategy].items()]
    return f"{strategy}:{','.join([*options, f'headings={headings}'])}"


def write_manifests(
    folder: Path = FOLDER,
    work_root: Path = WORK_ROOT,
    pages: str = "../pages",
    batch_bucket: str | None = None,
    batch_role_arn: str | None = None,
) -> list[Path]:
    """Write every manifest into ``folder`` and return their paths.

    The ``batch`` section is written when both the bucket and the role are
    given.
    """
    if bool(batch_bucket) != bool(batch_role_arn):
        raise ValueError("give both the batch bucket and the batch role ARN")
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for strategy in STRATEGY_KEYS:
        for headings in HEADINGS:
            spec = spec_of(strategy, headings)
            chunker_from_spec(spec)  # fail fast on a bad spec
            name = f"{strategy}-{headings}"
            path = folder / f"{name}.yaml"
            batch = (
                BATCH.format(bucket=batch_bucket, role=batch_role_arn)
                if batch_bucket
                else ""
            )
            path.write_text(
                TEMPLATE.format(
                    keys=keys_of(strategy, headings),
                    name=name,
                    headings=headings,
                    pages=pages,
                    work=work_root / f"chunking-{name}",
                    embedder=EMBEDDER,
                    judge=JUDGE,
                )
                + batch,
                encoding="utf-8",
            )
            written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--work-root", type=Path, default=WORK_ROOT)
    parser.add_argument("--batch-bucket", help="S3 bucket of Bedrock batch jobs")
    parser.add_argument("--batch-role-arn", help="service role of the batch jobs")
    args = parser.parse_args(argv)
    for path in write_manifests(
        args.folder,
        args.work_root,
        batch_bucket=args.batch_bucket,
        batch_role_arn=args.batch_role_arn,
    ):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
