"""Structure-aware chunker for plain text and CSV files.

Blank-line-separated blocks are kept together, a fenced code block is never
split on its inner blank lines, and a heading is merged with the block that
follows it when the pair fits the target. A block longer than the target falls
back to the shared overlapping word window.
"""

import re
from collections.abc import Iterator
from pathlib import Path

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.sidematter import SIDEMATTER_SUFFIX
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.models import Chunk

DEFAULT_TARGET_WORDS = 300
DEFAULT_OVERLAP_WORDS = 0

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s")


class TextChunker(FilesystemChunker):
    """Split plain text into structural blocks, windowed when oversized."""

    parallel_safe = True
    """One file is read and split with no shared mutable state."""
    """Chunk text-family files on document structure.

    ``target_words`` is the soft upper bound per chunk; a longer block is
    windowed with ``overlap_words`` of overlap. ``from_variant`` reads both from
    a spec such as ``text:target_words=200,overlap_words=20``.
    """

    mimetypes = frozenset({"text/plain", "text/csv"})
    options = frozenset({"target_words", "overlap_words"})

    def __init__(
        self,
        target_words: int = DEFAULT_TARGET_WORDS,
        overlap_words: int = DEFAULT_OVERLAP_WORDS,
    ) -> None:
        if target_words <= 0:
            raise ValueError("target_words must be positive")
        if not 0 <= overlap_words < target_words:
            raise ValueError("overlap_words must be between 0 and target_words")
        self.target_words = target_words
        self.overlap_words = overlap_words

    @classmethod
    def from_variant(cls, variant: str | None) -> "TextChunker":
        """Build from ``target_words=N,overlap_words=M``; unknown keys are ignored."""
        values: dict[str, int] = {}
        for item in (variant or "").split(","):
            key, separator, value = item.partition("=")
            key = key.strip()
            if separator and key in cls.options:
                values[key] = int(value)
        return cls(**values)

    def handles(self, path: Path) -> bool:
        """Claim a configured text suffix or filename, else fall back to MIME."""
        if path.name.endswith(SIDEMATTER_SUFFIX):
            return False
        if self.rules.text(path):
            return True
        return super().handles(path)

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Read a text file, replacing undecodable bytes instead of failing."""
        text = path.read_text(encoding="utf-8", errors="replace")
        yield from self.chunk(text, path.name)

    def chunk(self, text: str, source: str) -> list[Chunk]:
        """Split ``text`` into structural blocks, windowing an oversized one."""
        chunks: list[Chunk] = []
        for block in self._blocks(text):
            for window in split_windows(block, self.target_words, self.overlap_words):
                window = window.strip()
                if not window:
                    continue
                position = len(chunks)
                chunks.append(
                    Chunk(
                        chunk_id=f"{source}:{position}",
                        text=window,
                        locator=source,
                        position=position,
                    )
                )
        return chunks

    def _blocks(self, text: str) -> list[str]:
        """Split on blank lines, keeping fences whole and merging headings."""
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        blocks: list[str] = []
        current: list[str] = []
        fence: str | None = None

        def flush() -> None:
            block = "\n".join(current).strip()
            if block:
                blocks.append(block)
            current.clear()

        for line in lines:
            stripped = line.strip()
            if fence is not None:
                current.append(line)
                if stripped.startswith(fence):
                    fence = None
                    flush()
                continue
            match = _FENCE.match(line)
            if match:
                flush()
                fence = match.group(1)[:3]
                current.append(line)
                continue
            if not stripped:
                flush()
                continue
            current.append(line)
        flush()

        merged: list[str] = []
        for block in blocks:
            if (
                merged
                and _HEADING.match(merged[-1])
                and len(merged[-1].splitlines()) == 1
                and not _FENCE.match(block)
                and len((merged[-1] + " " + block).split()) <= self.target_words
            ):
                merged[-1] = merged[-1] + "\n\n" + block
            else:
                merged.append(block)
        return merged
