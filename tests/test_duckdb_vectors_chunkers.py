"""MarkdownChunker: header splitting, stable ids, custom chunker, frontmatter."""

import json
import threading
import time
from pathlib import Path

import pytest

from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.registry import register_chunker, resolve_chunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.indexing import MAX_REPORTED_SKIPS, WalkRules
from duckdb_vectors.locator import local_path
from duckdb_vectors.models import Chunk

FIXTURES = Path(__file__).parent / "fixtures"
TREE = FIXTURES / "chunker_tree"
REPOSITORY = Path(__file__).resolve().parent.parent / "fixtures" / "repository"

SAMPLE = """# Title

Intro paragraph with context.

## Section A

Alpha body content for the first section.

## Section B

Beta body content for the second section.
"""


@pytest.mark.parametrize("frontmatter", [False, True])
def test_chunk_file_streams_the_document_instead_of_reading_it_whole(
    tmp_path, monkeypatch, frontmatter
):
    page = tmp_path / "book.md"
    head = "---\ntitle: Book\n---\n" if frontmatter else ""
    page.write_text(
        head + "# Book\n\n" + ("A line of the book.\n\n" * 20000), encoding="utf-8"
    )
    expected = MarkdownChunker().chunk(page.read_text(encoding="utf-8"), str(page))
    original = Path.read_text

    def guarded(self, *args, **kwargs):
        assert self != page, "the document is read whole"
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)
    chunks = list(MarkdownChunker().chunk_file(page))
    assert [chunk.model_dump() for chunk in chunks] == [
        chunk.model_dump() for chunk in expected
    ]


def test_splits_on_headers_with_stable_ids():
    chunker = MarkdownChunker()
    chunks = chunker.chunk(SAMPLE, "doc.md")
    assert len(chunks) >= 3
    ids = [chunk.chunk_id for chunk in chunks]
    assert ids == [f"doc.md:{i}" for i in range(len(chunks))]
    titles = {chunk.title for chunk in chunks}
    assert "Section A" in titles
    assert "Section B" in titles


def test_rechunk_is_idempotent():
    chunker = MarkdownChunker()
    first = chunker.chunk(SAMPLE, "doc.md")
    second = chunker.chunk(SAMPLE, "doc.md")
    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert [c.text for c in first] == [c.text for c in second]


def test_long_section_is_windowed():
    body = " ".join(f"word{i}" for i in range(900))
    doc = f"# Big\n\n{body}"
    chunker = MarkdownChunker(target_words=300, overlap_words=40)
    chunks = chunker.chunk(doc, "big.md")
    assert len(chunks) >= 3


class _CustomChunker:
    def chunk(self, text: str, source: str) -> list[Chunk]:
        return [Chunk(chunk_id=f"{source}:0", text=text, locator=source)]


def test_custom_chunker_is_accepted():
    chunker = _CustomChunker()
    chunks = chunker.chunk("one blob", "x.md")
    assert len(chunks) == 1
    assert chunks[0].chunk_id == "x.md:0"


def test_frontmatter_keys_merge_into_every_chunk():
    text = (FIXTURES / "with_frontmatter.md").read_text(encoding="utf-8")
    chunks = MarkdownChunker().chunk(text, "policy.md")
    assert len(chunks) >= 2
    for chunk in chunks:
        assert chunk.metadata["kind"] == "policy"
        assert chunk.metadata["owner"] == "alice"
        assert chunk.metadata["tags"] == ["security", "access"]
        assert "section_path" in chunk.metadata


def test_frontmatter_does_not_clobber_section_path():
    text = "---\nsection_path: injected\n---\n# Title\n\nBody text here.\n"
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert chunks
    for chunk in chunks:
        assert chunk.metadata["section_path"] != "injected"


def test_no_frontmatter_yields_only_the_reserved_keys():
    chunks = MarkdownChunker().chunk(SAMPLE, "doc.md")
    assert chunks
    for chunk in chunks:
        assert set(chunk.metadata) == {"section_path", "document"}


def test_malformed_frontmatter_does_not_raise():
    text = "---\n: : :\n---\n# Title\n\nbody\n"
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert chunks
    for chunk in chunks:
        assert set(chunk.metadata) == {"section_path", "document"}


def test_registry_round_trip():
    register_chunker("dummy", lambda variant: _CustomChunker())
    chunker = resolve_chunker("dummy")
    assert isinstance(chunker, _CustomChunker)


def test_registry_raises_on_unknown():
    with pytest.raises(ValueError, match="Unknown chunker") as excinfo:
        resolve_chunker("nope")
    assert "markdown" in str(excinfo.value)


def test_registry_resolves_markdown_default():
    chunker = resolve_chunker("markdown")
    assert isinstance(chunker, MarkdownChunker)


def test_markdown_default_is_filesystem_chunker():
    chunker = resolve_chunker("markdown")
    assert isinstance(chunker, FilesystemChunker)
    for name in (
        "chunk_folder",
        "chunk_file",
        "handles",
        "begin_indexing",
        "end_indexing",
        "begin_folder",
        "end_folder",
        "begin_file",
        "end_file",
    ):
        assert callable(getattr(chunker, name))


def test_handles_matches_markdown_case_insensitively():
    chunker = MarkdownChunker()
    assert chunker.handles(Path("x.md")) is True
    assert chunker.handles(Path("X.MD")) is True
    assert chunker.handles(Path("notes.txt")) is False
    assert chunker.handles(Path("README")) is False


def test_markdown_handles_md_and_markdown_via_mime():
    """Both markdown suffixes resolve to ``text/markdown`` through the stdlib
    mapping seeded at import, and ``guess_type`` lowercases the suffix so an
    uppercase ``.MD`` matches too."""
    import mimetypes

    assert mimetypes.guess_type("x.MD")[0] == "text/markdown"
    assert mimetypes.guess_type("x.markdown")[0] == "text/markdown"
    chunker = MarkdownChunker()
    assert chunker.handles(Path("x.MD")) is True
    assert chunker.handles(Path("x.markdown")) is True


def test_chunk_folder_recursive_covers_tree_and_skips_non_markdown():
    chunks = list(MarkdownChunker().chunk_folder(TREE, recursive=True))
    sources = {local_path(chunk.locator) for chunk in chunks}
    assert sources == {
        "aaa.md",
        "top.md",
        "zebra.md",
        "sub/nested.md",
        "sub/deeper/leaf.md",
    }
    assert all(not local_path(chunk.locator).endswith(".txt") for chunk in chunks)
    for chunk in chunks:
        path = TREE / local_path(chunk.locator)
        assert local_path(chunk.locator) == path.relative_to(TREE).as_posix()
        assert chunk.chunk_id == f"{local_path(chunk.locator)}:{chunk.position}"


def test_chunk_folder_non_recursive_yields_only_top_level():
    chunks = list(MarkdownChunker().chunk_folder(TREE, recursive=False))
    assert {local_path(chunk.locator) for chunk in chunks} == {
        "aaa.md",
        "top.md",
        "zebra.md",
    }


def test_chunk_file_yields_chunks_for_one_markdown_file():
    chunks = list(MarkdownChunker().chunk_file(TREE / "top.md"))
    assert chunks
    assert all(isinstance(chunk, Chunk) for chunk in chunks)


class _RecordingChunker(MarkdownChunker):
    """Records lifecycle hook calls to assert the ordering contract."""

    def __init__(self) -> None:
        super().__init__()
        self.events: list[tuple[str, str]] = []

    def begin_indexing(self) -> None:
        self.events.append(("begin_indexing", ""))

    def end_indexing(self) -> None:
        self.events.append(("end_indexing", ""))

    def begin_folder(self, path: Path) -> None:
        self.events.append(("begin_folder", path.name))

    def end_folder(self, path: Path) -> None:
        self.events.append(("end_folder", path.name))

    def begin_file(self, path: Path) -> None:
        self.events.append(("begin_file", path.name))

    def end_file(self, path: Path) -> None:
        self.events.append(("end_file", path.name))


def test_hook_ordering_contract_over_tree():
    chunker = _RecordingChunker()
    chunker.begin_indexing()
    list(chunker.chunk_folder(TREE, recursive=True))
    chunker.end_indexing()

    events = chunker.events
    assert events[0] == ("begin_indexing", "")
    assert events[-1] == ("end_indexing", "")

    folder_stack: list[str] = []
    open_file: str | None = None
    for kind, name in events[1:-1]:
        if kind == "begin_folder":
            assert open_file is None
            folder_stack.append(name)
        elif kind == "end_folder":
            assert open_file is None
            assert folder_stack and folder_stack[-1] == name
            folder_stack.pop()
        elif kind == "begin_file":
            assert folder_stack, "a file opened outside any folder"
            assert open_file is None, "files must not interleave"
            open_file = name
        elif kind == "end_file":
            assert open_file == name
            open_file = None
    assert folder_stack == []
    assert open_file is None


def test_each_folder_hook_fires_exactly_once_despite_sort_interleave():
    """A directory whose files bracket a subdirectory in sorted order must
    still open and close exactly once.

    The fixture root holds ``aaa.md`` and ``zebra.md`` on either side of the
    ``sub/`` subdirectory, so the sorted walk visits the root, descends into
    ``sub``, then returns to the root. Grouping files by parent keeps each
    directory's ``begin_folder``/``end_folder`` pair singular.
    """
    chunker = _RecordingChunker()
    list(chunker.chunk_folder(TREE, recursive=True))

    begins = [name for kind, name in chunker.events if kind == "begin_folder"]
    ends = [name for kind, name in chunker.events if kind == "end_folder"]

    # The root directory (name == TREE.name) is bracketed by aaa.md / zebra.md
    # yet must appear only once among the begin_folder events.
    assert begins.count(TREE.name) == 1
    # Every directory opens exactly as many times as it closes, and no
    # directory is opened twice.
    assert sorted(begins) == sorted(ends)
    assert len(begins) == len(set(begins))


def test_markdown_chunker_pools_one_connection_per_run(tmp_path, monkeypatch):
    """Every file in a run reuses one connection; end_indexing closes it."""
    import duckdb

    from duckdb_vectors.chunkers import markdown as markdown_module

    opened = []
    real_connect = duckdb.connect

    def counting_connect(*args, **kwargs):
        con = real_connect(*args, **kwargs)
        opened.append(con)
        return con

    monkeypatch.setattr(markdown_module.duckdb, "connect", counting_connect)
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.md").write_text(f"# {name}\n\nBody of {name}.\n")

    chunker = MarkdownChunker()
    chunker.begin_indexing()
    chunks = list(chunker.chunk_folder(tmp_path))
    assert len(opened) == 1
    assert chunker._connection is opened[0]
    chunker.end_indexing()
    assert chunker._connection is None
    assert {local_path(chunk.locator) for chunk in chunks} == {"a.md", "b.md", "c.md"}

    # A direct text-level call after a run reconnects lazily and still works.
    assert chunker.chunk(SAMPLE, source="direct.md")
    assert len(opened) == 2
    chunker.end_indexing()


def test_frontmatter_dates_are_json_serializable_iso_text():
    text = (
        "---\n"
        "started: 2026-05-30\n"
        "at: 2026-05-30 10:00:00\n"
        "execution:\n"
        "  started: 2026-05-31\n"
        "days: [2026-06-01, 2026-06-02]\n"
        "---\n# Title\n\nBody text here.\n"
    )
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert chunks
    for chunk in chunks:
        json.dumps(chunk.metadata)
        assert chunk.metadata["started"] == "2026-05-30"
        assert chunk.metadata["at"] == "2026-05-30T10:00:00"
        assert chunk.metadata["execution"] == {"started": "2026-05-31"}
        assert chunk.metadata["days"] == ["2026-06-01", "2026-06-02"]


def test_frontmatter_set_is_json_serializable():
    text = "---\nflags: !!set {a, b}\n---\n# Title\n\nBody text here.\n"
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert chunks
    for chunk in chunks:
        json.dumps(chunk.metadata)
        assert isinstance(chunk.metadata["flags"], str)


SECTIONED = """---
product: Cedar
retrieval:
  kind: guide
sections:
  title/section-a:
    retrieval:
      context: Alpha is the setup part of the Cedar guide.
  title/missing:
    retrieval:
      context: never used
---
# Title

Intro paragraph with context.

## Section A

Alpha body content for the first section.

## Section B

Beta body content for the second section.
"""


def test_sections_entry_is_merged_into_its_section_only(caplog):
    chunks = {
        c.metadata["section_path"]: c
        for c in MarkdownChunker().chunk(SECTIONED, "doc.md")
    }
    alpha = chunks["title/section-a"].metadata
    assert alpha["retrieval"] == {
        "kind": "guide",
        "context": "Alpha is the setup part of the Cedar guide.",
    }
    assert alpha["product"] == "Cedar"
    assert chunks["title/section-b"].metadata["retrieval"] == {"kind": "guide"}
    for chunk in chunks.values():
        assert "sections" not in chunk.metadata
    assert "title/missing" in caplog.text


def test_sections_entry_applies_to_every_window_of_a_long_section():
    body = " ".join(f"word{i}" for i in range(700))
    text = (
        f"---\nsections:\n  long:\n    context: the long one\n---\n# Long\n\n{body}\n"
    )
    chunks = MarkdownChunker(target_words=300).chunk(text, "doc.md")
    assert len(chunks) > 1
    assert {c.metadata["context"] for c in chunks} == {"the long one"}


def test_sections_key_that_is_not_a_mapping_is_page_metadata():
    text = "---\nsections: 4\n---\n# Title\n\nBody text here.\n"
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert chunks[0].metadata["sections"] == 4


def test_page_without_sections_is_unchanged():
    plain = SECTIONED.split("sections:")[0] + "---\n" + SECTIONED.split("---\n", 2)[2]
    chunks = MarkdownChunker().chunk(plain, "doc.md")
    for chunk in chunks:
        assert chunk.metadata["retrieval"] == {"kind": "guide"}


def test_sections_lists_the_keys_a_curator_must_use():
    paths = [path for path, _, _ in MarkdownChunker().sections(SECTIONED)]
    assert paths == ["title", "title/section-a", "title/section-b"]


DEEP = """# A

alpha.

## B

beta.

### C

gamma.

#### D

delta is here.

##### E

epsilon is here.

#### F

phi is here.

## G

eta.
"""


def test_deeper_sections_are_merged_into_their_ancestor():
    chunks = MarkdownChunker().chunk(DEEP, "doc.md")
    by_path = {c.metadata["section_path"]: c.text for c in chunks}
    assert list(by_path) == ["a", "a/b", "a/b/c", "a/g"]
    assert by_path["a/b/c"] == (
        "gamma.\n\nD\n\ndelta is here.\n\nE\n\nepsilon is here.\n\nF\n\nphi is here."
    )
    assert [c.chunk_id for c in chunks] == [f"doc.md:{i}" for i in range(4)]


def test_ids_and_paths_are_unchanged_without_deep_headings():
    shallow = DEEP.split("#### D")[0] + "## G\n\neta.\n"
    chunks = MarkdownChunker().chunk(shallow, "doc.md")
    assert [(c.chunk_id, c.metadata["section_path"], c.text) for c in chunks] == [
        ("doc.md:0", "a", "alpha."),
        ("doc.md:1", "a/b", "beta."),
        ("doc.md:2", "a/b/c", "gamma."),
        ("doc.md:3", "a/g", "eta."),
    ]


def test_empty_parent_with_deep_children_is_kept():
    text = "# A\n\nalpha.\n\n### C\n\n#### D\n\ndelta is here.\n"
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert [(c.metadata["section_path"], c.text) for c in chunks] == [
        ("a", "alpha."),
        ("a/c", "D\n\ndelta is here."),
    ]
    assert chunks[1].title == "C"


def test_page_that_starts_below_max_depth_is_not_lost():
    text = "#### D\n\ndelta is here.\n\n##### E\n\nepsilon is here.\n"
    chunks = MarkdownChunker().chunk(text, "doc.md")
    assert [(c.metadata["section_path"], c.text) for c in chunks] == [
        ("d", "delta is here.\n\nE\n\nepsilon is here."),
    ]


def test_max_depth_bounds_the_merge():
    chunks = MarkdownChunker(max_depth=1).chunk(DEEP, "doc.md")
    assert len(chunks) == 1
    assert chunks[0].metadata["section_path"] == "a"
    for word in ("alpha", "beta", "gamma", "delta", "epsilon", "phi", "eta"):
        assert word in chunks[0].text


def test_sections_returns_the_merged_bodies():
    sections = MarkdownChunker().sections(DEEP)
    assert [path for path, _, _ in sections] == ["a", "a/b", "a/b/c", "a/g"]
    body = dict((path, body) for path, _, body in sections)["a/b/c"]
    assert body.index("delta") < body.index("epsilon") < body.index("phi")
    assert body.split("\n\n")[:2] == ["gamma.", "D"]


SIDEMATTER_FIXTURES = FIXTURES / "sidematter"


def _sidematter_chunks(caplog=None):
    chunker = MarkdownChunker()
    try:
        chunks = list(chunker.chunk_file(SIDEMATTER_FIXTURES / "cedar-runbook.md"))
    finally:
        chunker.end_indexing()
    return {c.metadata["section_path"]: c.metadata for c in chunks}


def test_sidematter_is_merged_into_the_metadata_of_the_page(caplog):
    metadata = _sidematter_chunks()
    rollback = metadata["cedar-runbook/rollback"]
    assert rollback["owner"] == "platform"
    assert rollback["retrieval"] == {
        "kind": "guide",
        "product": "Cedar",
        "context": "How to roll back a failed Cedar release, after the canary step.",
    }
    assert metadata["cedar-runbook/release"]["retrieval"]["product"] == "Cedar"
    assert "context" not in metadata["cedar-runbook/release"]["retrieval"]
    for entry in metadata.values():
        assert "sections" not in entry


def test_front_matter_wins_over_the_sidematter_with_a_warning(caplog):
    metadata = _sidematter_chunks()
    assert metadata["cedar-runbook/rollback"]["product"] == "Cedar"
    assert metadata["cedar-runbook/rollback"]["retrieval"]["kind"] == "guide"
    assert "product differs in the sidematter" in caplog.text
    assert "retrieval.kind differs in the sidematter" in caplog.text
    assert "cedar-runbook.md" in caplog.text


def test_sidematter_sections_that_match_no_section_are_reported(caplog):
    _sidematter_chunks()
    assert "cedar-runbook/missing" in caplog.text


def test_sidematter_sections_merge_key_by_key_with_front_matter_sections():
    text = (
        "---\nsections:\n  doc/a:\n    retrieval:\n      kind: guide\n---\n"
        "# Doc\n\n## A\n\nBody.\n"
    )
    side = {"sections": {"doc/a": {"retrieval": {"context": "From the sidematter."}}}}
    chunk = MarkdownChunker().chunk(text, "doc.md", sidematter=side)[0]
    assert chunk.metadata["retrieval"] == {
        "kind": "guide",
        "context": "From the sidematter.",
    }


def test_a_page_without_a_sidematter_file_is_unchanged(tmp_path):
    page = tmp_path / "a.md"
    page.write_text(SAMPLE)
    chunker = MarkdownChunker()
    try:
        from_file = [c.metadata for c in chunker.chunk_file(page)]
    finally:
        chunker.end_indexing()
    assert from_file == [c.metadata for c in MarkdownChunker().chunk(SAMPLE, str(page))]


def test_a_malformed_sidematter_is_ignored_with_a_warning(tmp_path, caplog):
    page = tmp_path / "a.md"
    page.write_text(SAMPLE)
    (tmp_path / "a.md.sidematter.yaml").write_text("- just\n- a list\n")
    chunker = MarkdownChunker()
    try:
        chunks = list(chunker.chunk_file(page))
    finally:
        chunker.end_indexing()
    assert chunks and "not a mapping" in caplog.text


def test_a_sidematter_without_a_document_is_reported_and_never_indexed(
    tmp_path, caplog
):
    (tmp_path / "a.md").write_text(SAMPLE)
    (tmp_path / "gone.md.sidematter.yaml").write_text("owner: x\n")
    chunker = resolve_chunker("composite")
    chunks = list(chunker.chunk_folder(tmp_path))
    assert {local_path(c.locator) for c in chunks} == {"a.md"}
    assert "gone.md.sidematter.yaml: sidematter has no document" in caplog.text
    assert not chunker.handles(tmp_path / "gone.md.sidematter.yaml")


FOOTNOTES = Path(__file__).parent.parent / "fixtures" / "markdown" / "footnotes.md"


def test_extract_footnotes_takes_continuations_and_skips_fences():
    from duckdb_vectors.chunkers.footnotes import extract_footnotes

    body = (
        "A call[^a] and[^b].\n\n"
        "~~~\n[^c] in code\n[^c]: not a definition\n~~~\n\n"
        "[^a]: First\n    second line.\n\n    Second paragraph[^b].\n"
        "[^b]: Bee.\n"
        "[^u]: Unused.\n"
        "After.\n"
    )
    kept, footnotes = extract_footnotes(body)
    assert footnotes.notes == {
        "a": "First second line. Second paragraph[^b].",
        "b": "Bee.",
    }
    assert "[^u]: Unused." in kept
    assert "[^c]: not a definition" in kept
    assert "[^a]:" not in kept and "After." in kept


def test_notes_trailer_follows_nested_calls_once_and_caps_words():
    from duckdb_vectors.chunkers.footnotes import Footnotes, notes_trailer

    footnotes = Footnotes(notes={"a": "one two three[^b]", "b": "bee", "h": "head"})
    trailer = notes_trailer("x[^a] y[^a] z[^missing]", "Title[^h]", footnotes, 2)
    assert trailer == "\n\nNotes:\n[^h]: head\n[^a]: one two\n[^b]: bee"
    assert notes_trailer("no call", "", footnotes, 2) == ""


def test_the_footnote_options_are_gone_and_name_their_replacement():
    with pytest.raises(TypeError):
        MarkdownChunker(footnotes="attach")  # type: ignore[call-arg]
    with pytest.raises(ValueError, match="suffix.fields"):
        resolve_chunker("markdown:footnotes=attach")
    with pytest.raises(ValueError, match="notes attribute"):
        resolve_chunker("markdown:note_words=40")
    with pytest.raises(ValueError, match="unknown composite chunker option"):
        resolve_chunker("composite:note_words=40")
    with pytest.raises(ValueError, match="unknown markdown chunker option"):
        resolve_chunker("markdown:colour=blue")
    with pytest.raises(ValueError, match="unknown composite chunker option"):
        resolve_chunker("composite:colour=blue")


def test_the_chunker_keeps_definitions_and_adds_no_trailer_nor_headings():
    chunks = MarkdownChunker().chunk(
        FOOTNOTES.read_text(encoding="utf-8"), "footnotes.md"
    )
    texts = "\n".join(chunk.text for chunk in chunks)
    assert "[^shared]: notealpha" in texts
    assert "[^head]: notedelta" in texts
    assert "Notes:" not in texts
    assert all("section" not in chunk.metadata for chunk in chunks)
    paths = {chunk.metadata["section_path"] for chunk in chunks}
    assert "footnote-edge-cases/notes" in paths


def test_the_outline_gives_the_breadcrumbs_of_every_section():
    text = "# A\n\nalpha.\n\n## B[^n]\n\nbeta.\n\n### C\n\ngamma.\n"
    outline = MarkdownChunker(max_depth=2).outline(text)
    assert [section.path for section in outline] == ["a", "a/bn"]
    assert outline[1].breadcrumbs == ["A", "B"]
    assert "C" in outline[1].body and "gamma." in outline[1].body
    assert MarkdownChunker(max_depth=2).sections(text)[1][0] == "a/bn"


def test_the_markdown_variant_sets_the_heading_depth():
    text = "# A\n\nalpha.\n\n## B\n\nbeta.\n\n### C\n\ngamma.\n\n#### D\n\ndelta.\n"
    shallow = resolve_chunker("markdown").chunk(text, "x")
    deep = resolve_chunker("markdown:max_depth=4").chunk(text, "x")
    assert len(deep) == len(shallow) + 1
    assert deep[-1].metadata["section_path"].endswith("/d")


TOPICS_PAGE = """---
topics: [Retrieval]
sections:
  guide/setup:
    topics: [Install, Retrieval]
---
# Guide

## Setup

Install the package.

## Usage

Call it.
"""


def test_page_topics_are_inherited_and_section_topics_add_to_them():
    chunks = MarkdownChunker().chunk(TOPICS_PAGE, "doc.md")
    by_path = {chunk.metadata["section_path"]: chunk for chunk in chunks}
    assert by_path["guide/setup"].metadata["topics"] == ["Retrieval", "Install"]
    assert by_path["guide/usage"].metadata["topics"] == ["Retrieval"]


def test_sidematter_section_topics_add_to_the_page_topics():
    text = "---\ntopics: Retrieval\n---\n# Guide\n\n## Setup\n\nInstall it.\n"
    side = {"sections": {"guide/setup": {"topics": ["Install"]}}}
    chunk = MarkdownChunker().chunk(text, "doc.md", sidematter=side)[0]
    assert chunk.metadata["topics"] == ["Retrieval", "Install"]


def test_a_topics_collision_keeps_the_native_value(caplog):
    text = "---\ntopics: [Retrieval]\n---\n# Guide\n\nBody.\n"
    chunk = MarkdownChunker().chunk(text, "doc.md", sidematter={"topics": ["Other"]})[0]
    assert chunk.metadata["topics"] == ["Retrieval"]
    assert "topics" in caplog.text


def test_a_page_without_topics_has_no_topics_key():
    chunk = MarkdownChunker().chunk("# Guide\n\nBody.\n", "doc.md")[0]
    assert "topics" not in chunk.metadata


def test_repository_walk_keeps_sources_and_counts_skips():
    chunker = resolve_chunker("composite")
    kept = chunker.files(REPOSITORY)
    names = sorted(path.relative_to(REPOSITORY).as_posix() for path in kept)
    assert names == [
        "Dockerfile",
        "README.md",
        "config/app.yaml",
        "matlab/analysis.m",
        "src/keep.py",
        "src/main.py",
        "src/util.rb",
    ]
    assert chunker.skipped == {
        "binary": 1,
        "gitignored": 3,
        "hidden": 2,
        "ignored": 1,
        "secret": 1,
        "too_large": 1,
    }
    named = {item.path: item for item in chunker.skipped_files}
    # A file left out for its dot, such as a .gitignore, is counted, not named.
    assert len(named) == sum(chunker.skipped.values()) - 2
    huge = named["assets/huge.txt"]
    assert huge.reason == "too_large"
    assert huge.size == (REPOSITORY / "assets/huge.txt").stat().st_size
    assert named["assets/image.txt"].reason == "binary"


def test_skipped_files_are_bounded_but_the_counts_are_not(tmp_path):
    for index in range(MAX_REPORTED_SKIPS + 5):
        (tmp_path / f"note{index}.txt").write_bytes(b"text\x00more")
    chunker = TextChunker()
    assert chunker.files(tmp_path) == []
    assert chunker.skipped == {"binary": MAX_REPORTED_SKIPS + 5}
    assert len(chunker.skipped_files) == MAX_REPORTED_SKIPS
    assert chunker.skipped_files[0].path == "note0.txt"
    assert chunker.skipped_files[0].reason == "binary"


def test_repository_walk_skips_vendored_generated_and_lock_paths(tmp_path):
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text("x = 1\n")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "app.js").write_text("x = 1\n")
    (tmp_path / "package-lock.json").write_text("{}")
    (tmp_path / "uv.lock").write_text("")
    (tmp_path / "src.py").write_text("x = 1\n")
    chunker = resolve_chunker("composite")
    chunker.configure(
        WalkRules(text_extensions=frozenset({".py", ".js", ".json", ".lock"}))
    )
    kept = chunker.files(tmp_path)
    assert [path.name for path in kept] == ["src.py"]
    assert chunker.skipped == {"ignored": 4}


class _BrokenChunker(FilesystemChunker):
    """A text chunker that fails on one file, to test the walk's resilience."""

    mimetypes = frozenset({"text/plain"})

    def chunk_file(self, path):
        if path.name == "bad.txt":
            raise ValueError("corrupt file")
        yield Chunk(chunk_id=f"{path.name}:0", text="ok", locator=path.name)


def test_one_unreadable_file_does_not_abort_the_walk(tmp_path):
    (tmp_path / "bad.txt").write_text("x")
    (tmp_path / "good.txt").write_text("ok")
    chunker = _BrokenChunker()
    chunks = list(chunker.chunk_folder(tmp_path))
    assert [local_path(chunk.locator) for chunk in chunks] == ["good.txt"]
    assert chunker.skipped == {"unreadable": 1}


def test_a_secret_is_never_indexed_even_when_included(tmp_path, caplog):
    (tmp_path / ".env").write_text("API_KEY=fake\n")
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "server.pem").write_text("fake\n")
    chunker = resolve_chunker("composite")
    chunker.configure(
        WalkRules(
            text_extensions=frozenset({".pem"}),
            text_filenames=frozenset({".env"}),
            include=(".env", "keys/server.pem"),
        )
    )
    assert chunker.files(tmp_path) == []
    assert chunker.skipped == {"secret": 2}
    assert ".env" in caplog.text and "secret" in caplog.text


class RecordingChunker(TextChunker):
    """TextChunker that records hooks, threads and concurrency, with a delay."""

    def __init__(self, safe=True, fail=None, delay=0.01):
        super().__init__()
        self.parallel_safe = safe
        self.fail = fail
        self.delay = delay
        self.hooks = []
        self.active = 0
        self.peak = 0
        self.lock = threading.Lock()

    def _hook(self, name, path):
        self.hooks.append((name, path.name, threading.current_thread().name))

    def begin_folder(self, path):
        self._hook("begin_folder", path)

    def end_folder(self, path):
        self._hook("end_folder", path)

    def begin_file(self, path):
        self._hook("begin_file", path)

    def end_file(self, path):
        self._hook("end_file", path)

    def chunk_file(self, path):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.delay)
            if self.fail is not None and path.name == self.fail:
                raise OSError("boom")
            yield from super().chunk_file(path)
        finally:
            with self.lock:
                self.active -= 1


def _write_pages(folder, count):
    for number in range(count):
        (folder / f"page-{number}.txt").write_text(
            f"# Page {number}\n\n" + ("word " * 60), encoding="utf-8"
        )


def test_pipeline_matches_the_serial_chunks(tmp_path):
    _write_pages(tmp_path, 5)
    serial = [
        (chunk.chunk_id, chunk.text)
        for chunk in TextChunker().chunk_folder(tmp_path, workers=1)
    ]
    overlap = [
        (chunk.chunk_id, chunk.text)
        for chunk in TextChunker().chunk_folder(tmp_path, workers=4)
    ]
    assert overlap == serial


def test_pipeline_bounds_the_files_in_flight(tmp_path):
    _write_pages(tmp_path, 8)
    chunker = RecordingChunker(delay=0.02)
    list(chunker.chunk_folder(tmp_path, workers=3))
    assert 1 < chunker.peak <= 3


def test_unsafe_chunker_runs_serially(tmp_path):
    _write_pages(tmp_path, 5)
    chunker = RecordingChunker(safe=False)
    list(chunker.chunk_folder(tmp_path, workers=4))
    assert chunker.peak == 1


def test_hooks_run_on_the_main_thread_in_order(tmp_path):
    _write_pages(tmp_path, 3)
    chunker = RecordingChunker()
    list(chunker.chunk_folder(tmp_path, workers=4))
    main = threading.main_thread().name
    assert all(thread == main for _, _, thread in chunker.hooks)
    names = [(hook, name) for hook, name, _ in chunker.hooks]
    assert names[0] == ("begin_folder", tmp_path.name)
    assert names[-1] == ("end_folder", tmp_path.name)
    for number in range(3):
        begin = names.index(("begin_file", f"page-{number}.txt"))
        end = names.index(("end_file", f"page-{number}.txt"))
        assert begin < end


def test_worker_error_is_counted_unreadable(tmp_path):
    _write_pages(tmp_path, 4)
    chunker = RecordingChunker(fail="page-1.txt")
    chunks = list(chunker.chunk_folder(tmp_path, workers=4))
    assert chunker.skipped["unreadable"] == 1
    sources = {local_path(chunk.locator) for chunk in chunks}
    assert "page-1.txt" not in sources
    assert len(sources) == 3


def test_markdown_files_are_chunked_in_parallel(tmp_path, monkeypatch):
    for number in range(8):
        (tmp_path / f"page-{number}.md").write_text(
            f"# Page {number}\n\n" + ("word " * 60), encoding="utf-8"
        )
    threads = set()
    original = MarkdownChunker._query

    def recording(self, path):
        threads.add(threading.current_thread().name)
        time.sleep(0.01)
        return original(self, path)

    monkeypatch.setattr(MarkdownChunker, "_query", recording)
    serial_chunker = MarkdownChunker()
    serial = [
        (chunk.chunk_id, chunk.text)
        for chunk in serial_chunker.chunk_folder(tmp_path, workers=1)
    ]
    serial_chunker.end_indexing()
    threads.clear()
    overlap_chunker = MarkdownChunker()
    overlap = [
        (chunk.chunk_id, chunk.text)
        for chunk in overlap_chunker.chunk_folder(tmp_path, workers=4)
    ]
    overlap_chunker.end_indexing()
    assert overlap == serial
    assert len(threads) > 1


def _of_file(folder, text, name="note.md"):
    """The chunks of a page, read from a file as the walk does."""
    page = folder / name
    page.write_text(text, encoding="utf-8", newline="")
    chunker = MarkdownChunker()
    try:
        return list(chunker.chunk_file(page))
    finally:
        chunker.end_indexing()


def test_a_page_without_heading_is_indexed():
    chunks = MarkdownChunker().chunk("Call the desk.\n\nAsk for Ann.\n", "a/note.md")
    assert [(c.chunk_id, c.position, c.title, c.text) for c in chunks] == [
        ("a/note.md:0", 0, "note", "Call the desk.\n\nAsk for Ann.")
    ]
    assert chunks[0].metadata["section_path"] == ""


def test_text_before_the_first_heading_keeps_the_ids_of_the_sections():
    chunks = MarkdownChunker().chunk("Read this first.\n\n" + SAMPLE, "doc.md")
    before = MarkdownChunker().chunk(SAMPLE, "doc.md")
    assert (chunks[0].chunk_id, chunks[0].position) == ("doc.md:-1", -1)
    assert chunks[0].text == "Read this first."
    assert chunks[1:] == before


@pytest.mark.parametrize(
    ("head", "title"),
    [
        ("---\ntitle: Desk\n---\n", "Desk"),
        ("---\nowner: ann\n---\n", "note"),
        ("", "note"),
    ],
)
def test_text_before_the_first_heading_has_the_title_of_the_document(head, title):
    chunks = MarkdownChunker().chunk(f"{head}Lead.\n\n## Hours\n\nNine.\n", "note.md")
    assert [(c.title, c.text) for c in chunks] == [(title, "Lead."), ("Hours", "Nine.")]


def test_long_text_before_the_first_heading_is_windowed_in_reading_order():
    words = [f"w{n}" for n in range(25)]
    chunks = MarkdownChunker(target_words=10).chunk(
        " ".join(words) + "\n\n# A\n\nalpha.\n", "doc.md"
    )
    assert [c.position for c in chunks] == [-3, -2, -1, 0]
    assert " ".join(c.text for c in chunks[:3]).split() == words
    assert len({c.chunk_id for c in chunks}) == 4


@pytest.mark.parametrize("end", ["\n", "\r\n"])
@pytest.mark.parametrize(
    "text",
    [
        "Lead.\n\n# A\n\nalpha.\n",
        "---\nowner: ann\n---\n\nLead.\n\n# A\n\nalpha.\n",
        "---\nowner: ann\n---\nLead.\n\nA\n===\n\nalpha.\n",
        "```\n# code\n```\n\nLead.\n\n# A\n\nalpha.\n",
        "---\nowner: [\n---\n\n\nLead.\n\n# A\n\nalpha.\n",
        "---\nowner: [\n---\nLead.\n\n# A\n\nalpha.\n",
        "---\nowner: [\n...\nLead.\n\n# A\n\nalpha.\n",
        "---\nJust text between rules.\n---\n\nLead.\n\n# A\n\nalpha.\n",
        "---\n---\nLead.\n\n# A\n\nalpha.\n",
        "---\n\n---\n\nLead.\n\n# A\n\nalpha.\n",
        "---\nnever closed\n\nLead.\n\n# A\n\nalpha.\n",
    ],
)
def test_the_text_before_the_first_heading_stops_at_the_heading(tmp_path, text, end):
    text = text.replace("\n", end)
    chunks = _of_file(tmp_path, text)
    assert [c.position for c in chunks] == [-1, 0]
    assert chunks[0].text.endswith("Lead.")
    assert (chunks[1].title, chunks[1].text) == ("A", "alpha.")
    from_text = MarkdownChunker().chunk(text, str(tmp_path / "note.md"))
    assert [c.model_dump() for c in from_text] == [c.model_dump() for c in chunks]


def test_the_text_of_a_malformed_front_matter_is_not_lost():
    text = "---\nowner: [ann\n---\n\nLead.\n\n# A\n\nalpha.\n"
    chunks = MarkdownChunker().chunk(text, "note.md")
    assert chunks[0].text == "owner: [ann\n\nLead."


@pytest.mark.parametrize(
    "lead", ["<!-- a comment -->\n\n", "[toc]: http://x\n\n", "\n\n"]
)
def test_nothing_is_added_when_no_text_precedes_the_first_heading(lead):
    chunks = MarkdownChunker().chunk(lead + SAMPLE, "doc.md")
    assert chunks == MarkdownChunker().chunk(SAMPLE, "doc.md")


def test_the_outline_names_the_text_before_the_first_heading_with_an_empty_path():
    outline = MarkdownChunker().outline("Lead.\n\n# A\n\nalpha.\n")
    assert [(s.path, s.title, s.body, s.breadcrumbs) for s in outline] == [
        ("", "", "Lead.", []),
        ("a", "A", "alpha.", ["A"]),
    ]


def test_an_impossible_date_in_the_front_matter_is_ignored_with_a_warning(
    tmp_path, caplog
):
    text = "---\ntitle: Report\ndate: 2026-13-45\n---\n\nLead.\n\n# A\n\nalpha.\n"
    chunks = _of_file(tmp_path, text)
    assert "note.md: front matter does not parse and is ignored" in caplog.text
    assert [c.text.splitlines()[-1] for c in chunks] == ["Lead.", "alpha."]
    assert all("date" not in c.metadata for c in chunks)
    caplog.clear()
    assert len(MarkdownChunker().chunk(text, "note.md")) == 2
    assert "note.md: front matter does not parse and is ignored" in caplog.text


def test_the_walk_loses_no_page_without_heading_or_with_an_impossible_date(tmp_path):
    (tmp_path / "plain.md").write_text("Only text.\n")
    (tmp_path / "dated.md").write_text("---\ndate: 2026-13-45\n---\n# A\n\nalpha.\n")
    (tmp_path / "side.md").write_text("# B\n\nbeta.\n")
    (tmp_path / "side.md.sidematter.yaml").write_text("date: 2026-13-45\n")
    chunker = resolve_chunker("composite")
    chunks = list(chunker.chunk_folder(tmp_path))
    assert {c.locator for c in chunks} == {
        "file://plain.md",
        "file://dated.md",
        "file://side.md",
    }
    assert chunker.skipped == {}


def test_the_line_ends_of_a_text_reach_the_parser_unchanged_on_windows(monkeypatch):
    text = "---\r\nowner: [\r\n---\r\nLead.\r\n\r\n# A\r\n\r\nalpha.\r\n"
    expected = MarkdownChunker().chunk(text, "note.md")

    def windows_open(file, mode, encoding, newline=None):
        """``open`` as on Windows, where a text file ends its lines with CRLF."""
        newline = "\r\n" if newline is None else newline
        return open(file, mode, encoding=encoding, newline=newline)

    monkeypatch.setattr(
        "duckdb_vectors.chunkers.markdown.open", windows_open, raising=False
    )
    assert MarkdownChunker().chunk(text, "note.md") == expected
