"""Shared curation helpers (src/development/curation.py): prompts, front matter."""

import pytest

from development import curation
from development.curation import (
    load_prompt,
    read_front_matter,
    set_front_matter_key,
)
from development.paths import PROMPTS

ALL_PROMPTS = [
    ("contextual-header", 1),
    ("schema-discovery", 2),
    ("tagging", 2),
    ("query-local", 1),
    ("query-contextual", 1),
    ("relevance-judge", 1),
]


@pytest.mark.parametrize(("name", "version"), ALL_PROMPTS)
def test_prompts_declare_exactly_the_inputs_they_use(name, version):
    prompt = load_prompt(name, version)
    assert (PROMPTS / f"{name}.v{version}.md").exists()
    assert prompt.name == name
    assert prompt.placeholders() == set(prompt.inputs)
    assert prompt.system


def test_leakage_guard_of_the_prompts():
    for name in ("query-local", "query-contextual", "relevance-judge"):
        prompt = load_prompt(name)
        assert prompt.sees_tags is False
        assert not {"tags", "schema", "metadata", "context"} & set(prompt.inputs)
    for name, version in (("tagging", 2), ("contextual-header", 1)):
        assert load_prompt(name, version).sees_queries is False
    # Schema discovery sees dev queries by design; the script passes only those.
    assert load_prompt("schema-discovery", 2).sees_queries is True


def test_render_requires_every_input():
    prompt = load_prompt("query-local")
    assert "Refunds" in prompt.render(passage="Refunds take 30 days.", count="2")
    with pytest.raises(ValueError, match="missing inputs"):
        prompt.render(passage="x")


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
    from development.curation import page_crc, read_front_matter, set_crc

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
    from development.curation import read_target, write_sidematter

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
    from development.curation import is_current, page_crc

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
