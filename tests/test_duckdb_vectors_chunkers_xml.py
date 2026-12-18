"""The XML chunker cuts on section elements and falls back to text."""

from pathlib import Path

import pytest

from duckdb_vectors.chunkers.composite import CompositeChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.chunkers.xml import (
    DEFAULT_MAX_DEPTH,
    DEFAULT_SECTION_TAGS,
    DEFAULT_TARGET_WORDS,
    XmlChunker,
)
from duckdb_vectors.indexing import WalkRules

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "xml"

ARTICLE = """<?xml version="1.0" encoding="UTF-8"?>
<article>
  <title>Nested</title>
  <body>
    <sec id="s1"><title>First</title><p>alpha beta gamma</p></sec>
    <sec id="s2">
      <title>Second</title>
      <p>delta epsilon</p>
      <sec id="s2a"><p>nested phrase only here</p></sec>
      <p>zeta eta</p>
    </sec>
  </body>
</article>
"""


def _words(count: int) -> str:
    return " ".join(f"w{index}" for index in range(count))


def test_sections_become_chunks_with_their_element_path():
    chunks = XmlChunker().chunk(ARTICLE, "article.xml")
    assert [" ".join(chunk.text.split()) for chunk in chunks] == [
        "Nested",
        "First alpha beta gamma",
        "Second delta epsilon zeta eta",
        "nested phrase only here",
    ]
    assert [chunk.metadata.get("element_path") for chunk in chunks] == [
        None,
        "article/body/sec",
        "article/body/sec[2]",
        "article/body/sec[2]/sec",
    ]
    assert [chunk.metadata.get("tag") for chunk in chunks] == [
        None,
        "sec",
        "sec",
        "sec",
    ]


def test_chunks_keep_the_document_order_and_the_position_sequence():
    chunks = XmlChunker().chunk(ARTICLE, "article.xml")
    assert [chunk.position for chunk in chunks] == list(range(len(chunks)))
    assert [chunk.chunk_id for chunk in chunks] == [
        f"article.xml:{index}" for index in range(len(chunks))
    ]


def test_a_nested_section_is_not_indexed_twice():
    chunks = XmlChunker().chunk(ARTICLE, "article.xml")
    joined = " ".join(chunk.text for chunk in chunks)
    assert joined.count("nested phrase only here") == 1
    outer = next(
        chunk
        for chunk in chunks
        if chunk.metadata.get("element_path") == "article/body/sec[2]"
    )
    assert "nested phrase" not in outer.text


def test_a_document_without_section_tags_falls_back_to_text_windows():
    pom = "<project><modelVersion>4.0.0</modelVersion><name>demo</name></project>"
    chunks = XmlChunker(target_words=3).chunk(pom, "pom.xml")
    assert chunks
    assert all("element_path" not in chunk.metadata for chunk in chunks)
    assert "demo" in " ".join(chunk.text for chunk in chunks)


def test_malformed_xml_falls_back_to_text():
    chunks = XmlChunker().chunk("<article><sec>broken", "broken.xml")
    assert chunks
    assert all("element_path" not in chunk.metadata for chunk in chunks)
    assert "broken" in " ".join(chunk.text for chunk in chunks)


def test_an_entity_declaration_is_refused_and_falls_back_to_text():
    document = (
        '<!DOCTYPE article [<!ENTITY laugh "ha">]><article><sec>&laugh;</sec></article>'
    )
    chunks = XmlChunker().chunk(document, "entity.xml")
    assert all("element_path" not in chunk.metadata for chunk in chunks)
    assert "<!ENTITY" in " ".join(chunk.text for chunk in chunks)


def test_an_external_entity_is_never_fetched():
    document = (
        '<!DOCTYPE article [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        "<article><sec>&xxe;</sec></article>"
    )
    chunks = XmlChunker().chunk(document, "xxe.xml")
    joined = " ".join(chunk.text for chunk in chunks)
    assert all("element_path" not in chunk.metadata for chunk in chunks)
    assert "root:" not in joined


def test_the_encoding_declaration_is_honoured(tmp_path):
    path = tmp_path / "latin.xml"
    path.write_bytes(
        '<?xml version="1.0" encoding="ISO-8859-1"?>'
        "<article><sec>caf\xe9</sec></article>".encode("latin-1")
    )
    chunks = list(XmlChunker().chunk_file(path))
    assert chunks[0].text == "café"
    assert chunks[0].metadata["element_path"] == "article/sec"


def test_empty_and_text_free_documents_yield_no_chunk():
    assert XmlChunker().chunk("", "empty.xml") == []
    assert XmlChunker().chunk("<article><sec>  </sec></article>", "empty.xml") == []


def test_an_oversized_section_is_windowed_with_its_path():
    document = f"<article><sec>{_words(10)}</sec></article>"
    chunks = XmlChunker(target_words=5, overlap_words=2).chunk(document, "long.xml")
    assert len(chunks) == 3
    assert {chunk.metadata["element_path"] for chunk in chunks} == {"article/sec"}
    words = [chunk.text.split() for chunk in chunks]
    assert words[0][-2:] == words[1][:2]
    assert words[1][-2:] == words[2][:2]


def test_max_depth_folds_a_deeper_section_into_its_ancestor():
    document = "<root><sec>one<sec>two<sec>three</sec></sec></sec></root>"
    chunks = XmlChunker(max_depth=2).chunk(document, "deep.xml")
    assert [chunk.metadata["element_path"] for chunk in chunks] == [
        "root/sec",
        "root/sec/sec",
    ]
    assert chunks[1].text == "two three"


def test_namespace_prefixes_are_ignored_in_the_path():
    document = (
        '<jats:article xmlns:jats="http://jats.example/ns">'
        "<jats:sec>hello</jats:sec></jats:article>"
    )
    chunks = XmlChunker().chunk(document, "jats.xml")
    assert chunks[0].metadata == {
        "element_path": "article/sec",
        "tag": "sec",
    }


def test_element_boundaries_keep_words_apart():
    chunks = XmlChunker().chunk(
        "<sec><p>Hello</p><p>World</p>keep<!-- note -->tail</sec>", "a.xml"
    )
    assert chunks[0].text == "Hello World keep tail"


def test_character_references_and_cdata_are_text():
    chunks = XmlChunker().chunk(
        "<sec>a &amp; b &#169; <![CDATA[<raw>]]></sec>", "a.xml"
    )
    assert chunks[0].text == "a & b © <raw>"


def test_options_are_read_from_the_variant():
    chunker = XmlChunker.from_variant(
        "section_tags=sec|chapter,max_depth=2,target_words=7,overlap_words=3,unknown=1"
    )
    assert chunker.section_tags == frozenset({"sec", "chapter"})
    assert chunker.max_depth == 2
    assert chunker.target_words == 7
    assert chunker.overlap_words == 3


def test_defaults():
    chunker = XmlChunker()
    assert chunker.section_tags == frozenset(DEFAULT_SECTION_TAGS)
    assert chunker.max_depth == DEFAULT_MAX_DEPTH
    assert chunker.target_words == DEFAULT_TARGET_WORDS
    assert chunker.overlap_words == 0


@pytest.mark.parametrize(
    "make",
    [
        lambda: XmlChunker(section_tags=[]),
        lambda: XmlChunker(max_depth=0),
        lambda: XmlChunker(target_words=0),
        lambda: XmlChunker(target_words=5, overlap_words=5),
    ],
)
def test_invalid_options_are_rejected(make):
    with pytest.raises(ValueError):
        make()


def test_a_non_integer_option_is_rejected():
    with pytest.raises(ValueError):
        XmlChunker.from_variant("max_depth=wide")


def test_xml_is_claimed_by_suffix(tmp_path):
    chunker = XmlChunker()
    assert chunker.handles(tmp_path / "article.xml")
    assert chunker.handles(tmp_path / "ARTICLE.XML")
    assert not chunker.handles(tmp_path / "article.md")
    assert not chunker.handles(tmp_path / "article.json")
    assert not chunker.handles(tmp_path / "article.sidematter.yaml")


def test_the_text_chunker_releases_xml(tmp_path):
    assert not TextChunker().handles(tmp_path / "article.xml")


def test_the_composite_routes_xml_to_the_xml_chunker(tmp_path):
    composite = resolve_chunker("composite")
    assert isinstance(composite.owner(tmp_path / "article.xml"), XmlChunker)


def test_the_composite_keeps_the_size_cap_for_xml(tmp_path):
    path = tmp_path / "big.xml"
    path.write_text("<article>" + "a" * 100 + "</article>")
    composite = CompositeChunker([XmlChunker()])
    composite.configure(WalkRules(max_file_bytes=10))
    assert composite.files(tmp_path) == []
    assert composite.skipped == {"too_large": 1}


def test_the_jats_fixture_is_cut_on_sections():
    chunks = list(XmlChunker().chunk_file(FIXTURES / "jats-article.xml"))
    paths = [chunk.metadata.get("element_path") for chunk in chunks]
    assert "article/body/sec" in paths
    assert "article/body/sec[2]" in paths
    assert "article/body/sec[2]/sec" in paths
    needles = [chunk for chunk in chunks if "quiet otter lantern" in chunk.text]
    assert len(needles) == 1
    assert needles[0].metadata["element_path"] == "article/body/sec[2]/sec"


def test_the_pom_fixture_stays_searchable():
    chunks = list(XmlChunker().chunk_file(FIXTURES / "pom.xml"))
    assert chunks
    assert all("element_path" not in chunk.metadata for chunk in chunks)
    assert "demo" in " ".join(chunk.text for chunk in chunks)
