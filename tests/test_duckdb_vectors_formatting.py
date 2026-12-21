"""Snippets, result blocks and the search output selection."""

import json

import pytest
from typer.testing import CliRunner

from duckdb_vectors import formatting
from duckdb_vectors.cli import app, knowledge
from duckdb_vectors.models import Chunk, SearchResult

runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})
DOC = "# Title\n\nDuckDB is an in-process analytical database.\n"


def _result(
    text: str = "alpha beta gamma",
    *,
    fragment: str = "doc#1",
    title: str = "Doc",
    source: str = "doc.md",
    score: float = 0.5,
) -> SearchResult:
    return SearchResult(
        chunk=Chunk(
            chunk_id="doc:0", text=text, locator=f"file://{source}", title=title
        ),
        score=score,
        fragment=fragment,
    )


# -- snippet ----------------------------------------------------------------


def _words(count: int, needle_at: int | None = None) -> str:
    words = [f"w{index}" for index in range(count)]
    if needle_at is not None:
        words[needle_at] = "needle"
    return " ".join(words)


def test_snippet_windows_around_the_first_match():
    out = formatting.snippet(_words(40, needle_at=20), "needle", width=10)
    assert "needle" in out
    assert "w15" in out and "w24" in out
    assert "w14" not in out and "w25" not in out
    assert out.startswith("… ") and out.endswith(" …")


def test_snippet_match_at_the_start_has_no_leading_ellipsis():
    out = formatting.snippet(_words(40, needle_at=0), "needle", width=10)
    assert out.startswith("needle ")
    assert out.endswith(" …")


def test_snippet_match_at_the_end_keeps_a_full_window():
    out = formatting.snippet(_words(12, needle_at=11), "needle", width=10)
    assert out.endswith("needle")
    assert out.startswith("… w2")
    assert "w1 " not in out


def test_snippet_without_a_match_shows_the_first_words():
    out = formatting.snippet(_words(40), "absent", width=10)
    assert out.startswith("w0 w1")
    assert "w9" in out
    assert "w10" not in out
    assert out.endswith(" …")


def test_snippet_of_short_text_has_no_ellipsis():
    assert formatting.snippet("one two three", "two", width=10) == "one two three"


def test_snippet_matches_terms_case_insensitively():
    out = formatting.snippet("Alpha NEEDLE beta", "needle", width=10)
    assert out == "Alpha NEEDLE beta"


def test_snippet_never_splits_wide_characters():
    text = "alpha 日本語の文章 beta 🙂🙂 gamma"
    out = formatting.snippet(text, "日本語", width=2)
    assert "日本語の文章" in out
    assert "🙂" not in out


def test_snippet_with_an_empty_query_shows_the_first_words():
    out = formatting.snippet(_words(40), "", width=5)
    assert out == "w0 w1 w2 w3 w4 …"


# -- result block -----------------------------------------------------------


def test_block_shows_fragment_title_source_score_and_text():
    out = formatting.render_results([_result()], "beta")
    assert out.startswith("doc#1  Doc  file://doc.md  score 0.500")
    assert "alpha beta gamma" in out


def test_block_falls_back_to_the_chunk_id():
    out = formatting.render_results([_result(fragment="")], "beta")
    assert out.startswith("doc:0  ")


def test_full_block_prints_the_whole_text():
    text = " ".join(f"w{index}" for index in range(50))
    out = formatting.render_results([_result(text)], "w0", full=True)
    assert "w49" in out


def test_blocks_are_separated_by_a_blank_line():
    out = formatting.render_results([_result(), _result(fragment="doc#2")], "beta")
    assert "\n\ndoc#2" in out


def test_plain_block_has_no_escape_sequence():
    assert "\x1b[" not in formatting.render_results([_result()], "beta")


def test_colored_block_styles_the_header():
    out = formatting.render_results([_result()], "beta", color=True)
    assert "\x1b[" in out
    assert "alpha beta gamma" in out


# -- color policy -----------------------------------------------------------


def test_color_needs_a_terminal(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert formatting.color_enabled(True)
    assert not formatting.color_enabled(False)


def test_no_color_disables_color(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert not formatting.color_enabled(True)


# -- CLI selection ----------------------------------------------------------


@pytest.fixture()
def db(tmp_path) -> str:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    path = str(tmp_path / "cli.duckdb")
    indexed = runner.invoke(
        app, ["index", str(docs), "--db", path, "--backend", "hashing"]
    )
    assert indexed.exit_code == 0, indexed.output
    return path


def _search(db: str, *extra: str):
    return runner.invoke(
        app,
        ["search", "analytical database", "--db", db, "--backend", "hashing", *extra],
    )


def test_search_defaults_to_snippet_on_a_terminal(db, monkeypatch):
    monkeypatch.setattr(knowledge, "_is_tty", lambda: True)
    result = _search(db)
    assert result.exit_code == 0, result.output
    assert result.output.startswith("intro#1")
    with pytest.raises(json.JSONDecodeError):
        json.loads(result.output)


def test_search_defaults_to_json_without_a_terminal(db, monkeypatch):
    monkeypatch.setattr(knowledge, "_is_tty", lambda: False)
    result = _search(db)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["fragment"] == "intro#1"


def test_search_explicit_snippet_and_full(db, monkeypatch):
    monkeypatch.setattr(knowledge, "_is_tty", lambda: False)
    result = _search(db, "--output", "snippet", "--full")
    assert result.exit_code == 0, result.output
    assert "DuckDB is an in-process analytical database." in result.output


def test_search_keeps_explicit_json_on_a_terminal(db, monkeypatch):
    monkeypatch.setattr(knowledge, "_is_tty", lambda: True)
    result = _search(db, "--output", "json")
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["fragment"] == "intro#1"
