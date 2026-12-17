"""Repeated page lines: running headers and footers are found and dropped."""

import pytest

from duckdb_vectors.chunkers.page_lines import RepeatedLines, drop_repeated_lines

WORDS = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo".split()


def _body(page: int) -> str:
    """Two lines that no other page repeats, even with digits folded."""
    word = WORDS[page % len(WORDS)]
    return f"Body of page {page} talks about {word}.\nThe {word} section goes on."


def test_a_footer_with_a_page_number_is_dropped_from_every_page():
    pages = {n: f"{_body(n)}\nAcme report - page {n} of 6" for n in range(1, 7)}
    cleaned, removed = drop_repeated_lines(pages)
    assert removed == ["Acme report - page 1 of 6"]
    for number, text in cleaned.items():
        assert "Acme report" not in text
        assert f"Body of page {number}" in text


def test_a_header_is_dropped_whatever_its_spacing():
    pages = {n: f"  Annual   review {2026}\n{_body(n)}" for n in range(1, 6)}
    cleaned, _ = drop_repeated_lines(pages)
    assert all("Annual" not in text for text in cleaned.values())


def test_odd_and_even_headers_are_both_dropped():
    pages = {
        n: f"{'Chapter one' if n % 2 else 'The book title'}\n{_body(n)}"
        for n in range(1, 9)
    }
    cleaned, removed = drop_repeated_lines(pages)
    assert sorted(removed) == ["Chapter one", "The book title"]
    assert all("Chapter one" not in t and "book" not in t for t in cleaned.values())


def test_a_header_on_odd_pages_only_is_dropped():
    pages = {n: _body(n) for n in range(1, 11)}
    for number in (1, 3, 5, 7):
        pages[number] = f"Odd header\n{pages[number]}"
    cleaned, removed = drop_repeated_lines(pages)
    assert removed == ["Odd header"]
    assert all("Odd header" not in text for text in cleaned.values())


def test_a_short_document_is_left_as_it_is():
    pages = {n: f"Same header\n{_body(n)}" for n in range(1, 4)}
    cleaned, removed = drop_repeated_lines(pages)
    assert cleaned == pages
    assert removed == []


def test_a_title_on_one_page_is_kept():
    pages = {n: f"Footer\n{_body(n)}" for n in range(1, 7)}
    pages[1] = f"The real title\n{pages[1]}"
    cleaned, _ = drop_repeated_lines(pages)
    assert cleaned[1].startswith("The real title")


def test_a_line_seen_on_few_pages_is_kept():
    pages = {n: _body(n) for n in range(1, 11)}
    for number in (2, 5, 9):
        pages[number] = f"See the appendix\n{pages[number]}"
    cleaned, removed = drop_repeated_lines(pages)
    assert removed == []
    assert cleaned == pages


def test_a_repeated_line_in_the_middle_of_a_page_is_kept():
    middle = "one\ntwo\nthree\nRepeated sentence\nfour\nfive\nsix"
    pages = {n: middle for n in range(1, 7)}
    cleaned, _ = drop_repeated_lines(pages)
    assert all("Repeated sentence" in text for text in cleaned.values())


def test_a_page_without_the_line_is_unchanged():
    pages = {n: f"{_body(n)}\nFooter {n}" for n in range(1, 7)}
    pages[3] = "Only a figure caption"
    cleaned, _ = drop_repeated_lines(pages)
    assert cleaned[3] == "Only a figure caption"
    assert all("Footer" not in text for text in cleaned.values())


@pytest.mark.parametrize(
    "pages",
    [
        {n: f"{_body(n)}\nAcme report - page {n} of 6" for n in range(1, 7)},
        {
            n: f"{'Chapter one' if n % 2 else 'The book title'}\n{_body(n)}"
            for n in range(1, 9)
        },
        {n: f"Same header\n{_body(n)}" for n in range(1, 4)},
        {n: _body(n) for n in range(1, 6)},
    ],
)
def test_repeated_lines_matches_the_whole_document_function(pages):
    stats = RepeatedLines()
    for number, text in pages.items():
        stats.add(number, text)
    streamed = {number: stats.clean(number, text) for number, text in pages.items()}
    cleaned, removed = drop_repeated_lines(pages)
    assert streamed == cleaned
    assert stats.removed() == removed
