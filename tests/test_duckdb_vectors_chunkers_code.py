"""The code chunker cuts source files on AST symbols when a grammar is installed."""

from pathlib import Path

import pytest

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.locator import local_path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "code"


def code_chunker(**options):
    """A CodeChunker, skipped when tree-sitter is not installed."""
    pytest.importorskip("tree_sitter")
    from duckdb_vectors.chunkers.code import CodeChunker

    return CodeChunker(**options)


def python_code_chunker(**options):
    """A CodeChunker on Python fixtures, skipped without the Python grammar."""
    pytest.importorskip("tree_sitter_python")
    return code_chunker(**options)


def test_the_code_chunker_is_registered():
    assert resolve_chunker("code").__class__.__name__ == "CodeChunker"


def test_the_composite_still_resolves():
    assert resolve_chunker("composite").__class__.__name__ == "CompositeChunker"


def test_a_python_file_is_claimed():
    assert python_code_chunker().handles(FIXTURES / "invoice.py")


def test_a_non_code_file_is_not_claimed():
    assert not code_chunker().handles(FIXTURES / "README.md")


def test_a_file_outside_the_walk_rules_is_not_claimed():
    chunker = code_chunker()
    chunker.configure(
        WalkRules(text_extensions=frozenset(), text_filenames=frozenset())
    )
    assert not chunker.handles(FIXTURES / "invoice.py")


def test_a_function_stays_in_one_chunk():
    chunks = list(python_code_chunker().chunk_file(FIXTURES / "invoice.py"))
    assert any(
        "def parse_line" in chunk.text and "return {" in chunk.text for chunk in chunks
    )


def test_a_long_function_is_windowed_within_the_limit():
    chunker = python_code_chunker(max_words=100)
    chunks = list(chunker.chunk_file(FIXTURES / "invoice.py"))
    assert all(len(chunk.text.split()) <= 100 for chunk in chunks)
    assert sum("mismatches.append" in chunk.text for chunk in chunks) > 1


def test_metadata_records_the_symbol_path():
    chunks = list(python_code_chunker().chunk_file(FIXTURES / "invoice.py"))
    symbols = {chunk.metadata.get("symbol", "") for chunk in chunks}
    assert any("parse_line" in symbol for symbol in symbols)


def test_the_folder_walk_assigns_sources_and_ids():
    chunker = python_code_chunker()
    try:
        chunks = list(chunker.chunk_folder(FIXTURES, recursive=True))
    finally:
        chunker.end_indexing()
    assert chunks
    assert all(local_path(chunk.locator) for chunk in chunks)
    assert all(
        chunk.chunk_id.startswith(local_path(chunk.locator) + ":") for chunk in chunks
    )


def test_from_variant_reads_its_options():
    parsed = code_chunker().__class__.from_variant("max_words=200,overlap_words=10")
    assert (parsed.max_words, parsed.overlap_words) == (200, 10)


def test_invalid_options_raise():
    with pytest.raises(ValueError):
        code_chunker(max_words=0)
    with pytest.raises(ValueError):
        code_chunker(max_words=10, overlap_words=10)


LEGACY = [
    ("tree_sitter_c", "invoice.c", "total"),
    ("tree_sitter_cpp", "invoice.cpp", "Invoice"),
    ("tree_sitter_fortran", "invoice.f90", "total"),
    ("tree_sitter_ada", "invoice.adb", "Total"),
]


@pytest.mark.parametrize(("grammar", "fixture", "symbol"), LEGACY)
def test_a_legacy_file_is_claimed(grammar, fixture, symbol):
    pytest.importorskip(grammar)
    assert code_chunker().handles(FIXTURES / fixture)


@pytest.mark.parametrize(("grammar", "fixture", "symbol"), LEGACY)
def test_a_legacy_symbol_is_a_chunk(grammar, fixture, symbol):
    pytest.importorskip(grammar)
    chunks = list(code_chunker(max_words=10).chunk_file(FIXTURES / fixture))
    symbols = [chunk.metadata.get("symbol", "") for chunk in chunks]
    assert any(symbol in path for path in symbols), symbols


def test_legacy_suffixes_share_a_language():
    from duckdb_vectors.chunkers.code import SUFFIXES

    assert SUFFIXES[".f"] == SUFFIXES[".f90"] == "fortran"
    assert SUFFIXES[".adb"] == SUFFIXES[".ads"] == "ada"


def test_legacy_suffixes_index_as_text_by_default():
    from duckdb_vectors.indexing import DEFAULT_TEXT_EXTENSIONS

    extensions = set(DEFAULT_TEXT_EXTENSIONS)
    assert {".hpp", ".f90", ".adb"} <= extensions


def test_a_legacy_file_falls_back_to_text_without_its_grammar(monkeypatch):
    chunker = code_chunker()
    monkeypatch.setattr(chunker, "_grammar", lambda language: None)
    chunks = list(chunker.chunk_file(FIXTURES / "invoice.c"))
    assert chunks
    assert all(chunk.metadata["kind"] == "window" for chunk in chunks)
