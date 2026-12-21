"""format_context renders search hits as a numbered, citable context block."""

from duckdb_vectors.formatting import format_context
from duckdb_vectors.models import Chunk, SearchResult


def _result(chunk_id: str, text: str, source: str = "a.md", title: str = "A"):
    return SearchResult(
        chunk=Chunk(
            chunk_id=chunk_id, text=text, locator=f"file://{source}", title=title
        ),
        score=0.5,
    )


def test_empty_results_render_an_empty_block():
    assert format_context([]) == ""


def test_numbering_is_one_based_and_stable():
    block = format_context([_result("a:0", "alpha"), _result("b:1", "beta")])
    assert "1. id: a:0 | locator: file://a.md | title: A" in block
    assert "2. id: b:1 | locator: file://a.md | title: A" in block
    assert block.index("alpha") < block.index("beta")


def test_instruction_can_be_omitted():
    block = format_context([_result("a:0", "alpha")], instruction=False)
    assert "# Objective" not in block
    assert "citation#" not in block


def test_instruction_cites_the_sequence_number_and_chunk_id():
    block = format_context([_result("a:0", "alpha")])
    assert "# Objective" in block
    assert "[(1)](citation#a:0 'file://a.md')" in block


def test_quotes_backslashes_and_newlines_stay_parseable():
    block = format_context(
        [_result("a:0", "alpha", source="O'Brien\\notes\nsecond line")]
    )
    assert "locator: file://O'Brien\\notes second line" in block
    assert "citation#a:0 'file://O\\'Brien\\\\notes second line'" in block


def test_pipes_in_labels_are_escaped():
    block = format_context([_result("a:0", "alpha", source="a|b.md", title="T|U")])
    assert "locator: file://a\\|b.md | title: T\\|U" in block


def test_non_ascii_text_is_preserved():
    block = format_context([_result("a:0", "café — déjà vu")])
    assert "café — déjà vu" in block
