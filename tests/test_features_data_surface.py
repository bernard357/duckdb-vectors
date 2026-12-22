"""Steps of the MCP data surface scenarios in ``features/`` (issue #170).

The server is built in-process over a folder indexed with the ``hashing``
embedder, and tools are called through its own ``call_tool`` API. Each user
story binds its feature file here when its tools exist.
"""

import asyncio
import json
from pathlib import Path

import pytest
import yaml
from mcp.server.mcpserver.exceptions import ToolError
from pytest_bdd import given, parsers, scenario, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"


@pytest.fixture
def context(tmp_path):
    return {"tmp_path": tmp_path}


def write_pages(folder: Path, count: int) -> None:
    """``count`` pages in two folders, each with a topic."""
    for number in range(count):
        page = folder / ("guides" if number % 2 else "notes") / f"page-{number:03}.md"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(
            f"---\ntitle: Page {number}\ntopics: [topic-{number % 40}]\n---\n"
            f"# Page {number}\n\nWhat page {number} is about.\n"
        )


def write_manifest(folder: Path, **keys) -> Path:
    """A manifest in ``folder`` for its own pages, with the ``hashing`` model."""
    path = folder / ".duckdb-vectors.yaml"
    path.write_text(yaml.safe_dump({"embeddings": "hashing", **keys}))
    return path


def serve(context, manifest: Path, index: bool = True) -> None:
    """Index the pages of ``manifest`` and connect the agent to a server on them."""
    settings = Settings(manifest=manifest)
    if index:
        with VectorStore(settings=settings) as store:
            index_folder(store, str(settings.pages))
    context["settings"] = settings
    context["server"] = build_server(settings, pages=str(settings.pages))


def call(context, tool: str, **arguments) -> None:
    """Call ``tool``; keep its answer, or its error, in the context."""
    context.pop("error", None)
    context.pop("answer", None)
    try:
        result = asyncio.run(context["server"].call_tool(tool, arguments))
    except ToolError as error:
        context["error"] = str(error)
        return
    context["text"] = result.content[0].text
    context["answer"] = result.structured_content or json.loads(context["text"])


def follow(context, tool: str, **arguments) -> list[dict]:
    """Every page of ``tool``, from the first one to the last."""
    pages, cursor = [], None
    while True:
        extra = {"cursor": cursor} if cursor else {}
        call(context, tool, **arguments, **extra)
        assert "error" not in context, context["error"]
        pages.append(context["answer"])
        cursor = context["answer"]["next_cursor"]
        if cursor is None:
            return pages


# Story 1: the agent decides whether a knowledge base fits the question.
# The two other scenarios call the tools of stories 2 and 6: bind them there.
FITS = str(FEATURES / "the-agent-decides-whether-a-knowledge-base-fits.feature")


@scenario(FITS, "The server introduces the knowledge base before any call")
def test_the_server_introduces_the_knowledge_base():
    pass


@scenario(FITS, "One call describes the knowledge base")
def test_one_call_describes_the_knowledge_base():
    pass


@scenario(FITS, "The description stays bounded")
def test_the_description_stays_bounded():
    pass


@scenario(FITS, "A manifest without title falls back to the folder")
def test_a_manifest_without_title_falls_back_to_the_folder():
    pass


@given(
    parsers.parse(
        'a manifest with the title "{title}" and the description "{description}"'
    )
)
def titled_manifest(context, title, description):
    write_pages(context["tmp_path"], 1)
    manifest = write_manifest(context["tmp_path"], title=title, description=description)
    serve(context, manifest, index=False)


@given("an indexed knowledge base with a title and a description")
def described_base(context):
    write_pages(context["tmp_path"], 12)
    manifest = write_manifest(
        context["tmp_path"],
        title="Engine handbook",
        description="Maintenance of the engines",
        prefix={"fields": ["title: $.document.title"]},
        suffix={"fields": ["topics: $.topics"]},
    )
    serve(context, manifest)


@given(parsers.parse("an indexed knowledge base of {documents:d} documents"))
def base_of(context, documents):
    write_pages(context["tmp_path"], documents)
    serve(context, write_manifest(context["tmp_path"]))
    context["documents"] = documents


@given(
    parsers.parse(
        'a manifest without title or description for the pages folder "{name}"'
    )
)
def untitled_manifest(context, name):
    write_pages(context["tmp_path"] / name, 1)
    serve(context, write_manifest(context["tmp_path"], pages=name))


@when("an agent connects to the server")
def connects(context):
    context["instructions"] = context["server"].instructions


@then(parsers.parse('the server instructions mention "{text}"'))
def instructions_mention(context, text):
    assert text in context["instructions"]


@when("the agent calls describe_database")
def describe_database(context):
    call(context, "describe_database")


@then("the answer has the title and the description")
def has_title(context):
    assert context["answer"]["title"] == "Engine handbook"
    assert context["answer"]["description"] == "Maintenance of the engines"


@then("the answer has the numbers of documents and chunks")
def has_numbers(context):
    assert context["answer"]["documents"] == 12
    assert context["answer"]["chunks"] >= 12


@then("the answer has the time of the last indexing and the state of the indexing job")
def has_times(context):
    assert context["answer"]["indexed_at"].endswith("Z")
    assert context["answer"]["indexing"]["state"] == "idle"
    assert context["answer"]["indexing"]["last_job"]["status"] == "succeeded"


@then("the answer has the folders, the most frequent topics and sample document titles")
def has_samples(context):
    answer = context["answer"]
    assert answer["folders"] == [
        {"value": "file://guides/", "documents": 6},
        {"value": "file://notes/", "documents": 6},
    ]
    assert len(answer["topics"]) == 10
    assert answer["topics"][0] == {"value": "topic-0", "documents": 1}
    assert len(answer["sample_titles"]) == 10
    assert set(answer["sample_titles"]) <= {f"Page {n}" for n in range(12)}


@then("the answer has the embedding model with its dimensions")
def has_model(context):
    embedding = context["answer"]["embedding"]
    assert "hashing" in embedding["model"] and embedding["dimensions"] > 0


@then("the answer has the attributes placed before and after the text")
def has_fields(context):
    assert context["answer"]["prefix_fields"] == ["document.title"]
    assert context["answer"]["suffix_fields"] == ["topics"]


@then(parsers.parse("the answer takes less than {tokens:d} tokens"))
def is_short(context, tokens):
    assert len(context["text"]) / 4 < tokens


@then("the answer does not list every document")
def lists_few_documents(context):
    assert context["answer"]["documents"] == context["documents"]
    assert context["text"].count("Page ") <= 10
    assert ".md" not in context["text"]


@then(parsers.parse('the title is "{title}"'))
def title_is(context, title):
    assert context["answer"]["title"] == title


@then("the description is empty")
def no_description(context):
    assert context["answer"]["description"] is None
