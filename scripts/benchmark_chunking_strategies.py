"""Prototype chunking strategies for Markdown books, and a runner for them (#104).

Each strategy is a :class:`StrategyChunker`, a subclass of the package's
``MarkdownChunker`` that changes how a page is cut into sections and how a
section is cut into chunks. The package itself is unchanged: the runner swaps
the ``markdown`` factory of the chunker registry for one command, so every
``duckdb-vectors`` command (``pool-passages``, ``judge-passages``,
``evaluate-retrieval``...) sees the prototype through the composite chunker.

A strategy is set with the keys of the manifest's ``chunking`` section, next
to ``max_depth``, which is 5 for a strategy when the manifest does not set it:
``strategy`` names it, and the other keys are its options. On the command line,
``--chunking`` takes the same keys, such as
``strategy=adaptive,budget=400,min_words=80,headings=prefixed``; inside, they
become a spec, ``adaptive:budget=400,min_words=80,headings=prefixed``.
The strategies:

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
  section in metadata (strategy E). The runner scores a child hit as its
  parent section: see :func:`parent_scoring`.
- ``llm``: sections up to ``max_depth``; a section over ``budget`` words is
  cut where a ``model`` says, then packed between ``min_words`` and
  ``budget``. Only the ``pages`` listed (``a.md|b.md``) are sent to the model,
  other pages are packed as ``paragraph`` does; in a manifest, ``pages`` is a
  list. Answers are kept in ``cache``,
  so a page is asked once whatever the number of commands run on it. The
  ``fake`` model, the default, cuts at paragraphs, offline.

The package rejects these keys in a manifest, so a benchmark manifest runs
through the runner only: it takes them out of ``chunking`` before the package
validates the manifest. ``--chunking`` wins over the manifest, for a sweep.

Two options of the runner save judge calls. ``--split dev`` makes
``pool-passages`` pool the questions of one split only, so the sweep is judged
on dev. ``--reuse-grades NONE.yaml PREFIXED.yaml`` copies the judged questions
of a ``headings=none`` manifest to its ``prefixed`` twin, after checking that
their chunks have the same ids and differ only by their heading lines.

``--word-budget`` reads the values of ``--top-k`` of ``evaluate-retrieval`` as
word budgets: each strategy is scored on the ranked passages that fit in that
many words, so strategies with passages of different sizes are compared at
the same cost to the agent.

Every strategy takes ``headings``: ``none`` (the body only, as today),
``as-is`` (the chunk starts with its own heading) or ``prefixed`` (the chunk
starts with the headings that contain it, from the top down).

    $ .venv/bin/python -m scripts.benchmark_chunking_strategies \\
        --chunking strategy=paragraph,budget=300,headings=prefixed \\
        --folder tmp/hortus/pages
    $ .venv/bin/python -m scripts.benchmark_chunking_strategies \\
        --chunking strategy=adaptive,budget=400,headings=as-is \\
        -- --manifest adaptive.yaml evaluate-retrieval --split dev
    $ .venv/bin/python -m scripts.benchmark_chunking_strategies \\
        -- --manifest tmp/footnotes/chunking/parent-none.yaml pool-passages
"""

import argparse
import json
import math
import os
import re
import statistics
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml
from pydantic import BaseModel, Field

from duckdb_vectors import manifest as _m
from duckdb_vectors.annotation.documents import split_front_matter
from duckdb_vectors.chunkers.footnotes import (
    Footnotes,
    extract_footnotes,
    notes_trailer,
)
from duckdb_vectors.chunkers.markdown import (
    MarkdownChunker,
    _document_title,
    _fold_deep_sections,
    _split_frontmatter,
)
from duckdb_vectors.chunkers.registry import _OPTIONS, _REGISTRY, register_chunker
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.evaluation import evaluate as _ev
from duckdb_vectors.evaluation import validation as _v
from duckdb_vectors.evaluation.validation import Item as QuestionItem
from duckdb_vectors.models import Chunk

STRATEGIES = (
    "baseline",
    "depth",
    "adaptive",
    "paragraph",
    "breakpoint",
    "parent",
    "llm",
)
HEADINGS = ("none", "as-is", "prefixed")
CHUNKING_KEY = "chunking"
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
_INT_OPTIONS = ("max_depth", "budget", "min_words", "child_words", "note_words")
# Keys of the manifest's ``chunking`` section that only the runner reads.
STRATEGY_KEYS = (
    "strategy",
    "headings",
    "budget",
    "min_words",
    "percentile",
    "child_words",
    "embedder",
    "model",
    "pages",
    "cache",
)
# What the composite hands to a strategy: undeclared, ``max_depth`` would go only
# to the other chunkers that declare it.
_STRATEGY_OPTIONS = frozenset({"max_depth", *STRATEGY_KEYS}) - {"strategy"}
_UNIT = re.compile(r"^\[(\d+)\] ", re.MULTILINE)
_EVALUATE = _ev.evaluate
_RUN_EVALUATION = _ev.run_evaluation
_POOL = _v.pool
PARENT_OVERFETCH = 5
BUDGET_DEPTH = 50
LLM_CACHE = "tmp/chunking/llm-cache"
LLM_SYSTEM = (
    "You cut a section of a book into passages for a search engine. "
    "Answer with JSON only."
)
LLM_PROMPT = """The section below is cut into numbered units: sentences, or \
whole code listings. A blank line separates paragraphs.

<units>
{units}
</units>

Choose where a new passage starts. Each passage holds one idea or one step \
of the text, so that it answers a question on its own, and holds between \
{min_words} and {budget} words. Unit 0 always starts a passage.

Answer with JSON: {{"starts": [0, ...]}}, the numbers of the units that start \
a passage, in increasing order."""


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
        model: str = "fake",
        pages: str = "",
        cache: str = LLM_CACHE,
    ) -> None:
        if strategy not in STRATEGIES:
            raise ValueError(f"strategy is one of {STRATEGIES}, not {strategy!r}")
        if headings not in HEADINGS:
            raise ValueError(f"headings is one of {HEADINGS}, not {headings!r}")
        if min(budget, min_words, child_words) < 1:
            raise ValueError("budget, min_words and child_words must be positive")
        if footnotes not in ("keep", "attach"):
            raise ValueError(f"footnotes is keep or attach, not {footnotes!r}")
        if note_words < 1:
            raise ValueError(f"note_words must be positive, not {note_words}")
        super().__init__(max_depth=max_depth)
        self._footnotes = footnotes
        self._note_words = note_words
        self.strategy = strategy
        self.headings = headings
        self._budget = budget
        self._min_words = min_words
        self._percentile = percentile
        self._child_words = child_words
        self._embedder_spec = embedder
        self._embedder = None
        self._model_spec = model
        self._model: Any = None
        self._pages = {page for page in pages.split("|") if page}
        self._cache_dir = Path(cache).expanduser()
        self._source = ""
        self._titles: dict[str, tuple[int, str]] = {}
        self._atomic: set[str] = set()
        self._merged: dict[str, list[str]] = {}
        self._bodies: dict[str, str] = {}
        self._notes = Footnotes()

    # Sections

    def _take_footnotes(self, text: str) -> str:
        """The page with called definitions taken out, with ``attach``.

        The package chunker keeps footnotes where they are written since #108;
        this prototype keeps the chunk-time trailer of #103 for the measures
        of #104.
        """
        self._notes = Footnotes()
        if self._footnotes != "attach":
            return text
        _, body = split_front_matter(text)
        kept, self._notes = extract_footnotes(body)
        return text[: len(text) - len(body)] + kept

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
        if self.strategy == "llm" and self._asks_model():
            return self._model_cuts(body)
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
        starts = {i + 1 for i, d in enumerate(distances) if d > threshold}
        return self._cut(units, starts)

    def _cut(self, units: list[tuple[int, str]], starts: set[int]) -> list[str]:
        """Cut units at ``starts``, merge pieces under ``min_words``, pack."""
        groups: list[list[tuple[int, str]]] = [[units[0]]]
        for index, unit in enumerate(units[1:], start=1):
            if index in starts:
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

    # Boundaries placed by a model

    def _asks_model(self) -> bool:
        if not self._pages:
            return True
        return self._source in self._pages or Path(self._source).name in self._pages

    def _ask(self, prompt: str) -> str:
        """The model's answer to ``prompt``, from the disk cache when known."""
        from duckdb_vectors.generation.model import AnswerCache, Model

        if self._model is None:
            engine = _StubEngine() if self._model_spec == "fake" else None
            self._model = Model(self._model_spec, engine=engine)
        cache = AnswerCache(self._cache_dir, self._model.usage)
        key = cache.key(self._model_spec, LLM_SYSTEM, prompt)
        answer = cache.get(key)
        if answer is None:
            answer = cache.put(key, self._model.text(LLM_SYSTEM, prompt, 1000))
        return str(answer)

    def _model_cuts(self, body: str) -> list[str]:
        """Cut a section where the model says; pack it when the answer is unusable."""
        if len(body.split()) <= self._budget:
            return self._pack(self._units(body, False, self._budget), self._budget)
        units = self._units(body, split_all=True, limit=self._budget)
        lines, previous = [], None
        for number, (block, text) in enumerate(units):
            if previous is not None and block != previous:
                lines.append("")
            lines.append(f"[{number}] {text}")
            previous = block
        prompt = LLM_PROMPT.format(
            units="\n".join(lines), min_words=self._min_words, budget=self._budget
        )
        starts = parse_starts(self._ask(prompt), len(units))
        if not starts:
            return self._pack(self._units(body, False, self._budget), self._budget)
        return self._cut(units, starts)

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
        self._source = source
        text = self._take_footnotes(text)
        chunks = super().chunk(text, source, sidematter)
        page, _ = _split_frontmatter(text)
        document_title = _document_title(page, self._titles, source)
        for chunk in chunks:
            path = chunk.metadata.get("section_path", "")
            if self._notes:
                title = self._titles.get(path, (0, ""))[1]
                chunk.text += notes_trailer(
                    chunk.text, title, self._notes, self._note_words
                )
            info: dict = {"strategy": self.strategy, "headings": self.headings}
            if path in self._merged:
                info["merged_sections"] = list(self._merged[path])
            if self.strategy == "parent":
                info["parent_section"] = path
                body = self._bodies.get(path, "")
                title = self._titles.get(path, (0, ""))[1]
                info["parent_text"] = body + notes_trailer(
                    body, title, self._notes, self._note_words
                )
            chunk.metadata[CHUNKING_KEY] = info
            lines = self._heading_lines(path, document_title)
            if lines:
                chunk.text = f"{lines}\n\n{chunk.text}"
        return chunks

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read a page whole: a strategy parses its text, not its path."""
        text = path.read_text(encoding="utf-8", errors="replace")
        yield from self.chunk(text, source=str(path), sidematter=read_sidematter(path))


class _StubEngine:
    """The ``fake`` model of the ``llm`` strategy: a passage per paragraph."""

    usage = None

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        text = blocks[0]["text"].split("<units>", 1)[1].split("</units>", 1)[0]
        starts = [0]
        for paragraph in text.strip().split("\n\n")[1:]:
            found = _UNIT.search(paragraph)
            if found:
                starts.append(int(found.group(1)))
        return json.dumps({"starts": starts})


def parse_starts(answer: str, count: int) -> set[int]:
    """Unit numbers from ``{"starts": [...]}``, or an empty set if unusable."""
    found = re.search(r"\{.*\}", answer, re.DOTALL)
    try:
        values = json.loads(found.group(0))["starts"] if found else []
        starts = {int(value) for value in values}
    except (ValueError, KeyError, TypeError):
        return set()
    return {start for start in starts if 0 < start < count}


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
    markdown chunker (``max_depth=5``); the spec wins on a key
    that both set.
    """
    name, _, options = spec.partition(":")
    return StrategyChunker(
        strategy=name, **{**parse_options(variant), **parse_options(options)}
    )


def parent_keys(chunks: list[Chunk]) -> dict[str, str]:
    """Chunk id to ``source#parent_section``, for the children of strategy E."""
    keys = {}
    for chunk in chunks:
        info = chunk.metadata.get(CHUNKING_KEY, {})
        section = info.get("parent_section", chunk.metadata.get("section_path", ""))
        keys[chunk.chunk_id] = f"{chunk.locator}#{section}"
    return keys


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def parent_item(item: QuestionItem, keys: dict[str, str]) -> QuestionItem:
    """A question whose golden chunks are the parents of its golden children.

    A parent is relevant when one of its children is; its grade is the best
    grade of its children.
    """
    grades: dict[str, int] = {}
    for chunk_id, grade in item.grades.items():
        key = keys.get(chunk_id, chunk_id)
        grades[key] = max(grade, grades.get(key, grade))
    return item.model_copy(
        update={
            "golden": _unique([keys.get(c, c) for c in item.golden]),
            "alternatives": [
                _unique([keys.get(c, c) for c in group]) for group in item.alternatives
            ],
            "grades": grades,
        }
    )


class ParentStore:
    """A store whose hits are parent sections, each ranked once.

    It searches ``PARENT_OVERFETCH`` times deeper than asked, so that ``top_k``
    distinct parents are usually found.
    """

    def __init__(
        self, store: Any, keys: dict[str, str], texts: dict[str, str] | None = None
    ) -> None:
        self._store = store
        self._keys = keys
        self._texts = texts or {}

    def query(self, text: str, top_k: int | None = None, hybrid: bool = True):
        deep = (top_k or 10) * PARENT_OVERFETCH
        hits = self._store.query(text, top_k=deep, hybrid=hybrid)
        ranked = _unique(
            [self._keys.get(h.chunk.chunk_id, h.chunk.chunk_id) for h in hits]
        )
        return [
            SimpleNamespace(
                chunk=SimpleNamespace(chunk_id=key, text=self._texts.get(key, ""))
            )
            for key in ranked[:top_k]
        ]


class BudgetStore:
    """A store that returns its ranked passages, whole, while they fit a budget.

    It searches ``BUDGET_DEPTH`` passages deep whatever ``top_k``, and stops at
    the first passage that would take the words returned over ``budget``.
    """

    def __init__(self, store: Any, budget: int) -> None:
        self._store = store
        self._budget = budget

    def query(self, text: str, top_k: int | None = None, hybrid: bool = True):
        kept, words = [], 0
        for hit in self._store.query(text, top_k=BUDGET_DEPTH, hybrid=hybrid):
            words += len(hit.chunk.text.split())
            if words > self._budget:
                break
            kept.append(hit)
        return kept


@contextmanager
def word_budget_scoring() -> Iterator[None]:
    """Read the values of k of ``evaluate-retrieval`` as word budgets.

    Each budget is searched through :class:`BudgetStore`, and the result file
    says ``"k_unit": "words"``. Enter it before :func:`use_strategy`, so that
    strategy E is charged the words of its parent sections.
    """
    evaluate, run_evaluation = _ev.evaluate, _ev.run_evaluation
    unbounded = 10**9

    def by_budget(store, items, ks, hybrid):
        report: dict = {"k": {}}
        for budget in ks:
            scored = evaluate(BudgetStore(store, budget), items, (unbounded,), hybrid)
            report["p50_ms"] = scored["p50_ms"]
            report["k"][str(budget)] = scored["k"][str(unbounded)]
        return report

    def with_unit(*args, **kwargs):
        report = run_evaluation(*args, **kwargs)
        report["k_unit"] = "words"
        return report

    _ev.evaluate, _ev.run_evaluation = by_budget, with_unit
    try:
        yield
    finally:
        _ev.evaluate, _ev.run_evaluation = evaluate, run_evaluation


@contextmanager
def parent_scoring() -> Iterator[None]:
    """Score parents, not children, in ``evaluate-retrieval`` until the exit.

    The evaluation module searches children and compares their ids with the
    golden ids of each question. Here both sides are mapped to the parent
    section, so a hit counts once per parent, and a parent is relevant when a
    judged child of it is. The words per returned passage are the parent's.
    """
    previous_run = _ev.run_evaluation

    def run_evaluation(folder, items, *args, **kwargs):
        from duckdb_vectors.evaluation.support import chunk_folder

        chunks = chunk_folder(
            folder,
            kwargs.get("chunker_spec", "composite"),
            kwargs.get("rules"),
            kwargs.get("recursive", True),
            kwargs.get("exclude", ()),
        )
        keys = parent_keys(chunks)
        texts = {
            keys[c.chunk_id]: c.metadata.get(CHUNKING_KEY, {}).get("parent_text", "")
            for c in chunks
        }
        mapped = [parent_item(item, keys) for item in items]
        evaluate = _ev.evaluate
        _ev.evaluate = lambda store, items, ks, hybrid: evaluate(
            ParentStore(store, keys, texts), items, ks, hybrid
        )
        try:
            report = previous_run(folder, mapped, *args, **kwargs)
        finally:
            _ev.evaluate = evaluate
        report["parents"] = len(set(keys.values()))
        return report

    _ev.run_evaluation = run_evaluation
    try:
        yield
    finally:
        _ev.run_evaluation = previous_run


@contextmanager
def use_strategy(spec: str) -> Iterator[None]:
    """Make the ``markdown`` chunker cut with ``spec`` until the block exits.

    Strategy E is also scored on its parents: see :func:`parent_scoring`.
    """
    chunker = chunker_from_spec(spec)  # fail fast on a bad spec
    saved, options = _REGISTRY["markdown"], _OPTIONS.get("markdown")
    register_chunker(
        "markdown",
        lambda variant: chunker_from_spec(spec, variant),
        _STRATEGY_OPTIONS,
    )
    try:
        if chunker.strategy == "parent":
            with parent_scoring():
                yield
        else:
            yield
    finally:
        register_chunker("markdown", saved, options)


@contextmanager
def pool_split(split: str) -> Iterator[None]:
    """Make ``pool-passages`` pool the questions of ``split`` only.

    The other questions keep their pool. ``judge-passages`` grades what is
    pooled, so the sweep pays for the dev questions only; a question with no
    pool has no golden chunk and is left out of ``evaluate-retrieval``.
    """

    def pool(validation, chunks, *args, **kwargs):
        every = list(validation.items)
        validation.items = [item for item in every if item.split == split]
        try:
            report = _POOL(validation, chunks, *args, **kwargs)
        finally:
            validation.items = every
        report["split"] = split
        report["questions"] = sum(item.split == split for item in every)
        return report

    _v.pool = pool
    try:
        yield
    finally:
        _v.pool = _POOL


def same_body(plain: str | None, prefixed: str | None) -> bool:
    """Whether ``prefixed`` is ``plain`` with heading lines put in front."""
    if plain is None or prefixed is None:
        return False
    if plain == prefixed:
        return True
    head = prefixed[: -len(plain) - 2]
    return prefixed.endswith(f"\n\n{plain}") and all(
        line.startswith("#") for line in head.split("\n")
    )


def reuse_grades(source: Path, target: Path) -> dict:
    """Copy the judged questions of manifest ``source`` to its twin ``target``.

    Both manifests cut the same pages; their chunks must have the same ids and
    the same text once the heading lines are set aside, so that every grade of
    ``source`` names the same passage in ``target``. Raises ``ValueError`` when
    a chunk differs, or when the work folder of ``target`` has questions that
    are not an earlier copy from ``source``: a copy is refreshed, so that the
    grades of a new split reach the twin.
    """
    from duckdb_vectors.evaluation.support import chunk_folder
    from duckdb_vectors.manifest import load_manifest

    texts, works = [], []
    for path in (source, target):
        with benchmark_manifests():
            manifest = load_manifest(path)
        spec = manifest_strategy(["--manifest", str(path)])
        if spec is None:
            raise ValueError(f"{path}: no 'strategy' key in its chunking section")
        with use_strategy(spec):
            chunks = chunk_folder(
                Path(manifest.pages),
                manifest.chunking.spec(),
                manifest.walk_rules(),
                manifest.recursive,
            )
        texts.append({chunk.chunk_id: chunk.text for chunk in chunks})
        works.append(Path(manifest.work))
    differ = sorted(
        chunk_id
        for chunk_id in texts[0].keys() | texts[1].keys()
        if not same_body(texts[0].get(chunk_id), texts[1].get(chunk_id))
    )
    if differ:
        raise ValueError(
            f"{len(differ)} chunks differ beyond their headings, such as {differ[0]}"
        )
    origin, work = works
    if (work / "validation.json").exists():
        current = _v.load_set(work)
        copies = [s for s in current.steps if s.get("step") == "reuse-grades"]
        if current.items and not (copies and copies[-1]["source"] == str(origin)):
            raise ValueError(f"{work} already has questions")
    validation = _v.load_set(origin)
    report = {"source": str(origin), "chunks": len(texts[0])}
    validation.log("reuse-grades", **report)
    _v.save_set(work, validation)
    return report


def _spec(keys: dict) -> str | None:
    """The spec of strategy keys, or ``None`` without a ``strategy`` key."""
    if "strategy" not in keys:
        return None
    options = [
        f"{key}={'|'.join(map(str, value)) if isinstance(value, list) else value}"
        for key, value in keys.items()
        if key != "strategy"
    ]
    return f"{keys['strategy']}:{','.join(options)}" if options else keys["strategy"]


def spec_from_keys(text: str) -> str:
    """The spec of ``--chunking``: manifest keys as ``key=value,key=value``.

    Without a ``strategy`` key, the strategy is the baseline.
    """
    keys: dict = {"strategy": "baseline"}
    for item in filter(None, text.split(",")):
        key, _, value = item.partition("=")
        keys[key.strip()] = value.strip()
    return _spec(keys) or "baseline"


def manifest_strategy(argv: list[str]) -> str | None:
    """The strategy spec of the ``chunking`` section of the manifest in ``argv``.

    ``None`` when no manifest is named, or when its section has no ``strategy``.
    """
    path = None
    for index, arg in enumerate(argv):
        if arg == "--manifest" and index + 1 < len(argv):
            path = argv[index + 1]
        elif arg.startswith("--manifest="):
            path = arg.partition("=")[2]
    if path is None:
        return None
    raw = yaml.safe_load(Path(path).expanduser().read_text(encoding="utf-8")) or {}
    chunking = raw.get("chunking") or {}
    return _spec({key: chunking[key] for key in chunking if key in STRATEGY_KEYS})


_MANIFEST = _m.Manifest


class _BenchmarkChunking(_m.ChunkingConfig):
    """A ``chunking`` section whose spec names every ``max_depth`` that is set.

    The package leaves its default of 3 out of the spec, but a strategy cuts at
    5 when it is given no depth.
    """

    def spec(self) -> str:
        spec = super().spec()
        if "max_depth" not in self.model_fields_set or "max_depth=" in spec:
            return spec
        name, _, options = spec.partition(":")
        depth = f"max_depth={self.max_depth}"
        return f"{name}:{depth},{options}" if options else f"{name}:{depth}"


class _BenchmarkManifest(_MANIFEST):
    """A manifest whose ``chunking`` section may hold the keys of the runner."""

    @classmethod
    def model_validate(cls, obj: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(obj, dict) and isinstance(obj.get("chunking"), dict):
            chunking = {
                key: value
                for key, value in obj["chunking"].items()
                if key not in STRATEGY_KEYS
            }
            obj = {**obj, "chunking": chunking}
        manifest = _MANIFEST.model_validate(obj, *args, **kwargs)
        manifest.chunking = _BenchmarkChunking(
            **manifest.chunking.model_dump(exclude_unset=True)
        )
        return manifest


@contextmanager
def benchmark_manifests() -> Iterator[None]:
    """Let ``load_manifest`` accept the strategy keys until the block exits."""
    _m.Manifest = _BenchmarkManifest  # type: ignore[misc]
    try:
        yield
    finally:
        _m.Manifest = _MANIFEST  # type: ignore[misc]


def run(
    spec: str, argv: list[str], split: str | None = None, words: bool = False
) -> int:
    """Run one ``duckdb-vectors`` command with the strategy in place."""
    from duckdb_vectors.cli import app

    with (
        benchmark_manifests(),
        word_budget_scoring() if words else _nothing(),
        use_strategy(spec),
        pool_split(split) if split else _nothing(),
    ):
        try:
            app(args=argv, prog_name="duckdb-vectors", standalone_mode=False)
        except SystemExit as exit_:
            return int(exit_.code or 0)
    return 0


@contextmanager
def _nothing() -> Iterator[None]:
    yield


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
        "--chunking",
        help="chunking keys, such as strategy=paragraph,budget=300; "
        "default: the chunking section of the manifest",
    )
    parser.add_argument(
        "--folder", type=Path, help="print chunk statistics of a folder"
    )
    parser.add_argument(
        "--split", choices=("dev", "test"), help="pool the questions of one split"
    )
    parser.add_argument(
        "--word-budget",
        action="store_true",
        help="read the --top-k values of evaluate-retrieval as word budgets",
    )
    parser.add_argument(
        "--reuse-grades",
        nargs=2,
        type=Path,
        metavar=("NONE", "PREFIXED"),
        help="copy the judged questions of a manifest to its heading twin",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if args.reuse_grades:
        report = reuse_grades(*args.reuse_grades)
        print(json.dumps({"step": "reuse-grades", **report}))
        if not command and args.folder is None:
            return 0
    spec = spec_from_keys(args.chunking) if args.chunking else None
    spec = spec or manifest_strategy(command)
    if spec is None:
        parser.error("give --chunking, or a manifest whose chunking has a strategy")
    if args.folder is not None:
        print(describe(spec, args.folder))
    if command:
        return run(spec, command, args.split, args.word_budget)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
