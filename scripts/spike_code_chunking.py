"""Spike: does AST-aware chunking beat text windows on code? (#139)

Chunks the multi-language corpus in ``fixtures/code`` twice, once with the
default composite walk (code files now index as text, #141) and once with a
tree-sitter walk that emits one chunk per function, method or class, splits an
oversized symbol recursively and windows it as a last resort. Then indexes both
chunkings with the deterministic ``hashing`` embedder plus BM25, runs a small
hand-written query set and reports ``pass@1``, ``pass@3``, ``pass@10``, MRR, the
per-language deltas, a paired significance check, and the share of symbols that
stay whole in a single chunk.

Grammars are optional and loaded one by one; a missing grammar skips the AST
side of that language and is reported. Run it with the grammar packages on the
command line, without touching the project environment:

    $ UV_NO_SYNC=1 uv run \\
        --with tree-sitter --with tree-sitter-python --with tree-sitter-go \\
        --with tree-sitter-java --with tree-sitter-typescript \\
        --with tree-sitter-ruby --with tree-sitter-rust \\
        --with tree-sitter-kotlin --with tree-sitter-swift \\
        --with tree-sitter-matlab \\
        python -m scripts.spike_code_chunking

The numbers are indicative: the hashing embedder is a fixture, not a semantic
model, so the retrieval deltas show the effect of chunk boundaries, not of a
real embedding model.
"""

import argparse
import importlib
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.evaluation.metrics import (
    mcnemar,
    paired_bootstrap,
    reciprocal_rank,
    score_query,
    sign_flip_p,
)
from duckdb_vectors.evaluation.support import build_index, chunk_folder
from duckdb_vectors.locator import local_path
from duckdb_vectors.models import Chunk

MAX_WORDS = 300
OVERLAP_WORDS = 40
KS = (1, 3, 10)

MODULES = {
    "python": "tree_sitter_python",
    "go": "tree_sitter_go",
    "java": "tree_sitter_java",
    "typescript": "tree_sitter_typescript",
    "ruby": "tree_sitter_ruby",
    "rust": "tree_sitter_rust",
    "kotlin": "tree_sitter_kotlin",
    "swift": "tree_sitter_swift",
    "matlab": "tree_sitter_matlab",
    "cpp": "tree_sitter_cpp",
}

FILES = {
    "python": "invoice.py",
    "go": "invoice.go",
    "java": "Invoice.java",
    "typescript": "invoice.ts",
    "ruby": "invoice.rb",
    "rust": "invoice.rs",
    "kotlin": "Invoice.kt",
    "swift": "Invoice.swift",
    "matlab": "audit.m",
}

SYMBOLS = {
    "python": {"function_definition", "class_definition"},
    "go": {
        "function_declaration",
        "method_declaration",
        "type_declaration",
        "func_literal",
    },
    "java": {
        "class_declaration",
        "method_declaration",
        "constructor_declaration",
        "lambda_expression",
    },
    "typescript": {
        "function_declaration",
        "class_declaration",
        "method_definition",
        "arrow_function",
    },
    "ruby": {"method", "class", "module", "lambda"},
    "rust": {"function_item", "impl_item", "struct_item", "closure_expression"},
    "kotlin": {"function_declaration", "class_declaration", "lambda_literal"},
    "swift": {"function_declaration", "class_declaration"},
    "matlab": {"function_definition", "lambda"},
    "cpp": {
        "function_definition",
        "class_specifier",
        "struct_specifier",
        "namespace_definition",
        "lambda_expression",
    },
}

QUERIES = {
    "python": [
        ("where is parse_line defined?", "def parse_line"),
        ("which chunk holds the Invoice class?", "class Invoice"),
        ("where is audit defined?", "def audit"),
    ],
    "go": [
        ("where is ParseLine defined?", "func ParseLine"),
        ("which chunk holds the Invoice struct?", "type Invoice struct"),
        ("where is Audit defined?", "func Audit"),
    ],
    "java": [
        ("where is total defined?", "public int total"),
        ("which chunk holds the Invoice class?", "public class Invoice"),
        ("where is audit defined?", "static List<String> audit"),
    ],
    "typescript": [
        ("where is parseLine defined?", "export function parseLine"),
        ("which chunk holds the Invoice class?", "export class Invoice"),
        ("where is audit defined?", "export function audit"),
    ],
    "ruby": [
        ("where is parse_line defined?", "def parse_line"),
        ("which chunk holds the Invoice class?", "class Invoice"),
        ("where is audit defined?", "def audit"),
    ],
    "rust": [
        ("where is parse_line defined?", "pub fn parse_line"),
        ("which chunk holds the Invoice struct?", "pub struct Invoice"),
        ("where is audit defined?", "pub fn audit"),
    ],
    "kotlin": [
        ("where is parseLine defined?", "fun parseLine"),
        ("which chunk holds the Invoice class?", "class Invoice"),
        ("where is audit defined?", "fun audit"),
    ],
    "swift": [
        ("where is parseLine defined?", "func parseLine"),
        ("which chunk holds the Invoice class?", "class Invoice"),
        ("where is audit defined?", "func audit"),
    ],
    "matlab": [
        ("where is audit defined?", "function mismatches = audit"),
        ("where is invoice_total defined?", "function total = invoice_total"),
        ("where is the taxed lambda defined?", "taxed = @(amount)"),
    ],
}


@dataclass
class Symbol:
    """One symbol found by the tree walk."""

    text: str
    path: list[str]
    kind: str


@dataclass
class Stats:
    """Chunks and symbols for one chunking of one language."""

    chunks: list[Chunk] = field(default_factory=list)
    symbols: list[Symbol] = field(default_factory=list)
    parse_error: bool = False

    def sizes(self) -> str:
        words = [len(chunk.text.split()) for chunk in self.chunks]
        if not words:
            return "-"
        median = statistics.median(words)
        return f"{len(words)} chunks, median {median:.0f} words, max {max(words)}"

    def whole_share(self) -> float:
        """Share of symbols whose full text sits inside a single chunk."""
        if not self.symbols:
            return 0.0
        whole = sum(
            1
            for node in self.symbols
            if any(node.text in chunk.text for chunk in self.chunks)
        )
        return whole / len(self.symbols)


def load_language(language: str):
    """The tree-sitter Language for a corpus language, or None if not installed."""
    try:
        from tree_sitter import Language

        module = importlib.import_module(MODULES[language])
    except ImportError:
        return None
    if language == "typescript":
        return Language(module.language_typescript())
    return Language(module.language())


def symbol_name(node) -> str:
    name = node.child_by_field_name("name")
    if name is not None:
        return name.text.decode()
    return node.type


def _is_trivia(node_type: str) -> bool:
    """Whether a node is leading trivia of the next symbol, not a chunk."""
    return (
        "comment" in node_type
        or "attribute" in node_type
        or "annotation" in node_type
        or node_type == "decorator"
    )


def picked_children(node, types: set[str]):
    """The nearest picked descendants of a node, in document order."""
    for child in node.named_children:
        if child.type in types:
            yield child
        else:
            yield from picked_children(child, types)


def walk_symbols(node, types: set[str], path: list[str] | None = None):
    """Every picked node under ``node``, with its symbol path."""
    path = path or []
    for child in node.named_children:
        if child.type in types:
            here = [*path, symbol_name(child)]
            yield Symbol(child.text.decode(), here, child.type)
            yield from walk_symbols(child, types, here)
        else:
            yield from walk_symbols(child, types, path)


class AstBuilder:
    """Cut a source file into symbol chunks with tree-sitter."""

    def __init__(self, language: str, language_pack, source: str, name: str):
        self.language = language
        self.language_pack = language_pack
        self.source = source
        self.name = name
        self.types = SYMBOLS[language]

    def build(self) -> Stats:
        from tree_sitter import Parser

        tree = Parser(self.language_pack).parse(self.source.encode())
        root = tree.root_node
        symbols = list(walk_symbols(root, self.types))
        chunks: list[Chunk] = []
        pending = ""
        for child in root.named_children:
            if child.type in self.types:
                self._cut(child, [symbol_name(child)], child.type, chunks, pending)
                pending = ""
            elif _is_trivia(child.type):
                pending += child.text.decode() + "\n"
            else:
                self._emit(child.text.decode(), ["module"], "remainder", chunks)
        if pending.strip():
            self._emit(pending, ["module"], "remainder", chunks)
        return Stats(chunks=chunks, symbols=symbols, parse_error=root.has_error)

    def _emit(self, text: str, path: list[str], kind: str, chunks: list) -> None:
        text = text.strip("\n")
        if not text.strip():
            return
        for window in split_windows(text, MAX_WORDS, OVERLAP_WORDS):
            window = window.strip()
            if not window:
                continue
            position = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=f"{self.name}:{position}",
                    text=window,
                    source=self.name,
                    position=position,
                    metadata={"symbol": "/".join(path), "kind": kind},
                )
            )

    def _cut(self, node, path: list[str], kind: str, chunks: list, prefix="") -> None:
        text = prefix + node.text.decode()
        if len(text.split()) <= MAX_WORDS:
            self._emit(text, path, kind, chunks)
            return
        if prefix.strip():
            self._emit(prefix, path, "gap", chunks)
        children = list(picked_children(node, self.types))
        if not children:
            self._emit(node.text.decode(), path, f"{kind}:window", chunks)
            return
        start = node.start_byte
        for child in children:
            gap = self.source[start : child.start_byte]
            self._cut(
                child,
                [*path, symbol_name(child)],
                child.type,
                chunks,
                gap,
            )
            start = child.end_byte
        self._emit(self.source[start : node.end_byte], path, "gap", chunks)


@dataclass
class QueryScore:
    """One query's retrieval outcome under one chunking."""

    language: str
    question: str
    passes: dict[int, float]
    rank: float


def evaluate(
    chunks: list[Chunk], queries: list[tuple[str, str, str, str]], db: Path
) -> list[QueryScore]:
    """pass@k and reciprocal rank per query.

    Each query is ``(question, language, source, needle)``: its golden chunks
    are the chunks of that source file that contain the needle.
    """
    store = build_index(chunks, db, "hashing", bm25=True)
    scores: list[QueryScore] = []
    try:
        for question, language, source, needle in queries:
            golden = [
                c.chunk_id
                for c in chunks
                if local_path(c.locator) == source and needle in c.text
            ]
            hits = store.query(question, top_k=max(KS), hybrid=True)
            retrieved = [hit.chunk.chunk_id for hit in hits]
            passes = {
                k: score_query(retrieved[:k], golden) if golden else 0.0 for k in KS
            }
            rank = reciprocal_rank(retrieved, golden) if golden else 0.0
            scores.append(QueryScore(language, question, passes, rank))
    finally:
        store.close()
    return scores


def means(scores: list[QueryScore]) -> tuple[list[float], float]:
    """The pass@k means and the MRR of a list of query scores."""
    if not scores:
        return [0.0 for _ in KS], 0.0
    passes = [statistics.mean(s.passes[k] for s in scores) for k in KS]
    return passes, statistics.mean(s.rank for s in scores)


def per_language(text: list[QueryScore], ast: list[QueryScore]) -> list[str]:
    """One markdown row per language: pass@10 and MRR for both, with deltas."""
    rows: list[str] = []
    for language in sorted({score.language for score in text}):
        t = [score for score in text if score.language == language]
        a = [score for score in ast if score.language == language]
        t_pass, t_mrr = means(t)
        a_pass, a_mrr = means(a)
        rows.append(
            f"| {language} | {t_pass[-1]:.2f} | {a_pass[-1]:.2f} "
            f"| {a_pass[-1] - t_pass[-1]:+.2f} | {t_mrr:.2f} | {a_mrr:.2f} "
            f"| {a_mrr - t_mrr:+.2f} |"
        )
    return rows


def significance(text: list[QueryScore], ast: list[QueryScore]) -> list[str]:
    """The paired checks on pass@10 and on reciprocal rank."""
    k = max(KS)
    base = [score.passes[k] for score in text]
    other = [score.passes[k] for score in ast]
    diff, low, high = paired_bootstrap(base, other)
    flip = sign_flip_p(base, other)
    gained, lost, mcnemar_p = mcnemar([bool(x) for x in base], [bool(x) for x in other])
    rank_diff, rank_low, rank_high = paired_bootstrap(
        [score.rank for score in text], [score.rank for score in ast]
    )
    return [
        f"- pass@{k} difference: {diff:+.2f} (95% CI {low:+.2f} to {high:+.2f}), "
        f"sign-flip p={flip:.2f}, McNemar p={mcnemar_p:.2f} "
        f"(gained {gained}, lost {lost} queries)",
        f"- MRR difference: {rank_diff:+.2f} "
        f"(95% CI {rank_low:+.2f} to {rank_high:+.2f})",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", default="fixtures/code")
    parser.add_argument("--db", default="tmp/spike-db")
    parser.add_argument("--report", default="tmp/spike-report.md")
    args = parser.parse_args()

    folder = Path(args.folder)
    corpus = {language: folder / name for language, name in FILES.items()}
    corpus = {language: path for language, path in corpus.items() if path.exists()}
    db = Path(args.db)
    db.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    rows: list[tuple] = []
    text_all: list[Chunk] = []
    ast_all: list[Chunk] = []
    queries: list[tuple[str, str, str, str]] = []

    # The baseline is the product path: the default composite walk over the
    # folder, grouped by source, as `duckdb-vectors index` cuts it (#141).
    default_by_source: dict[str, list[Chunk]] = {}
    for chunk in chunk_folder(folder):
        default_by_source.setdefault(chunk.locator, []).append(chunk)

    for language in sorted(corpus):
        path = corpus[language]
        text = Stats(chunks=default_by_source.get(path.name, []))
        text_all.extend(text.chunks)
        queries.extend(
            (question, language, path.name, needle)
            for question, needle in QUERIES[language]
        )
        language_pack = load_language(language)
        if language_pack is None:
            lines.append(f"### {language}\n\nGrammar not installed; AST skipped.")
            continue
        source = path.read_text(encoding="utf-8")
        ast = AstBuilder(language, language_pack, source, path.name).build()
        text.symbols = ast.symbols
        ast_all.extend(ast.chunks)
        kinds: dict[str, int] = {}
        for node in ast.symbols:
            kinds[node.kind] = kinds.get(node.kind, 0) + 1
        nested = sum(1 for node in ast.symbols if len(node.path) > 1)
        lines.append(f"### {language}\n")
        lines.append(f"- parses: {'errors' if ast.parse_error else 'ok'}")
        lines.append(f"- symbols: {kinds}, nested: {nested}")
        lines.append(f"- text: {text.sizes()}")
        lines.append(f"- ast:  {ast.sizes()}")
        lines.append(
            f"- whole symbols in one chunk: text {text.whole_share():.0%}, "
            f"ast {ast.whole_share():.0%}"
        )
        rows.append((language, text.whole_share(), ast.whole_share()))

    if not queries:
        lines.append("No corpus file found: nothing to evaluate.")
    text_scores = evaluate(text_all, queries, db / "text.duckdb") if queries else []
    ast_scores = evaluate(ast_all, queries, db / "ast.duckdb") if ast_all else []
    text_pass, text_mrr = means(text_scores)
    ast_pass, ast_mrr = means(ast_scores)
    ks = " | ".join(f"pass@{k}" for k in KS)
    table = [f"| chunking | chunks | {ks} | MRR | whole symbols |"]
    table.append("| --- | --- |" + " --- |" * (len(KS) + 2))
    if text_scores:
        text_whole = f"{statistics.mean(r[1] for r in rows):.0%}" if rows else "-"
        table.append(
            f"| text | {len(text_all)} | "
            + " | ".join(f"{value:.2f}" for value in text_pass)
            + f" | {text_mrr:.2f} | {text_whole} |"
        )
    if ast_scores:
        ast_whole = f"{statistics.mean(r[2] for r in rows):.0%}" if rows else "-"
        table.append(
            f"| ast | {len(ast_all)} | "
            + " | ".join(f"{value:.2f}" for value in ast_pass)
            + f" | {ast_mrr:.2f} | {ast_whole} |"
        )
    whole = [
        "| language | text whole | ast whole |",
        "| --- | --- | --- |",
        *[f"| {name} | {t:.0%} | {a:.0%} |" for name, t, a in rows],
    ]
    extra: list[str] = []
    if text_scores and ast_scores:
        extra = [
            "",
            "| language | text pass@10 | ast pass@10 | delta | text MRR "
            "| ast MRR | delta |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            *per_language(text_scores, ast_scores),
            "",
            *significance(text_scores, ast_scores),
        ]
    report = "\n".join([*lines, "", *whole, "", *table, *extra, ""])
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
