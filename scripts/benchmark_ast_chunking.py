"""Benchmark AST chunking against text chunking on three real corpora (#139).

Corpora, all downloaded under ``tmp/benchmark``:

- ``anthropic``: the Contextual Retrieval codebase set (90 files from nine
  repositories, 248 queries with golden chunks) from ``anthropics/claude-cookbooks``.
- ``chebfun``: ``chebfun/chebfun``, a MATLAB toolbox (3435 ``.m`` files).
- ``tokio``: ``tokio-rs/tokio``, a Rust runtime (816 ``.rs`` files).

For each corpus, the text baseline is ``TextChunker`` per file and the AST side
is the tree-sitter walk of ``scripts.spike_code_chunking``. Queries are the real
Anthropic ones for the first corpus; for the two repositories they are mined
from parsed symbols ("where is NAME defined?"), deterministically sampled.

Run it with the grammars on the command line:

    $ UV_NO_SYNC=1 uv run --with tree-sitter --with tree-sitter-python \\
        --with tree-sitter-rust --with tree-sitter-java --with tree-sitter-cpp \\
        --with tree-sitter-matlab \\
        python -m scripts.benchmark_ast_chunking

The hashing embedder is a fixture, not a semantic model, so the retrieval
numbers show the effect of chunk boundaries, not of a real embedding model.
Pass ``--embeddings local:minishlab/potion-multilingual-128M`` for a real one.
"""

import argparse
import json
import statistics
from dataclasses import dataclass
from pathlib import Path

from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.evaluation.metrics import (
    mcnemar,
    paired_bootstrap,
    sign_flip_p,
)
from duckdb_vectors.evaluation.support import build_index
from duckdb_vectors.models import Chunk
from scripts.spike_code_chunking import AstBuilder, Symbol, load_language

SUFFIX_LANGUAGES = {
    ".java": "java",
    ".rs": "rust",
    ".cpp": "cpp",
    ".h": "cpp",
    ".c": "cpp",
    ".py": "python",
    ".m": "matlab",
}
TOP_K = 10
MINED_QUERIES = 60


@dataclass
class Document:
    """One source file of a corpus."""

    source: str
    path: Path
    language: str


@dataclass
class Query:
    """A question and the golden lines that locate its answer."""

    question: str
    source: str
    lines: list[str]


@dataclass
class Score:
    """One query's retrieval outcome."""

    pass1: float
    pass3: float
    pass10: float
    rank: float


def documents(root: Path) -> list[Document]:
    """Every file of ``root`` with a known language, sorted by source."""
    docs: list[Document] = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in SUFFIX_LANGUAGES:
            docs.append(
                Document(
                    path.relative_to(root).as_posix(),
                    path,
                    SUFFIX_LANGUAGES[path.suffix],
                )
            )
    return docs


def key_lines(content: str, limit: int = 3) -> list[str]:
    """The longest distinctive lines of a golden chunk."""
    lines = [line.strip() for line in content.splitlines()]
    lines = sorted((line for line in lines if len(line) >= 20), key=len, reverse=True)
    if lines:
        return lines[:limit]
    longest = max(content.splitlines(), key=len, default="").strip()
    return [longest] if longest else []


def anthropic_queries(root: Path, eval_path: Path) -> list[Query]:
    """The cookbook's 248 queries, one per golden chunk, mapped to sources."""
    entries = [json.loads(line) for line in eval_path.read_text().splitlines()]
    sources: dict[str, str] = {}
    for entry in entries:
        for golden in entry["golden_documents"]:
            meta = golden.get("meta") or {}
            if meta.get("relative_path"):
                repo = meta["repo_name"]
                sources[golden["uuid"]] = repo + "/" + meta["relative_path"].lstrip("/")
    queries: list[Query] = []
    for entry in entries:
        for golden in entry["golden_chunks"]:
            source = sources.get(golden["doc_uuid"])
            if source is not None:
                queries.append(
                    Query(entry["query"], source, key_lines(golden["content"]))
                )
    return queries


def text_chunks(docs: list[Document]) -> list[Chunk]:
    """The text baseline: TextChunker on every file."""
    chunks: list[Chunk] = []
    for doc in docs:
        text = doc.path.read_text(encoding="utf-8", errors="replace")
        chunks.extend(TextChunker().chunk(text, doc.source))
    return chunks


def ast_chunks(docs: list[Document]) -> tuple[list[Chunk], dict[str, list[Symbol]]]:
    """The AST chunks and symbols, falling back to text without a grammar."""
    chunks: list[Chunk] = []
    symbols: dict[str, list[Symbol]] = {}
    fallbacks = 0
    for doc in docs:
        text = doc.path.read_text(encoding="utf-8", errors="replace")
        pack = load_language(doc.language)
        if pack is None:
            fallbacks += 1
            chunks.extend(TextChunker().chunk(text, doc.source))
            continue
        builder = AstBuilder(doc.language, pack, text, doc.source)
        stats = builder.build()
        chunks.extend(stats.chunks)
        symbols[doc.source] = stats.symbols
    if fallbacks:
        print(f"  {fallbacks} files fell back to text (grammar not installed)")
    return chunks, symbols


def mined_queries(symbols: dict[str, list[Symbol]]) -> list[Query]:
    """A deterministic sample of symbol queries from the parsed tree."""
    pool: list[Query] = []
    for source in sorted(symbols):
        for node in symbols[source]:
            name = node.path[-1]
            first = next(
                (line.strip() for line in node.text.splitlines() if name in line), ""
            )
            if name and first:
                pool.append(Query(f"where is {name} defined?", source, [first]))
    step = max(1, len(pool) // MINED_QUERIES)
    return pool[::step][:MINED_QUERIES]


def fresh_db(path: Path) -> Path:
    """The path, with any previous database and its WAL removed."""
    for suffix in ("", ".wal"):
        candidate = Path(str(path) + suffix)
        if candidate.exists():
            candidate.unlink()
    return path


def evaluate(
    chunks: list[Chunk], queries: list[Query], db: Path, backend: str
) -> list[Score]:
    """Per-query pass@1, pass@3, pass@10 and reciprocal rank."""
    by_source: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_source.setdefault(chunk.locator, []).append(chunk)
    golden: list[set[str]] = []
    for query in queries:
        golden.append(
            {
                chunk.chunk_id
                for chunk in by_source.get(query.locator, [])
                if any(line in chunk.text for line in query.lines)
            }
        )
    store = build_index(chunks, fresh_db(db), backend, bm25=True)
    scores: list[Score] = []
    try:
        for query, ids in zip(queries, golden, strict=True):
            hits = store.query(query.question, top_k=TOP_K, hybrid=True)
            retrieved = [hit.chunk.chunk_id for hit in hits]
            found = [chunk_id in ids for chunk_id in retrieved]
            rank = next((1 / (i + 1) for i, ok in enumerate(found) if ok), 0.0)
            scores.append(
                Score(
                    float(any(found[:1])),
                    float(any(found[:3])),
                    float(any(found[:10])),
                    rank,
                )
            )
    finally:
        store.close()
    return scores


def whole_share(symbols: dict[str, list[Symbol]], chunks: list[Chunk]) -> float:
    """Share of symbols whose full text sits inside a single chunk."""
    texts = [node.text for nodes in symbols.values() for node in nodes]
    if not texts:
        return 0.0
    contents = [chunk.text for chunk in chunks]
    return sum(1 for text in texts if any(text in c for c in contents)) / len(texts)


def summarize(scores: list[Score]) -> str:
    """A one-line mean of the scores."""
    return (
        f"pass@1 {statistics.mean(s.pass1 for s in scores):.2f}, "
        f"pass@3 {statistics.mean(s.pass3 for s in scores):.2f}, "
        f"pass@10 {statistics.mean(s.pass10 for s in scores):.2f}, "
        f"MRR {statistics.mean(s.rank for s in scores):.2f}"
    )


def significance(text: list[Score], ast: list[Score]) -> list[str]:
    """The paired checks on pass@10 and on reciprocal rank."""
    base = [s.pass10 for s in text]
    other = [s.pass10 for s in ast]
    diff, low, high = paired_bootstrap(base, other)
    flip = sign_flip_p(base, other)
    gained, lost, mcnemar_p = mcnemar([bool(x) for x in base], [bool(x) for x in other])
    rank_diff, rank_low, rank_high = paired_bootstrap(
        [s.rank for s in text], [s.rank for s in ast]
    )
    return [
        f"- pass@10 difference: {diff:+.2f} (95% CI {low:+.2f} to {high:+.2f}), "
        f"sign-flip p={flip:.2f}, McNemar p={mcnemar_p:.2f} "
        f"(gained {gained}, lost {lost})",
        f"- MRR difference: {rank_diff:+.2f} "
        f"(95% CI {rank_low:+.2f} to {rank_high:+.2f})",
    ]


def sizes(chunks: list[Chunk]) -> str:
    """The chunk count and word sizes."""
    words = [len(chunk.text.split()) for chunk in chunks]
    if not words:
        return "0 chunks"
    return (
        f"{len(words)} chunks, median {statistics.median(words):.0f} words, "
        f"max {max(words)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", default="tmp/benchmark")
    parser.add_argument("--db", default="tmp/benchmark-db")
    parser.add_argument("--report", default="tmp/benchmark-report.md")
    parser.add_argument(
        "--embeddings",
        default="hashing",
        help="Embedding backend, such as local:minishlab/potion-multilingual-128M.",
    )
    args = parser.parse_args()

    root = Path(args.benchmark)
    db = Path(args.db)
    db.mkdir(parents=True, exist_ok=True)
    report: list[str] = []

    corpora = [
        ("anthropic", root / "anthropic"),
        ("chebfun", root / "chebfun"),
        ("tokio", root / "tokio"),
    ]
    for name, folder in corpora:
        docs = documents(folder)
        if not docs:
            report.append(f"## {name}\n\nNot found under {folder}; skipped.")
            continue
        ast, symbols = ast_chunks(docs)
        if name == "anthropic":
            queries = anthropic_queries(folder, root / "evaluation_set.jsonl")
        else:
            queries = mined_queries(symbols)
        text = text_chunks(docs)
        text_scores = evaluate(
            text, queries, db / f"{name}-text.duckdb", args.embeddings
        )
        ast_scores = evaluate(ast, queries, db / f"{name}-ast.duckdb", args.embeddings)
        report.append(f"## {name}\n")
        report.append(
            f"{len(docs)} files, {len(queries)} queries, "
            f"languages {sorted({doc.language for doc in docs})}"
        )
        report.append(f"- text: {sizes(text)}")
        report.append(f"- ast:  {sizes(ast)}")
        report.append(
            f"- whole symbols in one chunk: text {whole_share(symbols, text):.0%}, "
            f"ast {whole_share(symbols, ast):.0%}"
        )
        report.append(f"- text: {summarize(text_scores)}")
        report.append(f"- ast:  {summarize(ast_scores)}")
        report.extend(significance(text_scores, ast_scores))
        report.append("")

    output = "\n".join(report)
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
