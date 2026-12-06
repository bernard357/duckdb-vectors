"""Prototype chunking strategies for Markdown books, and a runner for them (#104).

Each strategy is a :class:`StrategyChunker`, a subclass of the package's
``MarkdownChunker`` that changes how a page is cut into sections and how a
section is cut into chunks. The package itself is unchanged: the runner swaps
the ``markdown`` factory of the chunker registry for one command, so every
``duckdb-vectors`` command (``pool-passages``, ``judge-passages``,
``evaluate-retrieval``...) sees the prototype through the composite chunker.

A strategy spec is a name and options, such as
``adaptive:budget=400,min_words=80,headings=prefixed``:

- ``baseline``: today's chunker (options: ``max_depth``).
- ``depth``: the same chunker at another ``max_depth`` (strategy A).
- ``adaptive``: descend the heading tree until a section fits ``budget`` words,
  merge runs of sections under ``min_words`` (strategy B).
- ``paragraph``: sections up to ``max_depth``, packed paragraph by paragraph up
  to ``budget`` words (strategy C).
- ``breakpoint``: sections up to ``max_depth``, cut where the distance between
  neighbouring sentences is above the ``percentile`` of the section, then
  packed between ``min_words`` and ``budget`` with ``embedder`` (strategy D).
- ``parent``: children of ``child_words`` words, each carrying its parent
  section in metadata (strategy E).

Every strategy takes ``headings``: ``none`` (the body only, as today),
``as-is`` (the chunk starts with its own heading) or ``prefixed`` (the chunk
starts with the headings that contain it, from the top down).

    $ .venv/bin/python -m scripts.benchmark_chunking_strategies \\
        --strategy paragraph:budget=300,headings=prefixed --folder tmp/hortus/pages
    $ .venv/bin/python -m scripts.benchmark_chunking_strategies \\
        --strategy adaptive:budget=400,headings=as-is \\
        -- evaluate-retrieval --manifest adaptive.yaml --split dev
"""

import argparse
import math
import os
import re
import statistics
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel, Field

from duckdb_vectors.chunkers.markdown import (
    MarkdownChunker,
    _document_title,
    _fold_deep_sections,
    _split_frontmatter,
)
from duckdb_vectors.chunkers.registry import _REGISTRY, register_chunker
from duckdb_vectors.models import Chunk

STRATEGIES = ("baseline", "depth", "adaptive", "paragraph", "breakpoint", "parent")
HEADINGS = ("none", "as-is", "prefixed")
CHUNKING_KEY = "chunking"
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
_INT_OPTIONS = ("max_depth", "budget", "min_words", "child_words", "note_words")


class Node(BaseModel):
    """One heading of a page, with its own text cut into blocks."""

    path: str
    level: int
    title: str
    blocks: list[str] = Field(default_factory=list)
    children: list["Node"] = Field(default_factory=list)

    def words(self) -> int:
        return sum(len(block.split()) for block in self.blocks)

    def subtree_words(self) -> int:
        return self.words() + sum(child.subtree_words() for child in self.children)

    def subtree_paths(self) -> list[str]:
        return [self.path] + [p for c in self.children for p in c.subtree_paths()]

    def subtree_blocks(self) -> list[str]:
        """Own blocks, then each descendant's title and blocks, in page order."""
        blocks = list(self.blocks)
        for child in self.children:
            blocks.append(child.title)
            blocks.extend(child.subtree_blocks())
        return [block for block in blocks if block]


class Item(BaseModel):
    """A section as a strategy emits it: possibly several merged headings."""

    path: str
    title: str
    blocks: list[str]
    members: list[str]

    def words(self) -> int:
        return sum(len(block.split()) for block in self.blocks)


def raw_blocks(lines: list[str]) -> list[tuple[str, bool]]:
    """Cut raw Markdown lines into blocks: paragraphs, and whole fenced blocks.

    Returns ``(raw_text, is_code)`` pairs. A blank line outside a fence ends a
    paragraph; a fenced block, fences included, is always one block.
    """
    blocks: list[tuple[str, bool]] = []
    current: list[str] = []
    fence: str | None = None
    for line in lines:
        opening = _FENCE.match(line)
        if fence is not None:
            current.append(line)
            if opening and opening.group(1)[0] == fence[0]:
                if len(opening.group(1)) >= len(fence):
                    blocks.append(("\n".join(current), True))
                    current, fence = [], None
            continue
        if opening:
            if current:
                blocks.append(("\n".join(current), False))
            current, fence = [line], opening.group(1)
            continue
        if line.strip():
            current.append(line)
        elif current:
            blocks.append(("\n".join(current), False))
            current = []
    if current:
        blocks.append(("\n".join(current), fence is not None))
    return blocks


def sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE.split(text) if part.strip()]


def _percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * percent / 100
    low, high = math.floor(rank), math.ceil(rank)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def _cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return 1.0 - dot / norm if norm else 1.0


class StrategyChunker(MarkdownChunker):
    """A ``MarkdownChunker`` that cuts pages with one of the strategies of #104."""

    def __init__(
        self,
        strategy: str = "baseline",
        headings: str = "none",
        max_depth: int = 5,
        budget: int = 400,
        min_words: int = 80,
        percentile: float = 90.0,
        child_words: int = 120,
        embedder: str = "hashing",
        footnotes: str = "keep",
        note_words: int = 60,
    ) -> None:
        if strategy not in STRATEGIES:
            raise ValueError(f"strategy is one of {STRATEGIES}, not {strategy!r}")
        if headings not in HEADINGS:
            raise ValueError(f"headings is one of {HEADINGS}, not {headings!r}")
        if strategy not in ("baseline", "depth") and footnotes != "keep":
            raise ValueError(f"strategy {strategy} runs with footnotes=keep only")
        if min(budget, min_words, child_words) < 1:
            raise ValueError("budget, min_words and child_words must be positive")
        super().__init__(
            max_depth=max_depth, footnotes=footnotes, note_words=note_words
        )
        self.strategy = strategy
        self.headings = headings
        self._budget = budget
        self._min_words = min_words
        self._percentile = percentile
        self._child_words = child_words
        self._embedder_spec = embedder
        self._embedder = None
        self._titles: dict[str, tuple[int, str]] = {}
        self._atomic: set[str] = set()
        self._merged: dict[str, list[str]] = {}
        self._bodies: dict[str, str] = {}

    # Sections

    def _parse(
        self, text: str
    ) -> tuple[list[tuple[str, str, str]], dict[str, tuple[int, str]]]:
        self._merged, self._bodies = {}, {}
        if self.strategy in ("baseline", "depth"):
            sections, titles = super()._parse(text)
        else:
            nodes, titles = self._nodes(text)
            items = (
                self._adaptive(nodes)
                if self.strategy == "adaptive"
                else self._fold(nodes)
            )
            sections = []
            for item in items:
                body = "\n\n".join(item.blocks)
                if not body.strip():
                    continue
                sections.append((item.path, item.title, body))
                self._bodies[item.path] = body
                if len(item.members) > 1:
                    self._merged[item.path] = item.members
        self._titles = titles
        return sections, titles

    def _nodes(self, text: str) -> tuple[list[Node], dict[str, tuple[int, str]]]:
        """Every heading of the body as a node, with its own text in blocks.

        The extension gives the structure (paths, levels, titles, lines); the
        raw lines give the blocks, which ``md_to_text`` turns into plain text.
        """
        con = self._connect()
        directory = tempfile.mkdtemp(prefix="duckdb_vectors_")
        path = os.path.join(directory, "document.md")
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            rows = con.execute(
                """
                SELECT COALESCE(section_path, ''), level, COALESCE(title, ''),
                       start_line
                FROM read_markdown_sections(?)
                WHERE level >= 1
                ORDER BY start_line
                """,
                [path],
            ).fetchall()
        finally:
            try:
                os.remove(path)
                os.rmdir(directory)
            except OSError:
                pass
        lines = text.split("\n")
        raw: list[tuple[str, bool]] = []
        spans: list[tuple[int, int]] = []
        for index, (_, _, _, start) in enumerate(rows):
            end = rows[index + 1][3] - 1 if index + 1 < len(rows) else len(lines)
            blocks = raw_blocks(lines[start:end])
            spans.append((len(raw), len(raw) + len(blocks)))
            raw.extend(blocks)
        converted: list[str] = []
        if raw:
            converted = con.execute(
                "SELECT list_transform(?::VARCHAR[], "
                "lambda x: COALESCE(md_to_text(x), ''))",
                [[block for block, _ in raw]],
            ).fetchone()[0]
        texts = []
        for (_, is_code), plain in zip(raw, converted, strict=True):
            if is_code:
                block = _BLANK_LINES.sub("\n", plain).strip()
                if block:
                    self._atomic.add(block)
            else:
                block = " ".join(plain.split())
            texts.append(block)
        nodes, titles = [], {}
        for (section_path, level, title, _), (a, b) in zip(rows, spans, strict=True):
            titles.setdefault(section_path, (level, title))
            blocks = [block for block in texts[a:b] if block]
            nodes.append(
                Node(path=section_path, level=level, title=title, blocks=blocks)
            )
        return nodes, titles

    def _fold(self, nodes: list[Node]) -> list[Item]:
        """Sections up to ``max_depth``; deeper headings folded into their parent."""
        rows = [(n.path, n.level, n.title, "\x00".join(n.blocks)) for n in nodes]
        items = []
        for path, title, body in _fold_deep_sections(rows, self._max_depth):
            blocks = [b for part in body.split("\n\n") for b in part.split("\x00")]
            items.append(Item(path=path, title=title, blocks=blocks, members=[path]))
        return items

    def _adaptive(self, nodes: list[Node]) -> list[Item]:
        """Descend the heading tree to fit the budget, merging tiny siblings."""
        roots: list[Node] = []
        stack: list[Node] = []
        for node in nodes:
            while stack and not node.path.startswith(f"{stack[-1].path}/"):
                stack.pop()
            (stack[-1].children if stack else roots).append(node)
            stack.append(node)

        def emit(node: Node) -> list[Item]:
            if node.subtree_words() <= self._budget:
                return [
                    Item(
                        path=node.path,
                        title=node.title,
                        blocks=node.subtree_blocks(),
                        members=node.subtree_paths(),
                    )
                ]
            items = []
            if node.blocks:
                items.append(
                    Item(
                        path=node.path,
                        title=node.title,
                        blocks=node.blocks,
                        members=[node.path],
                    )
                )
            children = [item for child in node.children for item in emit(child)]
            return items + self._merge_tiny(children)

        return self._merge_tiny([item for root in roots for item in emit(root)])

    def _merge_tiny(self, items: list[Item]) -> list[Item]:
        """Merge runs of items under ``min_words`` while they fit the budget."""
        merged: list[Item] = []
        for item in items:
            last = merged[-1] if merged else None
            if (
                last is not None
                and last.words() < self._min_words
                and item.words() < self._min_words
                and last.words() + len(item.title.split()) + item.words()
                <= self._budget
            ):
                last.blocks.extend([item.title, *item.blocks])
                last.members.extend(item.members)
            else:
                merged.append(item.model_copy(deep=True))
        return merged

    # Chunks of a section

    def _windows(self, body: str) -> list[str]:
        if self.strategy in ("baseline", "depth"):
            return super()._windows(body)
        if self.strategy == "breakpoint":
            return self._breakpoints(body)
        limit = self._child_words if self.strategy == "parent" else self._budget
        return self._pack(self._units(body, split_all=False, limit=limit), limit)

    def _units(self, body: str, split_all: bool, limit: int) -> list[tuple[int, str]]:
        """``(block index, text)`` units: whole blocks, or sentences of long ones."""
        units = []
        for index, block in enumerate(body.split("\n\n")):
            if block in self._atomic or (not split_all and len(block.split()) <= limit):
                units.append((index, block))
            else:
                units.extend((index, sentence) for sentence in sentences(block))
        return units

    @staticmethod
    def _join(units: list[tuple[int, str]]) -> str:
        text, previous = "", None
        for index, unit in units:
            if previous is None:
                text = unit
            else:
                text += (" " if index == previous else "\n\n") + unit
            previous = index
        return text

    def _pack(self, units: list[tuple[int, str]], limit: int) -> list[str]:
        """Pack units greedily up to ``limit`` words; a unit is never cut."""
        pieces: list[list[tuple[int, str]]] = []
        words = 0
        for unit in units:
            size = len(unit[1].split())
            if pieces and words + size <= limit:
                pieces[-1].append(unit)
                words += size
            else:
                pieces.append([unit])
                words = size
        return [self._join(piece) for piece in pieces]

    def _breakpoints(self, body: str) -> list[str]:
        units = self._units(body, split_all=True, limit=self._budget)
        if len(units) < 3:
            return self._pack(units, self._budget)
        if self._embedder is None:
            from duckdb_vectors.embedders.registry import resolve_embedder

            self._embedder = resolve_embedder(self._embedder_spec)
        vectors = self._embedder.embed([text for _, text in units])
        distances = [
            _cosine_distance(vectors[i], vectors[i + 1]) for i in range(len(units) - 1)
        ]
        threshold = _percentile(distances, self._percentile)
        groups: list[list[tuple[int, str]]] = [[units[0]]]
        for unit, distance in zip(units[1:], distances, strict=True):
            if distance > threshold:
                groups.append([unit])
            else:
                groups[-1].append(unit)

        def size(group: list[tuple[int, str]]) -> int:
            return sum(len(text.split()) for _, text in group)

        sized: list[list[tuple[int, str]]] = []
        for group in groups:
            if sized and size(sized[-1]) < self._min_words:
                sized[-1].extend(group)
            else:
                sized.append(list(group))
        if len(sized) > 1 and size(sized[-1]) < self._min_words:
            sized[-2].extend(sized.pop())
        return [piece for group in sized for piece in self._pack(group, self._budget)]

    # Headings and metadata

    def _heading_lines(self, path: str, document_title: str) -> str:
        if self.headings == "none" or path not in self._titles:
            return ""
        if self.headings == "as-is":
            level, title = self._titles[path]
            return f"{'#' * level} {title}"
        parts = path.split("/")
        chain = []
        for end in range(1, len(parts) + 1):
            prefix = "/".join(parts[:end])
            if prefix in self._titles:
                chain.append(self._titles[prefix])
        lines = [f"{'#' * level} {title}" for level, title in chain]
        if not chain or chain[0][0] != 1:
            lines.insert(0, f"# {document_title}")
        return "\n".join(lines)

    def chunk(
        self, text: str, source: str, sidematter: dict | None = None
    ) -> list[Chunk]:
        self._atomic = set()
        chunks = super().chunk(text, source, sidematter)
        page, _ = _split_frontmatter(text)
        document_title = _document_title(page, self._titles, source)
        for chunk in chunks:
            path = chunk.metadata.get("section_path", "")
            info: dict = {"strategy": self.strategy, "headings": self.headings}
            if path in self._merged:
                info["merged_sections"] = list(self._merged[path])
            if self.strategy == "parent":
                info["parent_section"] = path
                info["parent_text"] = self._bodies.get(path, "")
            chunk.metadata[CHUNKING_KEY] = info
            lines = self._heading_lines(path, document_title)
            if lines:
                chunk.text = f"{lines}\n\n{chunk.text}"
        return chunks


def parse_options(text: str | None) -> dict:
    """Options from ``key=value,key=value``, with integers and floats typed."""
    options: dict = {}
    for item in filter(None, (text or "").split(",")):
        key, _, value = item.partition("=")
        key, value = key.strip(), value.strip()
        if key in _INT_OPTIONS:
            options[key] = int(value)
        elif key == "percentile":
            options[key] = float(value)
        else:
            options[key] = value
    return options


def chunker_from_spec(spec: str, variant: str | None = None) -> StrategyChunker:
    """A chunker from a strategy spec, over the options of the manifest.

    ``variant`` is what the manifest's ``chunking`` section passes to the
    markdown chunker (``max_depth=5,footnotes=keep``); the spec wins on a key
    that both set.
    """
    name, _, options = spec.partition(":")
    return StrategyChunker(
        strategy=name, **{**parse_options(variant), **parse_options(options)}
    )


@contextmanager
def use_strategy(spec: str) -> Iterator[None]:
    """Make the ``markdown`` chunker cut with ``spec`` until the block exits."""
    chunker_from_spec(spec)  # fail fast on a bad spec
    saved = _REGISTRY["markdown"]
    register_chunker("markdown", lambda variant: chunker_from_spec(spec, variant))
    try:
        yield
    finally:
        register_chunker("markdown", saved)


def run(spec: str, argv: list[str]) -> int:
    """Run one ``duckdb-vectors`` command with the strategy in place."""
    from duckdb_vectors.cli import app

    with use_strategy(spec):
        try:
            app(args=argv, prog_name="duckdb-vectors", standalone_mode=False)
        except SystemExit as exit_:
            return int(exit_.code or 0)
    return 0


def describe(spec: str, folder: Path) -> dict:
    """Chunk count and words per chunk of a folder under ``spec``."""
    from duckdb_vectors.evaluation.support import chunk_folder

    with use_strategy(spec):
        chunks = chunk_folder(folder)
    words = [len(chunk.text.split()) for chunk in chunks]
    return {
        "strategy": spec,
        "chunks": len(chunks),
        "words": sum(words),
        "median": statistics.median(words) if words else 0,
        "max": max(words, default=0),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--strategy", required=True, help="such as paragraph:budget=300"
    )
    parser.add_argument(
        "--folder", type=Path, help="print chunk statistics of a folder"
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if args.folder is not None:
        print(describe(args.strategy, args.folder))
    if command:
        return run(args.strategy, command)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
