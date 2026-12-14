"""The code chunker cuts source files on AST symbols when a grammar is installed."""

from pathlib import Path

import pytest

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.indexing import WalkRules

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "code"


def code_chunker(**options):
    """A CodeChunker, skipped when the code extra is not installed."""
    pytest.importorskip("tree_sitter")
    pytest.importorskip("tree_sitter_python")
    from duckdb_vectors.chunkers.code import CodeChunker

    return CodeChunker(**options)


def test_the_code_chunker_is_registered():
    assert resolve_chunker("code").__class__.__name__ == "CodeChunker"


def test_the_composite_still_resolves():
    assert resolve_chunker("composite").__class__.__name__ == "CompositeChunker"


def test_a_python_file_is_claimed():
    assert code_chunker().handles(FIXTURES / "invoice.py")


def test_a_non_code_file_is_not_claimed():
    assert not code_chunker().handles(FIXTURES / "README.md")


def test_a_file_outside_the_walk_rules_is_not_claimed():
    chunker = code_chunker()
    chunker.configure(
        WalkRules(text_extensions=frozenset(), text_filenames=frozenset())
    )
    assert not chunker.handles(FIXTURES / "invoice.py")


def test_a_function_stays_in_one_chunk():
    chunks = list(code_chunker().chunk_file(FIXTURES / "invoice.py"))
    assert any(
        "def parse_line" in chunk.text and "return {" in chunk.text for chunk in chunks
    )


def test_a_long_function_is_windowed_within_the_limit():
    chunks = list(code_chunker(max_words=100).chunk_file(FIXTURES / "invoice.py"))
    assert all(len(chunk.text.split()) <= 100 for chunk in chunks)
    assert sum("mismatches.append" in chunk.text for chunk in chunks) > 1


def test_metadata_records_the_symbol_path():
    chunks = list(code_chunker().chunk_file(FIXTURES / "invoice.py"))
    symbols = {chunk.metadata.get("symbol", "") for chunk in chunks}
    assert any("parse_line" in symbol for symbol in symbols)


def test_the_folder_walk_assigns_sources_and_ids():
    chunker = code_chunker()
    try:
        chunks = list(chunker.chunk_folder(FIXTURES, recursive=True))
    finally:
        chunker.end_indexing()
    assert chunks
    assert all(chunk.source for chunk in chunks)
    assert all(chunk.chunk_id.startswith(chunk.source + ":") for chunk in chunks)


def test_from_variant_reads_its_options():
    parsed = code_chunker().__class__.from_variant("max_words=200,overlap_words=10")
    assert (parsed.max_words, parsed.overlap_words) == (200, 10)


def test_invalid_options_raise():
    with pytest.raises(ValueError):
        code_chunker(max_words=0)
    with pytest.raises(ValueError):
        code_chunker(max_words=10, overlap_words=10)
