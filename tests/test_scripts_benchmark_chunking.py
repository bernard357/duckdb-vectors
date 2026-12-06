"""Chunking profile and strategy prototypes of #104 (scripts/benchmark_chunking_*)."""

import shutil
from collections import Counter
from pathlib import Path

import pytest

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.evaluation.support import chunk_folder
from scripts import benchmark_chunking_profile as profile
from scripts import benchmark_chunking_strategies as strategies

DEEP = Path(__file__).parent.parent / "fixtures" / "markdown" / "deep-headings.md"
PROTOTYPES = [
    "adaptive:budget=200,min_words=40",
    "paragraph:budget=150",
    "breakpoint:budget=200,min_words=30",
    "parent:child_words=80",
]


@pytest.fixture(scope="module")
def page() -> str:
    return DEEP.read_text(encoding="utf-8")


def _chunks(spec: str, text: str) -> list:
    return strategies.chunker_from_spec(spec).chunk(text, "deep-headings.md")


def _words(texts) -> Counter:
    return Counter(word for text in texts for word in text.split())


# Profile


def test_profile_skips_headings_inside_fences(page):
    result = profile.profile_text(page, "deep-headings.md")

    assert [item.line for item in result.fenced_headings] == [16, 17]
    assert all(item.text.startswith("# ") for item in result.fenced_headings)
    assert 1 not in profile.summarize(result)


def test_profile_counts_each_level_and_its_sub_sections(page):
    result = profile.profile_text(page)
    summary = profile.summarize(result)

    assert {level: row["count"] for level, row in summary.items()} == {
        2: 3,
        3: 2,
        4: 1,
        5: 5,
    }
    by_title = {section.title: section for section in result.sections}
    introduction = by_title["Introduction"]
    skipped = by_title["Skipped level"]
    assert introduction.total_words == introduction.own_words + skipped.own_words
    assert skipped.fenced_words > 0
    assert by_title["Long section"].own_words > profile.LARGE_WORDS
    assert summary[5]["under_50"] == 1.0


def test_profile_walks_folders(tmp_path, page):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "page.md").write_text(page, encoding="utf-8")

    result = profile.profile_paths([tmp_path])

    assert {section.source for section in result.sections} == {"a/page.md"}
    assert "| H5 | 5 |" in profile.render(result)


# Prototypes


@pytest.mark.parametrize("spec", PROTOTYPES)
def test_prototype_keeps_every_word_once(spec, page):
    chunker = strategies.chunker_from_spec(spec)
    chunks = chunker.chunk(page, "deep-headings.md")
    sections = chunker.sections(page)

    assert _words(c.text for c in chunks) == _words(body for _, _, body in sections)
    every_section = MarkdownChunker(max_depth=6).sections(page)
    assert set(_words(body for _, _, body in every_section)) <= set(
        _words(c.text for c in chunks)
    )


@pytest.mark.parametrize("spec", PROTOTYPES)
def test_prototype_never_crosses_a_section_unless_it_merges(spec, page):
    paths = {path for path, _, _ in MarkdownChunker(max_depth=6).sections(page)}

    for chunk in _chunks(spec, page):
        path = chunk.metadata["section_path"]
        info = chunk.metadata[strategies.CHUNKING_KEY]
        assert path in paths
        assert info["strategy"] == spec.split(":")[0]
        for member in info.get("merged_sections", [path]):
            assert (
                member == path
                or member.startswith(f"{path}/")
                or (member.rpartition("/")[0] == path.rpartition("/")[0])
            )


@pytest.mark.parametrize("spec", PROTOTYPES)
def test_prototype_cuts_between_sentences_and_keeps_code_whole(spec, page):
    chunks = _chunks(spec, page)
    titles = {title for _, title, _ in MarkdownChunker(max_depth=6).sections(page)}

    holding_code = [c for c in chunks if "value = 1" in c.text]
    assert len(holding_code) == 1
    code_line = next(line for line in page.splitlines() if line.startswith("# "))
    assert code_line in holding_code[0].text
    for chunk in chunks:
        last = chunk.text.split("\n\n")[-1].strip()
        assert last.endswith(".") or last.endswith("value = 1") or last in titles


def test_adaptive_merges_tiny_siblings_and_splits_the_long_section(page):
    chunks = _chunks("adaptive:budget=200,min_words=40", page)

    merged = [
        c.metadata[strategies.CHUNKING_KEY].get("merged_sections", []) for c in chunks
    ]
    tiny = next(m for m in merged if any("tiny-alpha" in path for path in m))
    assert sum("tiny-siblings/" in path for path in tiny) == 5
    long_parts = [
        c for c in chunks if c.metadata["section_path"] == "long-chapter/long-section"
    ]
    assert len(long_parts) > 1
    assert all(len(c.text.split()) <= 200 + 20 for c in long_parts)


def test_adaptive_merges_runs_of_tiny_sections_when_the_parent_does_not_fit(page):
    chunks = _chunks("adaptive:budget=50,min_words=20", page)

    merged = {
        tuple(c.metadata[strategies.CHUNKING_KEY]["merged_sections"])
        for c in chunks
        if "merged_sections" in c.metadata[strategies.CHUNKING_KEY]
    }
    tiny = [path for group in merged for path in group if "tiny-siblings/" in path]
    assert sorted(tiny) == sorted(
        f"long-chapter/tiny-siblings/tiny-{name}"
        for name in ("alpha", "bravo", "charlie", "delta", "echo")
    )
    assert all(len(group) > 1 for group in merged)


def test_paragraph_packs_up_to_the_budget(page):
    chunks = _chunks("paragraph:budget=150", page)

    assert all(len(c.text.split()) <= 150 for c in chunks)
    assert len(chunks) > len(MarkdownChunker(max_depth=5).chunk(page, "x"))


def test_breakpoint_respects_the_bounds(page):
    chunks = _chunks("breakpoint:budget=200,min_words=30", page)
    long_parts = [
        c for c in chunks if c.metadata["section_path"] == "long-chapter/long-section"
    ]

    assert len(long_parts) > 1
    assert all(30 <= len(c.text.split()) <= 200 for c in long_parts)


def test_parent_children_carry_their_section(page):
    chunker = strategies.chunker_from_spec("parent:child_words=80")
    chunks = chunker.chunk(page, "deep-headings.md")
    bodies = {path: body for path, _, body in chunker.sections(page)}

    for chunk in chunks:
        info = chunk.metadata[strategies.CHUNKING_KEY]
        assert info["parent_section"] == chunk.metadata["section_path"]
        assert info["parent_text"] == bodies[info["parent_section"]]
        assert chunk.text in info["parent_text"] or len(chunk.text.split()) <= 80


def test_prototypes_refuse_attached_footnotes():
    with pytest.raises(ValueError, match="footnotes=keep"):
        strategies.chunker_from_spec("paragraph:footnotes=attach")
    assert strategies.chunker_from_spec("depth:footnotes=attach,max_depth=3")


def test_bad_spec_is_refused():
    with pytest.raises(ValueError, match="strategy"):
        strategies.chunker_from_spec("fixed:budget=100")
    with pytest.raises(ValueError, match="headings"):
        strategies.chunker_from_spec("baseline:headings=inline")


# Headings


@pytest.mark.parametrize("spec", ["baseline", "paragraph:budget=150"])
def test_headings_none_is_the_body_only(spec, page):
    chunks = _chunks(
        f"{spec},headings=none" if ":" in spec else f"{spec}:headings=none", page
    )

    assert not any(c.text.startswith("#") for c in chunks)


def test_baseline_with_no_headings_is_todays_chunker(page):
    today = MarkdownChunker(max_depth=5).chunk(page, "x")
    baseline = strategies.chunker_from_spec("baseline").chunk(page, "x")

    assert [c.text for c in baseline] == [c.text for c in today]


@pytest.mark.parametrize("spec", ["baseline", "paragraph:budget=150"])
def test_headings_as_is_start_with_the_own_heading(spec, page):
    options = "headings=as-is"
    chunks = _chunks(f"{spec},{options}" if ":" in spec else f"{spec}:{options}", page)
    skipped = next(
        c for c in chunks if c.metadata["section_path"] == "introduction/skipped-level"
    )

    assert skipped.text.startswith("#### Skipped level\n\n")
    assert all(c.text.count("\n#") == 0 for c in chunks if "value = 1" not in c.text)


@pytest.mark.parametrize("spec", ["baseline", "paragraph:budget=150"])
def test_headings_prefixed_start_with_every_containing_heading(spec, page):
    options = "headings=prefixed"
    chunks = _chunks(f"{spec},{options}" if ":" in spec else f"{spec}:{options}", page)
    by_path: dict[str, list] = {}
    for chunk in chunks:
        by_path.setdefault(chunk.metadata["section_path"], []).append(chunk)

    skipped = by_path["introduction/skipped-level"][0]
    assert skipped.text.startswith(
        "# Deep headings\n## Introduction\n#### Skipped level\n\n"
    )
    long_parts = by_path["long-chapter/long-section"]
    assert len(long_parts) > 1
    assert all(
        c.text.startswith("# Deep headings\n## Long chapter\n### Long section\n\n")
        for c in long_parts
    )


def test_headings_prefixed_use_the_h1_when_the_page_has_one():
    text = "# Book\n\n## Part\n\nAlpha beta gamma.\n"
    chunks = strategies.chunker_from_spec("baseline:headings=prefixed").chunk(text, "b")

    assert chunks[-1].text == "# Book\n## Part\n\nAlpha beta gamma."


# Runner


def test_runner_swaps_the_markdown_chunker_and_restores_it(tmp_path):
    shutil.copy(DEEP, tmp_path / DEEP.name)
    spec = "paragraph:budget=150,headings=prefixed"

    with strategies.use_strategy(spec):
        inside = chunk_folder(tmp_path, "composite:max_depth=4")
    after = chunk_folder(tmp_path)

    assert {c.metadata[strategies.CHUNKING_KEY]["strategy"] for c in inside} == {
        "paragraph"
    }
    assert all(c.text.startswith("# Deep headings") for c in inside)
    assert not any(strategies.CHUNKING_KEY in c.metadata for c in after)
    assert type(resolve_chunker("markdown")) is MarkdownChunker


def test_runner_restores_the_chunker_after_an_error():
    with pytest.raises(RuntimeError):
        with strategies.use_strategy("paragraph"):
            raise RuntimeError("boom")

    assert type(resolve_chunker("markdown")) is MarkdownChunker


def test_runner_passes_manifest_options_under_the_spec():
    chunker = strategies.chunker_from_spec(
        "paragraph:budget=99", "max_depth=4,footnotes=keep"
    )

    assert chunker._max_depth == 4
    assert chunker._budget == 99


def test_describe_reports_chunks_of_a_folder(tmp_path):
    shutil.copy(DEEP, tmp_path / DEEP.name)

    report = strategies.describe("paragraph:budget=150", tmp_path)

    assert report["chunks"] > 10
    assert report["max"] <= 150


def test_run_calls_a_command_with_the_strategy_in_place(capsys):
    code = strategies.main(["--strategy", "paragraph", "--", "--help"])

    assert code == 0
    assert "duckdb-vectors" in capsys.readouterr().out
    assert type(resolve_chunker("markdown")) is MarkdownChunker


def test_profile_follows_commonmark_for_heading_lines():
    text = "## Real\n\nword\n\n" + "#" * 47 + "\n\n#hashtag word\n"
    result = profile.profile_text(text)

    assert [s.title for s in result.sections] == ["Real"]
    assert result.sections[0].own_words == 4
