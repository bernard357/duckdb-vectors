"""Reading a whole document by reference, with line numbers and truncation."""

import asyncio
import json
import os
import re
import time

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from typer.testing import CliRunner

from duckdb_vectors import fragments
from duckdb_vectors.cli import app
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.manifest import Manifest
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore

runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})

INTRO = "# Intro\nalpha line\nbeta line\ngamma line\ndelta line\n"
BILLING = "# Billing\nInvoices are monthly.\n"


@pytest.fixture
def pages(tmp_path):
    """A pages folder holding two documents on disk."""
    folder = tmp_path / "pages"
    (folder / "guide").mkdir(parents=True)
    (folder / "faq").mkdir()
    (folder / "guide" / "intro.md").write_text(INTRO)
    (folder / "faq" / "billing.md").write_text(BILLING)
    return folder


@pytest.fixture
def db(tmp_path, pages):
    """An indexed database whose chunks line up with the files on disk."""
    path = str(tmp_path / "get.duckdb")
    store = VectorStore(
        settings=Settings(
            db_path=path,
            backend="hashing",
            get_max_bytes=64 * 1024,
        )
    )
    store.put_vectors(
        [
            Chunk(
                chunk_id="guide/intro.md:0",
                text="# Intro\nalpha line",
                locator="file://guide/intro.md",
                position=0,
            ),
            Chunk(
                chunk_id="guide/intro.md:1",
                text="beta line\ngamma line",
                locator="file://guide/intro.md",
                position=1,
            ),
            Chunk(
                chunk_id="guide/intro.md:2",
                text="delta line",
                locator="file://guide/intro.md",
                position=2,
            ),
            Chunk(
                chunk_id="faq/billing.md:0",
                text="# Billing\nInvoices are monthly.",
                locator="file://faq/billing.md",
                position=0,
            ),
        ]
    )
    store.close()
    return path


@pytest.fixture
def store(db, pages):
    opened = VectorStore(
        settings=Settings(
            db_path=db,
            backend="hashing",
            manifest=Manifest(pages=str(pages)),
        )
    )
    yield opened
    opened.close()


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_a_source_path_returns_the_document(store):
    document = store.get_document("guide/intro.md")
    assert document.locator == "file://guide/intro.md"
    assert document.slug == "guide-intro"
    assert document.fragment == "guide-intro#1"
    assert document.reassembled is False
    assert document.total_lines == 5
    assert document.lines_returned == 5
    assert document.truncated is False
    assert "beta line" in document.text


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_a_slug_returns_the_document(store):
    document = store.get_document("guide-intro")
    assert document.locator == "file://guide/intro.md"


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_a_fragment_starts_at_its_chunk(store):
    document = store.get_document("guide-intro#2", line_numbers=False)
    assert document.fragment == "guide-intro#2"
    assert document.text.splitlines()[0] == "beta line"
    assert document.lines_returned == 3


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_a_chunk_id_and_its_fragment_address_the_same_chunk(store):
    by_fragment = store.get_document("guide-intro#2")
    by_id = store.get_document("guide/intro.md:1")
    assert by_id.text == by_fragment.text


def test_a_pdf_chunk_id_resolves(store):
    store.put_vectors(
        [
            Chunk(
                chunk_id="manual.pdf#p2:4",
                text="page two",
                locator="file://manual.pdf",
                position=0,
            )
        ]
    )
    document = store.get_document("manual.pdf#p2:4")
    assert document.locator == "file://manual.pdf"
    assert "page two" in document.text


def test_an_ambiguous_reference_lists_the_candidates(store):
    store.put_vectors(
        [
            Chunk(
                chunk_id="guide-intro#2:0",
                text="x",
                locator="file://guide-intro#2",
                position=0,
            )
        ]
    )
    with pytest.raises(fragments.ReferenceError) as info:
        store.get_document("guide-intro#2")
    assert "guide-intro#2" in str(info.value)
    assert "guide/intro.md" in str(info.value)


def test_an_unknown_reference_suggests_the_nearest_slug(store):
    with pytest.raises(fragments.ReferenceError) as info:
        store.get_document("guide-intr")
    assert "guide-intro" in str(info.value)


def test_max_lines_truncates_at_a_line_boundary(store):
    document = store.get_document("guide/intro.md", max_lines=2)
    assert document.truncated is True
    assert document.truncation_reason == "max_lines"
    assert document.lines_returned == 2
    assert document.next_from_line == 3


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_max_bytes_truncates_at_a_line_boundary(store):
    first_line = len(b"# Intro") + 1
    document = store.get_document("guide/intro.md", max_bytes=first_line + 1)
    assert document.truncated is True
    assert document.truncation_reason == "max_bytes"
    assert document.lines_returned == 1


def test_max_bytes_never_splits_a_character(store):
    document = store.get_document("guide/intro.md", max_bytes=5)
    assert document.truncated is True
    assert document.lines_returned == 1
    assert document.text.strip().split("  ", 1)[1] == "# Int"


def test_the_hard_cap_clamps_a_large_request(db):
    capped = VectorStore(
        settings=Settings(db_path=db, backend="hashing", get_hard_max_bytes=20)
    )
    try:
        document = capped.get_document("guide/intro.md", max_bytes=10**9)
    finally:
        capped.close()
    assert document.truncated is True
    assert document.truncation_reason == "max_bytes"


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_line_numbers_can_be_disabled(store):
    numbered = store.get_document("guide/intro.md", max_lines=1)
    plain = store.get_document("guide/intro.md", max_lines=1, line_numbers=False)
    assert numbered.text == f"     1  {plain.text}"


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_from_line_starts_later(store):
    full = store.get_document("guide/intro.md", line_numbers=False)
    document = store.get_document("guide/intro.md", from_line=3, line_numbers=False)
    assert document.text.splitlines()[0] == full.text.splitlines()[2]


def test_the_fragment_follows_from_line(store):
    document = store.get_document("guide/intro.md", from_line=5)
    assert document.fragment == "guide-intro#3"


def test_a_crlf_source_is_located(store, pages):
    (pages / "guide" / "intro.md").write_bytes(INTRO.replace("\n", "\r\n").encode())
    document = store.get_document("guide/intro.md", from_line=5)
    assert document.fragment == "guide-intro#3"


def test_from_line_beyond_the_end_is_empty(store):
    document = store.get_document("guide/intro.md", from_line=999)
    assert document.text == ""
    assert document.lines_returned == 0
    assert document.truncated is False


@pytest.mark.parametrize(
    "kwargs", [{"from_line": 0}, {"max_lines": 0}, {"max_bytes": 0}]
)
def test_invalid_arguments_are_refused(store, kwargs):
    with pytest.raises(ValueError):
        store.get_document("guide/intro.md", **kwargs)


def test_an_empty_document(store):
    store.put_vectors(
        [Chunk(chunk_id="empty.md:0", text="", locator="file://empty.md", position=0)]
    )
    document = store.get_document("empty.md")
    assert document.text == ""
    assert document.total_lines == 0
    assert document.lines_returned == 0


def test_invalid_utf8_is_replaced(store, pages):
    path = pages / "guide" / "intro.md"
    path.write_bytes(b"# Intro\ncaf\xe9\n")
    document = store.get_document("guide/intro.md")
    assert "\ufffd" in document.text


def test_a_binary_source_is_refused(store, pages):
    (pages / "guide" / "intro.md").write_bytes(b"# Intro\n\x00\x01binary")
    with pytest.raises(fragments.ReferenceError):
        store.get_document("guide/intro.md")


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_a_newer_source_is_reported_stale(store, pages):
    path = pages / "guide" / "intro.md"
    future = time.time() + 10
    os.utime(path, (future, future))
    assert store.get_document("guide/intro.md").stale is True


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
def test_a_missing_source_is_reassembled(store, pages):
    (pages / "guide" / "intro.md").unlink()
    document = store.get_document("guide/intro.md")
    assert document.reassembled is True
    assert "beta line" in document.text


def test_read_document_returns_structured_content(db, pages):
    server = build_server(
        Settings(db_path=db, backend="hashing", manifest=Manifest(pages=str(pages)))
    )
    result = asyncio.run(
        server.call_tool(
            "read_document", {"reference": "guide/intro.md", "max_lines": 2}
        )
    )
    payload = result.structured_content
    assert payload["locator"] == "file://guide/intro.md"
    assert payload["lines_returned"] == 2
    assert payload["truncated"] is True


@pytest.mark.requirement("170-mcp-data-surface", "FR-021")
@pytest.mark.parametrize(
    "arguments",
    [
        {"reference": "file://guide/intro.md"},
        {"reference": "guide/intro.md", "max_lines": 2},
        {"reference": "guide-intro#2"},
        {"reference": "guide/intro.md:1", "line_numbers": False},
        {"reference": "guide-intro", "from_line": 3, "max_bytes": 12},
        {"reference": "guide-intro", "from_line": 99},
        {"reference": "guide-intro", "from_line": 0},
        {"reference": "guide-intro#99"},
        {"reference": "guide-intra"},
        {"reference": ""},
    ],
)
def test_read_document_answers_as_the_store(db, pages, arguments):
    """The tool adds nothing to the Python API: same text, same errors."""
    settings = Settings(
        db_path=db, backend="hashing", manifest=Manifest(pages=str(pages))
    )
    server = build_server(settings)
    options = {name: value for name, value in arguments.items() if name != "reference"}
    try:
        with VectorStore(settings=settings) as store:
            document = store.get_document(arguments["reference"], **options)
    except ValueError as error:
        message = "pass a reference" if not arguments["reference"] else str(error)
        with pytest.raises(ToolError, match=re.escape(message)):
            asyncio.run(server.call_tool("read_document", arguments))
        return
    result = asyncio.run(server.call_tool("read_document", arguments))
    assert result.structured_content == document.model_dump()


def test_the_cli_get_prints_text_by_default(db):
    result = runner.invoke(
        app, ["get", "guide/intro.md", "--db", db, "--backend", "hashing"]
    )
    assert result.exit_code == 0, result.output
    assert result.output.startswith("     1  # Intro")


def test_the_cli_get_can_emit_json(db):
    result = runner.invoke(
        app,
        [
            "get",
            "guide/intro.md",
            "--db",
            db,
            "--backend",
            "hashing",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["locator"] == "file://guide/intro.md"
    assert payload["total_lines"] == 5


MARKED_UP = """\
---
title: Retry policy
description: How the client retries a request.
---
# Retry policy

How the client retries a request, wrapped
over two lines.

## When does it retry?

The [client](https://example.com/a/very/long/link) retries **three** times, as
the [settings](settings.md#retries) say.

```python
client = Client(retries=3)
```

## When does it stop?

- after a `400` status
- after the [deadline](deadline.md)

## See also

The [client](https://example.com/a/very/long/link) page.
"""


def test_reading_starts_at_the_passage_of_a_marked_up_page(tmp_path):
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "retry.md").write_text(MARKED_UP)
    settings = Settings(
        db_path=str(tmp_path / "kb.duckdb"),
        backend="hashing",
        manifest=Manifest(pages=str(folder)),
    )
    first_lines = {
        "Retry policy": "How the client retries a request, wrapped",
        "When does it retry?": "The [client](https://example.com/a/very/long/link)",
        "When does it stop?": "- after a `400` status",
        "See also": "The [client](https://example.com/a/very/long/link) page.",
    }
    with VectorStore(settings=settings) as opened:
        index_folder(opened, str(folder))
        chunks = opened.chunks_of_locator("file://retry.md")
        assert [chunk.title for chunk in chunks] == list(first_lines)
        for chunk in chunks[1:]:
            document = opened.get_document(chunk.chunk_id, line_numbers=False)
            assert document.text.startswith(first_lines[chunk.title])
            line = MARKED_UP.splitlines().index(document.text.splitlines()[0]) + 1
            by_line = opened.get_document("retry", from_line=line)
            assert by_line.fragment == document.fragment
