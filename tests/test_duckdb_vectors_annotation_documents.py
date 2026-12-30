"""Pages and PDF files as the annotation commands read them: front matter, crc."""

from pathlib import Path

import pytest

from duckdb_vectors.annotation import documents as curation
from duckdb_vectors.annotation.documents import (
    documents,
    pages,
    read_front_matter,
    set_front_matter_key,
)
from duckdb_vectors.indexing import WalkRules


def test_set_front_matter_key_rewrites_only_that_key():
    page = "---\ntitle: A\nretrieval:\n  old: 1\nowner: bob\n---\n# A\n\nBody.\n"
    updated = set_front_matter_key(page, "retrieval", {"product": "Cedar"})
    assert read_front_matter(updated) == {
        "title": "A",
        "owner": "bob",
        "retrieval": {"product": "Cedar"},
    }
    assert updated.endswith("# A\n\nBody.\n")
    assert read_front_matter(set_front_matter_key(updated, "retrieval", None)) == {
        "title": "A",
        "owner": "bob",
    }
    assert set_front_matter_key("# A\n", "k", 1).startswith("---\nk: 1\n---\n")


def test_page_crc_ignores_front_matter_line_endings_and_trailing_space():
    from duckdb_vectors.annotation.documents import page_crc, set_crc

    plain = "---\ntitle: A\n---\nHello  \nWorld\n"
    assert page_crc(plain) == page_crc("Hello\r\nWorld")
    assert page_crc(plain) == page_crc("---\ntitle: B\n---\nHello\nWorld\n")
    assert page_crc(plain) != page_crc("Hello\nWorld!")
    value = page_crc(plain)
    assert len(value) == 8 and int(value, 16) >= 0
    stamped = set_crc(plain)
    assert read_front_matter(stamped) == {"title": "A", "crc": value}
    assert page_crc(stamped) == value


def test_write_sidematter_creates_updates_and_deletes_the_file(tmp_path):
    from duckdb_vectors.annotation.documents import read_target, write_sidematter

    page = tmp_path / "a.md"
    page.write_text("# A\n\nBody.\n")
    side = tmp_path / "a.md.sidematter.yaml"
    assert write_sidematter(page, {"crc": "0123abcd", "owner": "me"}) is True
    assert write_sidematter(page, {"crc": "0123abcd"}) is False  # nothing changes
    assert read_target(page, "sidematter") == {"crc": "0123abcd", "owner": "me"}
    write_sidematter(page, {"crc": None})
    assert read_target(page, "sidematter") == {"owner": "me"}
    write_sidematter(page, {"owner": None})
    assert not side.exists()
    assert page.read_text() == "# A\n\nBody.\n"


def test_is_current_reads_the_stored_crc_it_is_given():
    from duckdb_vectors.annotation.documents import is_current, page_crc

    text = "---\ncrc: 00000000\n---\nBody.\n"
    assert is_current(text, True) is False  # the front matter crc is stale
    assert is_current(text, True, page_crc(text)) is True  # the sidematter's
    assert is_current(text, True, "") is False  # no crc in the sidematter
    assert is_current(text, False, page_crc(text)) is False  # tags missing


def test_documents_lists_markdown_and_pdf_files(kb_pdf):
    (kb_pdf / "notes.md").write_text("# Notes\n", encoding="utf-8")
    names = [p.name for p in curation.documents(kb_pdf)]
    assert names == ["annual-report.pdf", "notes.md"]
    assert [p.name for p in curation.pages(kb_pdf)] == ["notes.md"]


def test_pdf_page_texts_reads_each_page_through_the_pdf_chunker(kb_pdf):
    texts = curation.pdf_page_texts(kb_pdf / "annual-report.pdf")
    assert list(texts) == [1, 2, 3]
    assert "Beacon Annual Report" in texts[1] and "thirty days" in texts[3]


def test_document_crc_hashes_the_bytes_of_a_pdf_and_the_body_of_a_page(kb_pdf):
    pdf = kb_pdf / "annual-report.pdf"
    assert curation.document_crc(pdf) == curation.file_crc(pdf)
    assert len(curation.file_crc(pdf)) == 8
    page = kb_pdf / "notes.md"
    page.write_text("---\ntitle: x\n---\nBody\n", encoding="utf-8")
    assert curation.document_crc(page) == curation.page_crc("Body\n")


KIM = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "pdf"
    / "20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
)


def test_pdf_page_texts_follow_the_chunking_options():
    footer = "www.itrevolution.com"
    dropped = curation.pdf_page_texts(KIM)
    kept = curation.pdf_page_texts(KIM, {"drop_repeated_lines": False})
    assert sum(footer in text for text in dropped.values()) == 0
    assert sum(footer in text for text in kept.values()) == 22


def test_the_markdown_chunker_ignores_the_pdf_options():
    chunker = curation.markdown_chunker(
        {"max_depth": 5, "drop_repeated_lines": False, "overlap_words": 0}
    )
    assert chunker._max_depth == 5
    assert chunker._overlap_words == 0


def test_an_impossible_date_in_the_front_matter_is_ignored():
    assert read_front_matter("---\ndate: 2026-13-45\n---\n# A\n") == {}


@pytest.mark.parametrize("text", ["owner: ann\ndate: 2026-13-45\n", "owner: [ann\n"])
def test_a_sidematter_file_that_cannot_be_read_is_never_replaced(tmp_path, text):
    side = tmp_path / "a.md.sidematter.yaml"
    side.write_text(text)
    with pytest.raises(ValueError, match="a.md.sidematter.yaml"):
        curation.write_sidematter(tmp_path / "a.md", {"crc": "0"})
    assert side.read_text() == text


@pytest.fixture
def site(tmp_path):
    """A folder with one page that each rule of the walk leaves out."""
    names = [
        "a.md",
        "sub/b.md",
        "archive/old.md",
        "drafted/c.md",
        "credentials.md",
        "node_modules/p/README.md",
        ".vitepress/theme/d.md",
    ]
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {name}\n\nBody.\n", encoding="utf-8")
    (tmp_path / "big.md").write_text("x" * 2000, encoding="utf-8")
    (tmp_path / "paper.pdf").write_bytes(b"%PDF" + b"\0" * 2000)
    (tmp_path / ".gitignore").write_text("drafted/\n", encoding="utf-8")
    return tmp_path


def _names(folder, found):
    return [path.relative_to(folder).as_posix() for path in found]


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
def test_the_pages_are_those_that_the_index_keeps(site):
    rules = WalkRules(ignore=(*WalkRules().ignore, "archive/"), max_file_bytes=1000)
    kept = ["a.md", "sub/b.md"]
    assert _names(site, pages(site, rules=rules)) == kept
    # The size cap is for text: a PDF is read whatever its size.
    assert _names(site, documents(site, rules=rules)) == ["a.md", "paper.pdf", kept[1]]
    assert _names(site, pages(site, rules=rules, recursive=False)) == ["a.md"]
    assert _names(site, pages(site, (site / "sub",), rules)) == ["a.md"]


def test_the_pages_follow_the_shipped_rules_by_default(site):
    found = _names(site, pages(site))
    assert found == ["a.md", "archive/old.md", "big.md", "sub/b.md"]
    rules = WalkRules(include=(".vitepress/",))
    assert ".vitepress/theme/d.md" in _names(site, pages(site, rules=rules))
