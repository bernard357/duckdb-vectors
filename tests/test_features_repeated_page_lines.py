"""Steps of the repeated page line scenarios in ``features/`` (issue #116)."""

import shutil
from pathlib import Path
from unittest import mock

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.annotation.documents import pdf_page_texts
from duckdb_vectors.chunkers.page_lines import drop_repeated_lines
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.cli import app
from duckdb_vectors.config import resolve_setting
from duckdb_vectors.store import VectorStore

ROOT = Path(__file__).resolve().parent.parent
VARIABLE = "DUCKDB_VECTORS_DROP_REPEATED_LINES"
WORDS = "alpha bravo charlie delta echo foxtrot golf hotel india juliet".split()
runner = CliRunner()

scenarios(str(ROOT / "features" / "repeated-page-lines-are-left-out.feature"))


@pytest.fixture
def world(tmp_path):
    return {"tmp": tmp_path, "env": {}}


def _body(page: int) -> str:
    word = WORDS[page % len(WORDS)]
    return f"Page {page} talks about {word}.\nThe {word} part goes on."


# Page texts


@given(parsers.parse('{count:d} pages that end with "{line}"'))
def pages_with_a_footer(world: dict, count: int, line: str) -> None:
    world["pages"] = {
        n: f"{_body(n)}\n{line.replace(' N', f' {n}')}" for n in range(1, count + 1)
    }


@given(
    parsers.parse(
        '{count:d} pages headed "{odd}" on odd pages and "{even}" on even pages'
    )
)
def pages_with_two_headers(world: dict, count: int, odd: str, even: str) -> None:
    world["pages"] = {
        n: f"{odd if n % 2 else even}\n{_body(n)}" for n in range(1, count + 1)
    }


@given(parsers.parse('{count:d} pages headed "{line}"'))
def pages_with_a_header(world: dict, count: int, line: str) -> None:
    world["pages"] = {n: f"{line}\n{_body(n)}" for n in range(1, count + 1)}


@given(parsers.parse('the first page is headed "{line}"'))
def a_first_page_header(world: dict, line: str) -> None:
    world["pages"][1] = f"{line}\n{world['pages'][1]}"


@when("the pages are read")
def read_the_pages(world: dict) -> None:
    world["cleaned"], _ = drop_repeated_lines(world["pages"])


@then(parsers.parse('no page holds "{text}"'))
def no_page_holds(world: dict, text: str) -> None:
    assert all(text not in page for page in world["cleaned"].values())


@then("the pages are unchanged")
def pages_unchanged(world: dict) -> None:
    assert world["cleaned"] == world["pages"]


@then(parsers.parse('the first page holds "{text}"'))
def first_page_holds(world: dict, text: str) -> None:
    assert text in world["cleaned"][1]


# Indexing a real document


@given(parsers.parse('the PDF "{path}"'))
def the_pdf(world: dict, path: str) -> None:
    docs = world["tmp"] / "docs"
    docs.mkdir(exist_ok=True)
    world["pdf"] = Path(shutil.copy(ROOT / path, docs))
    world["manifest"] = _manifest(world, "")


def _manifest(world: dict, chunking: str) -> Path:
    path = world["tmp"] / ".duckdb-vectors.yaml"
    path.write_text(
        f"version: 1\npages: docs\ndatabase: kb.duckdb\n"
        f"embeddings: local:hashing\n{chunking}"
    )
    return path


@given(parsers.re(r'the manifest sets drop_repeated_lines to "(?P<value>[^"]*)"'))
def manifest_sets(world: dict, value: str) -> None:
    _manifest(world, f"chunking:\n  drop_repeated_lines: {value}\n")


@given(
    parsers.re(
        r"the environment sets DUCKDB_VECTORS_DROP_REPEATED_LINES "
        r'to "(?P<value>[^"]*)"'
    )
)
def environment_sets(world: dict, value: str) -> None:
    if value:
        world["env"][VARIABLE] = value


def _index(world: dict, flags: list[str]) -> None:
    args = ["--manifest", str(world["manifest"]), "index", *flags]
    done = runner.invoke(app, args, env=world["env"])
    assert done.exit_code == 0, done.output
    store = VectorStore(db_path=str(world["tmp"] / "kb.duckdb"), backend="hashing")
    try:
        world["chunks"] = store.list_vectors()
    finally:
        store.close()


@when("it is indexed with no option")
def indexed_plain(world: dict) -> None:
    _index(world, [])


@when(parsers.re(r'it is indexed with "(?P<flag>[^"]*)"'))
def indexed_with(world: dict, flag: str) -> None:
    _index(world, [flag] if flag else [])


@then(parsers.parse('{count:d} chunks hold "{text}"'))
def chunks_hold(world: dict, count: int, text: str) -> None:
    assert sum(text in chunk.text for chunk in world["chunks"]) == count


@then("annotate reads the pages that index reads")
def annotate_reads_as_index(world: dict) -> None:
    words = {n: " ".join(t.split()) for n, t in pdf_page_texts(world["pdf"]).items()}
    pages = {chunk.metadata["page"] for chunk in world["chunks"]}
    assert pages == {n for n, text in words.items() if text}
    for chunk in world["chunks"]:
        assert " ".join(chunk.text.split()) in words[chunk.metadata["page"]]


# Settings and specs


@when("the setting is resolved")
def resolve(world: dict) -> None:
    with mock.patch.dict("os.environ", world["env"], clear=True):
        try:
            resolve_setting("drop_repeated_lines")
        except ValueError as error:
            world["error"] = str(error)


@then(parsers.parse('it fails and names "{name}"'))
def fails_naming(world: dict, name: str) -> None:
    assert name in world.get("error", "")


@when(parsers.parse('the chunker spec "{spec}" is resolved'))
def resolve_spec(world: dict, spec: str) -> None:
    composite = resolve_chunker(spec)
    world["members"] = {type(m).__name__: m for m in composite._chunkers}


@then("the pdf chunker keeps the repeated lines")
def pdf_keeps(world: dict) -> None:
    pdf = world["members"]["PdfChunker"]
    assert isinstance(pdf, PdfChunker) and pdf.drop_repeated_lines is False


@then(parsers.parse("the markdown chunker opens sections down to level {depth:d}"))
def markdown_depth(world: dict, depth: int) -> None:
    assert world["members"]["MarkdownChunker"]._max_depth == depth
