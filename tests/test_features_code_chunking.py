"""Steps of the code chunking scenarios in ``features/`` (#139)."""

from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"

scenarios(str(FEATURES / "a-code-file-chunks-by-function.feature"))


@pytest.fixture
def world() -> dict:
    return {}


def _require_python_grammar() -> None:
    pytest.importorskip("tree_sitter")
    pytest.importorskip("tree_sitter_python")


@given(parsers.parse('the code file "{path}"'))
def the_code_file(world: dict, path: str) -> None:
    _require_python_grammar()
    world["path"] = ROOT / path


@given(parsers.parse('the code file "{path}" with max words {limit:d}'))
def the_code_file_with_limit(world: dict, path: str, limit: int) -> None:
    _require_python_grammar()
    world["path"] = ROOT / path
    world["max_words"] = limit


@when("the code file is chunked")
def the_code_file_is_chunked(world: dict) -> None:
    from duckdb_vectors.chunkers.code import CodeChunker

    chunker = CodeChunker(max_words=world.get("max_words", 300))
    world["chunks"] = list(chunker.chunk_file(world["path"]))


@then(parsers.parse('one chunk holds "{first}" and "{second}"'))
def one_chunk_holds(world: dict, first: str, second: str) -> None:
    assert any(first in c.text and second in c.text for c in world["chunks"])


@then(parsers.parse("no chunk is longer than {limit:d} words"))
def no_chunk_is_longer(world: dict, limit: int) -> None:
    assert all(len(c.text.split()) <= limit for c in world["chunks"])


@then("the long function spans several chunks")
def the_long_function_spans_several_chunks(world: dict) -> None:
    assert sum("mismatches.append" in c.text for c in world["chunks"]) > 1
