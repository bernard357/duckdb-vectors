"""AST-aware chunking for source code, on tree-sitter.

The chunker is optional. ``tree-sitter`` and its language grammars live behind
the ``code`` extra, and a file is claimed only when its grammar is installed and
the walk rules call it text (:meth:`FilesystemChunker.configure`); otherwise the
composite falls back to the text chunker, so the default install is unchanged.

A parsed file is cut on its symbols (functions, methods, classes), one chunk per
symbol: the largest symbol that fits ``max_words`` is kept whole, a bigger one is
split into its own child symbols, and a symbol with no symbol children falls back
to overlapping word windows. The symbol path and node kind travel in the chunk
metadata, so a hit can say where in the file it comes from.

    $ pip install "duckdb-vectors[code]"
    >>> resolve_chunker("code:max_words=200")
"""

import importlib
from collections.abc import Iterator
from pathlib import Path

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.windowing import split_windows
from duckdb_vectors.models import Chunk

DEFAULT_MAX_WORDS = 300
DEFAULT_OVERLAP_WORDS = 0

LANGUAGES: dict[str, tuple[str, str]] = {
    "python": ("tree_sitter_python", "language"),
    "rust": ("tree_sitter_rust", "language"),
    "go": ("tree_sitter_go", "language"),
    "java": ("tree_sitter_java", "language"),
    "kotlin": ("tree_sitter_kotlin", "language"),
    "swift": ("tree_sitter_swift", "language"),
    "ruby": ("tree_sitter_ruby", "language"),
    "typescript": ("tree_sitter_typescript", "language_typescript"),
    "matlab": ("tree_sitter_matlab", "language"),
    "c": ("tree_sitter_c", "language"),
    "cpp": ("tree_sitter_cpp", "language"),
    "fortran": ("tree_sitter_fortran", "language"),
    "ada": ("tree_sitter_ada", "language"),
}
"""Language name to its grammar module and factory attribute."""

SUFFIXES: dict[str, str] = {
    ".py": "python",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".kt": "kotlin",
    ".swift": "swift",
    ".rb": "ruby",
    ".ts": "typescript",
    ".m": "matlab",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".ipp": "cpp",
    ".tpp": "cpp",
    ".inl": "cpp",
    ".f": "fortran",
    ".for": "fortran",
    ".f77": "fortran",
    ".f90": "fortran",
    ".f95": "fortran",
    ".f03": "fortran",
    ".f08": "fortran",
    ".ada": "ada",
    ".adb": "ada",
    ".ads": "ada",
}
"""File suffix to language name.

``.h`` is C: C++ headers usually use ``.hpp``, ``.hh`` or ``.hxx``.
"""

SYMBOLS: dict[str, frozenset[str]] = {
    "python": frozenset({"function_definition", "class_definition"}),
    "rust": frozenset(
        {"function_item", "impl_item", "struct_item", "closure_expression"}
    ),
    "go": frozenset(
        {
            "function_declaration",
            "method_declaration",
            "type_declaration",
            "func_literal",
        }
    ),
    "java": frozenset(
        {
            "class_declaration",
            "method_declaration",
            "constructor_declaration",
            "lambda_expression",
        }
    ),
    "kotlin": frozenset(
        {"function_declaration", "class_declaration", "lambda_literal"}
    ),
    "swift": frozenset({"function_declaration", "class_declaration"}),
    "ruby": frozenset({"method", "class", "module", "lambda"}),
    "typescript": frozenset(
        {
            "function_declaration",
            "class_declaration",
            "method_definition",
            "arrow_function",
        }
    ),
    "matlab": frozenset({"function_definition", "lambda"}),
    "c": frozenset(
        {
            "function_definition",
            "struct_specifier",
            "enum_specifier",
            "union_specifier",
            "type_definition",
        }
    ),
    "cpp": frozenset(
        {
            "function_definition",
            "class_specifier",
            "struct_specifier",
            "enum_specifier",
            "union_specifier",
            "namespace_definition",
            "template_declaration",
        }
    ),
    "fortran": frozenset(
        {
            "module",
            "submodule",
            "program",
            "subroutine",
            "function",
            "interface",
            "block_data",
        }
    ),
    "ada": frozenset(
        {
            "compilation_unit",
            "package_declaration",
            "package_body",
            "subprogram_declaration",
            "subprogram_body",
            "task_type_declaration",
            "task_body",
            "protected_type_declaration",
            "protected_body",
            "generic_package_declaration",
        }
    ),
}
"""Node types that count as a symbol, per language."""


def _is_trivia(node_type: str) -> bool:
    """Whether a node is leading trivia of the next symbol, not a chunk."""
    return (
        "comment" in node_type
        or "attribute" in node_type
        or "annotation" in node_type
        or node_type == "decorator"
    )


NAME_NODES = frozenset(
    {
        "name",
        "identifier",
        "field_identifier",
        "type_identifier",
        "operator_name",
        "destructor_name",
    }
)
"""Node types that carry a declared name."""


def _declared_name(node) -> str | None:
    """The name declared under ``node``, following fields and wrappers."""
    if node.type in NAME_NODES:
        return node.text.decode()
    for field in ("name", "declarator"):
        child = node.child_by_field_name(field)
        if child is not None:
            found = _declared_name(child)
            return found if found is not None else child.text.decode()
    for child in node.named_children:
        if child.type in NAME_NODES:
            return child.text.decode()
    return None


def _symbol_name(node) -> str:
    """The declared name of a symbol node, or its node type.

    The grammars disagree on where a name lives: C and C++ put it under the
    ``declarator`` field, Fortran in a ``*_statement`` child, Ada in a
    ``*_specification`` child, and some nodes (a C++ template) only wrap one
    that declares the name.
    """
    found = _declared_name(node)
    if found is not None:
        return found
    for child in node.named_children:
        if child.type.endswith(("_statement", "_specification")):
            found = _declared_name(child)
            if found is not None:
                return found
    for child in node.named_children:
        found = _declared_name(child)
        if found is not None:
            return found
    return node.type


def _picked(node, types: frozenset[str]) -> Iterator:
    """The nearest symbol descendants of a node, in document order."""
    for child in node.named_children:
        if child.type in types:
            yield child
        else:
            yield from _picked(child, types)


class CodeChunker(FilesystemChunker):
    """Chunk source files on their AST symbols.

    ``max_words`` is the soft upper bound per chunk; a symbol over it is split
    on its children, or windowed with ``overlap_words`` of overlap when it has
    none. ``from_variant`` reads both from a spec such as
    ``code:max_words=200,overlap_words=20``. A grammar is imported once per
    language and only when a file of that language is handled.
    """

    options = frozenset({"max_words", "overlap_words"})
    parallel_safe = True
    """One file is parsed with its own parser; only the grammar cache is shared,
    and a duplicate build under the GIL is harmless."""

    def __init__(
        self,
        max_words: int = DEFAULT_MAX_WORDS,
        overlap_words: int = DEFAULT_OVERLAP_WORDS,
    ) -> None:
        if max_words <= 0:
            raise ValueError("max_words must be positive")
        if not 0 <= overlap_words < max_words:
            raise ValueError("overlap_words must be between 0 and max_words")
        self.max_words = max_words
        self.overlap_words = overlap_words
        self._grammars: dict[str, object | None] = {}

    @classmethod
    def from_variant(cls, variant: str | None) -> "CodeChunker":
        """Build from ``max_words=N,overlap_words=M``; unknown keys are ignored."""
        values: dict[str, int] = {}
        for item in (variant or "").split(","):
            key, separator, value = item.partition("=")
            key = key.strip()
            if separator and key in cls.options:
                values[key] = int(value)
        return cls(**values)

    def _grammar(self, language: str):
        """The tree-sitter Language for ``language``, cached, or None."""
        if language in self._grammars:
            return self._grammars[language]
        grammar = None
        module_name, attribute = LANGUAGES[language]
        try:
            from tree_sitter import Language

            module = importlib.import_module(module_name)
            grammar = Language(getattr(module, attribute)())
        except ImportError:
            pass
        self._grammars[language] = grammar
        return grammar

    def handles(self, path: Path) -> bool:
        """Claim a text file whose language grammar is installed."""
        if not self.rules.text(path):
            return False
        language = SUFFIXES.get(path.suffix.lower())
        return language is not None and self._grammar(language) is not None

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Parse ``path`` and yield one chunk per symbol, windows as fallback."""
        text = path.read_text(encoding="utf-8", errors="replace")
        language = SUFFIXES.get(path.suffix.lower())
        pack = self._grammar(language) if language else None
        if pack is None or language not in SYMBOLS:
            yield from self._emit_windows(text, [])
            return
        yield from self._chunks(text, pack, language)

    def _chunks(self, text: str, pack, language: str) -> list[Chunk]:
        """The chunks of one parsed source text."""
        from tree_sitter import Parser

        source = text.encode()
        root = Parser(pack).parse(source).root_node
        types = SYMBOLS[language]
        chunks: list[Chunk] = []
        pending = ""
        for child in root.named_children:
            if child.type in types:
                path = [_symbol_name(child)]
                self._cut(child, path, child.type, pending, source, types, chunks)
                pending = ""
            elif _is_trivia(child.type):
                pending += (child.text or b"").decode() + "\n"
            else:
                body = (child.text or b"").decode()
                self._emit(body, ["module"], "remainder", chunks)
        if pending.strip():
            self._emit(pending, ["module"], "remainder", chunks)
        for position, chunk in enumerate(chunks):
            chunk.position = position
        return chunks

    def _cut(
        self,
        node,
        path: list[str],
        kind: str,
        prefix: str,
        source: bytes,
        types: frozenset[str],
        chunks: list[Chunk],
    ) -> None:
        """Keep a fitting symbol whole, or descend into its children."""
        text = prefix + node.text.decode()
        if len(text.split()) <= self.max_words:
            self._emit(text, path, kind, chunks)
            return
        if prefix.strip():
            self._emit(prefix, path, "gap", chunks)
        children = list(_picked(node, types))
        if not children:
            self._emit(node.text.decode(), path, f"{kind}:window", chunks)
            return
        start = node.start_byte
        for child in children:
            name = _symbol_name(child)
            self._cut(
                child,
                path if path[-1] == name else [*path, name],
                child.type,
                source[start : child.start_byte].decode(),
                source,
                types,
                chunks,
            )
            start = child.end_byte
        self._emit(source[start : node.end_byte].decode(), path, "gap", chunks)

    def _emit(self, text: str, path: list[str], kind: str, chunks: list[Chunk]) -> None:
        """Window ``text`` if needed and append it as chunk(s)."""
        text = text.strip("\n")
        if not text.strip():
            return
        for window in split_windows(text, self.max_words, self.overlap_words):
            window = window.strip()
            if not window:
                continue
            chunks.append(
                Chunk(
                    chunk_id="",
                    text=window,
                    position=len(chunks),
                    metadata={"symbol": "/".join(path), "kind": kind},
                )
            )

    def _emit_windows(self, text: str, path: list[str]) -> Iterator[Chunk]:
        """The plain window fallback, for an unparsed text."""
        chunks: list[Chunk] = []
        self._emit(text, path, "window", chunks)
        yield from chunks
