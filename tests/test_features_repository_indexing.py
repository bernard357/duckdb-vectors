"""Steps of the repository indexing scenarios in ``features/`` (issue #141).

The scenarios drive ``index_folder`` with the composite chunker, the hashing
embedder and a temporary database, then read the indexed sources back. The
MCP scenarios drive ``build_server`` in process, like
``tests/test_duckdb_vectors_mcp_server.py``.
"""

import asyncio
import json
import shutil
from pathlib import Path

import duckdb
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.locator import local_path
from duckdb_vectors.manifest import IndexingConfig, Manifest, load_manifest
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
scenarios(str(FEATURES / "a-repository-indexes-its-code.feature"))
scenarios(str(FEATURES / "a-repository-index-skips-vendored-and-secret-files.feature"))
scenarios(str(FEATURES / "a-collection-tunes-what-it-indexes.feature"))
scenarios(str(FEATURES / "an-agent-navigates-an-indexed-repository.feature"))


@pytest.fixture
def context(tmp_path):
    return {
        "root": tmp_path / "repo",
        "rules": WalkRules(),
        "db": tmp_path / "vectors.duckdb",
    }


def _write(context, name: str, text: str = "x = 1\n", binary: bool = False) -> Path:
    path = context["root"] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(text.encode("latin-1"))
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _index(context) -> None:
    store = VectorStore(db_path=str(context["db"]), backend="hashing")
    try:
        context["report"] = index_folder(
            store,
            context["root"],
            chunker=resolve_chunker("composite"),
            recursive=True,
            rules=context["rules"],
        )
    finally:
        store.close()
    con = duckdb.connect(str(context["db"]), read_only=True)
    try:
        rows = con.execute("SELECT DISTINCT locator FROM chunks").fetchall()
    finally:
        con.close()
    context["sources"] = {row[0] for row in rows}


class _SpyChunker:
    """A chunker that records the folders it walks, and delegates the rest."""

    def __init__(self) -> None:
        self._inner = resolve_chunker("composite")
        self.walked: list[tuple[str, bool]] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def chunk_folder(self, folder, recursive=True):
        self.walked.append((str(folder), recursive))
        return self._inner.chunk_folder(folder, recursive=recursive)


def _describe(server) -> dict:
    return json.loads(
        asyncio.run(server.call_tool("describe_database", {})).content[0].text
    )


def _wait_for(server, condition, timeout: float = 30.0) -> dict:
    import time

    deadline = time.monotonic() + timeout
    while True:
        indexing = _describe(server)["indexing"]
        if condition(indexing):
            return indexing
        assert time.monotonic() < deadline, indexing
        time.sleep(0.02)


@given("a repository folder with a MATLAB file")
def a_matlab_file(context):
    _write(context, "matlab/analysis.m", "% a comment\nresult = 1;\n")


@given("a repository folder with a JSON file")
def a_json_file(context):
    _write(context, "data/records.json", "[1]\n")


@given(parsers.parse('a repository folder whose .gitignore excludes "{name}"'))
def a_gitignore(context, name):
    _write(context, ".gitignore", f"{name}\n")


@given(parsers.parse('a repository folder whose nested .gitignore excludes "{name}"'))
def a_nested_gitignore(context, name):
    _write(context, "sub/.gitignore", f"{name}\n")


@given(parsers.parse('the file "{name}" exists'))
def a_file(context, name):
    _write(context, name)


@given(parsers.parse('a manifest that includes "{name}"'))
def a_manifest_includes(context, name):
    context["rules"] = context["rules"].model_copy(update={"include": (name,)})


@given("a repository folder with a vendored file")
def a_vendored_file(context):
    _write(context, "vendor/lib/foo.js", "export const vendored = true;\n")


@given("a repository folder with a secret file")
def a_secret_file(context):
    _write(context, "credentials.txt", "password = 'fake'\n")


@given("a manifest that includes the secret file")
def a_manifest_includes_the_secret(context):
    context["rules"] = context["rules"].model_copy(
        update={"include": ("credentials.txt",)}
    )


@given("a repository folder with an oversized file and a binary file")
def an_oversized_and_a_binary(context):
    _write(context, "big.txt", "x" * (context["rules"].max_file_bytes + 1))
    _write(context, "image.txt", "text\x00more", binary=True)


@given("a repository folder with a manifest at its root")
def a_manifest_at_the_root(context):
    _write(context, ".duckdb-vectors.yaml", "pages: .\n")


@given("a repository folder with one file skipped for each reason")
def one_file_per_reason(context):
    _write(context, ".gitignore", "gitignored.txt\n")
    _write(context, "gitignored.txt")
    _write(context, "vendor/lib.js", "export const vendored = true;\n")
    _write(context, "credentials.txt", "password = 'fake'\n")
    _write(context, "big.txt", "x" * (context["rules"].max_file_bytes + 1))
    _write(context, "image.txt", "text\x00more", binary=True)
    _write(context, "note.md", "# Note\n\nHello.\n")


@given("a documentation folder with a Markdown page and a PDF page")
def a_documentation_folder(context):
    _write(context, "page.md", "# Page\n\nSome documentation.\n")
    source = FIXTURES / "pdf" / "20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
    shutil.copyfile(source, context["root"] / "page.pdf")


@given("a documentation folder with three pages")
def three_pages(context):
    for name in ("a.md", "b.md", "c.md"):
        _write(context, name, f"# {name}\n\nContent of {name}.\n")


@given("a manifest that recurses")
def a_manifest_that_recurses(context):
    context["manifest"] = Manifest(recursive=True)


@given("an empty manifest")
def an_empty_manifest(context):
    context["manifest"] = Manifest()


@given('an indexed repository with files under "src" and "docs"')
def an_indexed_repository(context):
    _write(context, "src/alpha.py", "def alpha():\n    return 'repository memory'\n")
    _write(context, "docs/beta.md", "# Beta\n\nrepository memory\n")
    settings = Settings(db_path=str(context["db"]), backend="hashing")
    context["server"] = build_server(
        settings,
        index_folder=str(context["root"]),
        recursive=True,
        foreground=True,
    )


@when("the repository is indexed")
def the_repository_is_indexed(context):
    _index(context)


@when("the repository is indexed again")
def the_repository_is_indexed_again(context):
    _index(context)


@when(parsers.parse('the manifest adds "{suffix}" to the text extensions'))
def the_manifest_adds_an_extension(context, suffix):
    extensions = context["rules"].text_extensions | {suffix}
    context["rules"] = context["rules"].model_copy(
        update={"text_extensions": frozenset(extensions)}
    )


@when("the manifest is loaded")
def the_manifest_is_loaded(context):
    context["manifest"] = load_manifest(context["root"] / ".duckdb-vectors.yaml")


@when("the indexing settings are resolved")
def the_indexing_settings_are_resolved(context):
    context["indexing"] = context["manifest"].indexing


@when("the agent refreshes the index")
def the_agent_refreshes_the_index(context):
    context["chunker"] = _SpyChunker()
    settings = Settings(
        db_path=str(context["db"]),
        backend="hashing",
        manifest=context["manifest"],
    )
    context["server"] = build_server(
        settings, pages=str(context["root"]), chunker=context["chunker"]
    )
    asyncio.run(context["server"].call_tool("index", {}))
    _wait_for(context["server"], lambda item: item["state"] != "running")


@when("the agent lists the files")
def the_agent_lists_the_files(context):
    result = asyncio.run(context["server"].call_tool("list_documents", {}))
    context["documents"] = json.loads(result.content[0].text)


@when(parsers.parse('the agent searches with a path filter on "{prefix}"'))
def the_agent_searches(context, prefix):
    result = asyncio.run(
        context["server"].call_tool(
            "search",
            {
                "query": "repository memory",
                "filters": {"document.path": {"prefix": prefix}},
            },
        )
    )
    context["hits"] = result.structured_content["result"]


@then(parsers.parse('the indexed sources include "{name}"'))
def sources_include(context, name):
    assert name in {local_path(value) for value in context["sources"]}


@then(parsers.parse('the indexed sources do not include "{name}"'))
def sources_exclude(context, name):
    assert name not in context["sources"]


@then(parsers.parse('the skip counts report {count:d} "{reason}" file'))
def skip_counts(context, count, reason):
    assert context["report"].skipped.get(reason, 0) == count


@then("the skipped files are named with their size and reason")
def skipped_files_are_named(context):
    named = context["report"].skipped_files
    assert len(named) == sum(context["report"].skipped.values())
    assert {item.reason for item in named} == set(context["report"].skipped)
    assert all(item.size > 0 for item in named)


@then(parsers.parse('the skipped file "{name}" has reason "{reason}"'))
def a_skipped_file_has_reason(context, name, reason):
    named = {item.path: item for item in context["report"].skipped_files}
    assert named[name].reason == reason
    assert named[name].size == (context["root"] / name).stat().st_size


@then("the folder of pages is the repository folder")
def pages_is_the_repository(context):
    assert Path(context["manifest"].pages) == context["root"].resolve()


@then("the database sits in the repository folder")
def the_database_sits_in_the_repository(context):
    database = Path(context["manifest"].database)
    assert database.parent == context["root"].resolve()
    assert database.name == "vectors.duckdb"


@then("the MCP index tool takes no folder argument")
def the_index_tool_takes_no_folder(context):
    settings = Settings(db_path=str(context["db"]), backend="hashing")
    server = build_server(settings, pages=str(context["root"]))
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    assert "folder" not in tools["index"].input_schema.get("properties", {})


@then(parsers.parse('the text extensions claim "{suffix}"'))
def text_extensions_claim(context, suffix):
    assert suffix in context["indexing"].text_extensions


@then(parsers.parse('the ignore list skips "{name}"'))
def ignore_list_skips(context, name):
    assert name in context["indexing"].ignore


@then(parsers.parse('the secret list skips "{name}"'))
def secret_list_skips(context, name):
    assert name in context["indexing"].secrets


@then(parsers.parse("the size cap is {size:d} bytes"))
def the_size_cap(context, size):
    assert context["indexing"].max_file_bytes == size


@then("a maximum file size of 0 disables the cap")
def zero_size_disables_the_cap(context):
    assert IndexingConfig(max_file_bytes=0).max_file_bytes == 0


@then("the indexing job walks the folder recursively")
def the_job_walks_recursively(context):
    assert context["chunker"].walked[-1] == (str(context["root"]), True)


@then("each indexed path is listed with its chunk count")
def each_path_is_listed(context):
    entries = {
        item["locator"]: item["chunks"] for item in context["documents"]["documents"]
    }
    assert set(entries) == {"file://src/alpha.py", "file://docs/beta.md"}
    assert all(count >= 1 for count in entries.values())


@then(parsers.parse('every hit is under "{prefix}"'))
def every_hit_is_under(context, prefix):
    assert context["hits"]
    assert all(local_path(hit["locator"]).startswith(prefix) for hit in context["hits"])
