"""The text chunker splits plain text on structure and windows long segments."""

from pathlib import Path

from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.indexing import WalkRules

FIXTURE = (
    Path(__file__).resolve().parent.parent / "fixtures" / "text" / "travel-policy.txt"
)


def _words(count: int) -> str:
    return " ".join(f"w{index}" for index in range(count))


def test_blocks_keep_their_structure():
    text = (
        "# Title\n"
        "\n"
        "Intro paragraph.\n"
        "\n"
        "- first\n"
        "- second\n"
        "\n"
        "```python\n"
        "code line\n"
        "\n"
        "after blank\n"
        "```\n"
        "\n"
        "Tail paragraph.\n"
    )
    chunks = TextChunker().chunk(text, "a.txt")
    assert [chunk.text for chunk in chunks] == [
        "# Title\n\nIntro paragraph.",
        "- first\n- second",
        "```python\ncode line\n\nafter blank\n```",
        "Tail paragraph.",
    ]
    assert [chunk.position for chunk in chunks] == [0, 1, 2, 3]


def test_long_segment_is_windowed_with_overlap():
    chunks = TextChunker(target_words=5, overlap_words=2).chunk(_words(10), "a.txt")
    words = [chunk.text.split() for chunk in chunks]
    assert len(words) == 3
    assert words[0][-2:] == words[1][:2]
    assert words[1][-2:] == words[2][:2]


def test_options_are_read_from_the_variant():
    chunker = TextChunker.from_variant("target_words=7,overlap_words=3,unknown=1")
    assert chunker.target_words == 7
    assert chunker.overlap_words == 3


def test_empty_and_blank_text_yield_no_chunk():
    assert TextChunker().chunk("", "a.txt") == []
    assert TextChunker().chunk(" \n\n\t ", "a.txt") == []


def test_crlf_is_normalized():
    chunks = TextChunker().chunk("one\r\n\r\ntwo\r\n", "a.txt")
    assert [chunk.text for chunk in chunks] == ["one", "two"]


def test_invalid_utf8_is_replaced_not_fatal(tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes(b"good \xff text")
    chunks = list(TextChunker().chunk_file(path))
    assert "good" in chunks[0].text
    assert "text" in chunks[0].text


def test_mime_types_claimed(tmp_path):
    chunker = TextChunker()
    for name in ("a.txt", "a.csv"):
        assert chunker.handles(tmp_path / name), name
    for name in ("a.md", "a.pdf", "a.html", "a.json"):
        assert not chunker.handles(tmp_path / name), name


def test_the_fixture_keeps_structure_and_windows_the_long_paragraph():
    chunks = list(TextChunker(target_words=20, overlap_words=5).chunk_file(FIXTURE))
    texts = [chunk.text for chunk in chunks]
    assert texts[0] == (
        "# Travel policy\n\nEmployees book standard class and keep every receipt."
    )
    assert "- receipts within 30 days\n- attach the original invoice" in texts
    code = next(text for text in texts if text.startswith("```text"))
    assert "Fenced code block.\n\nThe blank line above stays inside the block." in code
    start = next(
        index for index, text in enumerate(texts) if text.startswith("A long paragraph")
    )
    long_windows = texts[start:]
    assert len(long_windows) >= 2
    assert long_windows[0].split()[-5:] == long_windows[1].split()[:5]


def test_text_chunker_is_exported_from_the_package():
    from duckdb_vectors import TextChunker as Exported

    assert Exported is TextChunker


def test_handles_the_configured_extensions_and_filenames(tmp_path):
    chunker = TextChunker()
    assert chunker.handles(tmp_path / "analysis.m")
    assert chunker.handles(tmp_path / "main.py")
    assert chunker.handles(tmp_path / "Dockerfile")
    assert chunker.handles(tmp_path / "notes.txt")
    assert not chunker.handles(tmp_path / "records.json")


def test_configure_replaces_the_text_extensions(tmp_path):
    chunker = TextChunker()
    chunker.configure(WalkRules(text_extensions=frozenset({".json"})))
    assert chunker.handles(tmp_path / "records.json")
    assert not chunker.handles(tmp_path / "analysis.m")
