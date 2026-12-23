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
from pytest_bdd import given, parsers, scenario, scenarios, then, when

from duckdb_vectors.attribute_stats import rebuild
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import GRAPH_PREFIXES_KEY, VectorStore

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


@scenario(FITS, "A knowledge base that was never indexed")
def test_a_knowledge_base_that_was_never_indexed():
    pass


@given("a knowledge base that was never indexed")
def never_indexed(context):
    write_pages(context["tmp_path"], 1)
    serve(context, write_manifest(context["tmp_path"]), index=False)


@then("the answer counts 0 documents")
def counts_nothing(context):
    assert context["answer"]["documents"] == 0


@when("the agent calls count_documents")
def count_all(context):
    call(context, "count_documents")


@then("the tool says that there is no index yet")
def no_index_yet(context):
    assert "no index yet" in context["error"]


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
    expected = context.get("documents", 12)
    assert context["answer"]["documents"] == expected
    assert context["answer"]["chunks"] >= expected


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


# Helpers: pages with sections, and the documents that a call lists.


def store_sections(context, sections: list[tuple[str, str, dict]]) -> None:
    """Write one chunk per (document, section title, metadata), then serve them."""
    settings = context.get("settings") or Settings(
        db_path=str(context["tmp_path"] / "sections.duckdb"), backend="hashing"
    )
    seen: dict[str, int] = {}
    chunks = []
    for name, title, metadata in sections:
        position = seen[name] = seen.get(name, -1) + 1
        chunks.append(
            Chunk(
                chunk_id=f"{name}:{position}",
                text=f"section {title} of {name}",
                locator=f"file://{name}",
                position=position,
                title=title,
                metadata=metadata,
            )
        )
    with VectorStore(settings=settings) as store:
        store.put_vectors(chunks)
        rebuild(store)
    context["settings"] = settings
    context["server"] = build_server(settings)


def names_of(documents: list[dict]) -> list[str]:
    return [item["locator"].removeprefix("file://") for item in documents]


def list_documents(context, filters=None, **arguments) -> None:
    if filters is not None:
        arguments["filters"] = filters
    call(context, "list_documents", **arguments)


# Story 3: the agent understands the attributes and their values.
scenarios(str(FEATURES / "the-agent-understands-the-attributes.feature"))

NAMES = ["owner", "effort", "reviewed", "due", "topics"]


@given(
    "an indexed knowledge base with text, number, boolean, date and list attributes, "
    "some of them at section level"
)
def typed_base(context):
    ann = {"owner": "ann", "reviewed": True, "due": "2026-05-30"}
    bob = {"owner": "bob", "reviewed": False, "due": "2026-06-30"}
    store_sections(
        context,
        [
            ("a.md", "One", {**ann, "effort": 1, "topics": ["x", "y"]}),
            ("a.md", "Two", {**ann, "effort": 9, "topics": ["y"]}),
            ("b.md", "One", {**bob, "effort": 5, "topics": ["y"]}),
            ("c.md", "One", {}),
        ],
    )


@when("the agent calls describe_attributes without names")
def describe_all(context):
    call(context, "describe_attributes")


@then("each attribute has one entry")
def one_entry_each(context):
    assert context["answer"]["attributes"] == [
        {"name": "due", "type": "string", "list": False, "documents": 2},
        {"name": "effort", "type": "number", "list": False, "documents": 2},
        {"name": "owner", "type": "string", "list": False, "documents": 2},
        {"name": "reviewed", "type": "boolean", "list": False, "documents": 2},
        {"name": "topics", "type": "string", "list": True, "documents": 2},
    ]


@when("the agent calls describe_attributes for some names")
def describe_some(context):
    call(context, "describe_attributes", names=NAMES)
    context["described"] = {
        item["name"]: item for item in context["answer"]["attributes"]
    }
    assert list(context["described"]) == NAMES


@then("each has its type and whether it applies to documents or to sections")
def types_and_levels(context):
    seen = {
        name: (item["type"], item["level"])
        for name, item in context["described"].items()
    }
    assert seen == {
        "owner": ("string", "document"),
        "effort": ("number", "section"),
        "reviewed": ("boolean", "document"),
        "due": ("string", "document"),
        "topics": ("string", "section"),
    }


@then("each has the numbers of documents with and without it")
def with_and_without(context):
    for item in context["described"].values():
        assert (item["documents"], item["missing"]) == (2, 1)


@then("each has its shape and its most frequent values")
def shapes_and_values(context):
    described = context["described"]
    assert described["effort"]["shape"] == {"min": 1, "median": 5, "max": 9}
    assert described["due"]["shape"] == {"first": "2026-05-30", "last": "2026-06-30"}
    assert described["topics"]["distinct"] == 2
    assert described["topics"]["top_values"] == [
        {"value": "y", "documents": 2},
        {"value": "x", "documents": 1},
    ]
    assert described["reviewed"]["top_values"] == [
        {"value": False, "documents": 1},
        {"value": True, "documents": 1},
    ]


@then("each has the operators allowed")
def operators_allowed(context):
    described = context["described"]
    assert {"eq", "gt", "lte"} <= set(described["effort"]["operators"])
    assert {"prefix", "gte"} <= set(described["due"]["operators"])
    assert "all" in described["topics"]["operators"]
    assert "gt" not in described["owner"]["operators"]


@when("the agent counts the documents with each example filter")
def count_examples(context):
    context["counts"] = {}
    for name, item in context["described"].items():
        call(context, "count_documents", filters=item["example"])
        context["counts"][name] = context["answer"]["documents"]


@then("every count is positive")
def positive_counts(context):
    assert set(context["counts"]) == set(NAMES)
    assert min(context["counts"].values()) > 0


@when(parsers.re(r"the agent calls (?P<tool>\w+) with a filter"))
def call_with_filter(context, tool):
    target = (
        {"names": ["topics"]}
        if tool == "describe_attributes"
        else {"attribute": "topics"}
    )
    call(context, tool, filters={"owner": {"eq": "bob"}}, **target)


@then("the figures cover the matching documents only")
def figures_follow(context):
    answer = context["answer"]
    if "values" in answer:
        assert answer["values"] == [{"value": "y", "documents": 1, "chunks": 1}]
    else:
        (item,) = answer["attributes"]
        assert (item["documents"], item["missing"], item["distinct"]) == (1, 0, 1)
        assert item["top_values"] == [{"value": "y", "documents": 1}]


@given("an attribute with more values than one page holds")
def many_values(context):
    store_sections(
        context,
        [
            (f"v{n}.md", title, {"code": [f"c{n:03}", "all"]})
            for n in range(60)
            for title in ("One", "Two")
        ],
    )


@when("the agent calls list_values and follows the cursor to the end")
def all_values(context):
    context["pages"] = follow(context, "list_values", attribute="code")


@then("each value is returned once")
def values_once(context):
    assert len(context["pages"]) > 1
    values = [item["value"] for page in context["pages"] for item in page["values"]]
    assert values == ["all"] + [f"c{n:03}" for n in range(60)]


@then("each value has its number of documents and of chunks")
def value_counts(context):
    first, second = context["pages"][0]["values"][:2]
    assert first == {"value": "all", "documents": 60, "chunks": 120}
    assert second == {"value": "c000", "documents": 1, "chunks": 2}


@given(
    parsers.parse(
        'a document with the front matter title "{front}" '
        'and a section titled "{title}"'
    )
)
def two_titles(context, front, title):
    store_sections(context, [("titled.md", title, {"title": front})])


@when(parsers.parse('the agent filters on "{name}" equal to "{value}"'))
def filter_on(context, name, value):
    list_documents(context, {name: {"eq": value}})


@then("the document is found")
def is_found(context):
    assert names_of(context["answer"]["documents"]) == ["titled.md"]


@then("the document is not found")
def is_not_found(context):
    assert context["answer"]["total"] == 0


# Story 6: the agent navigates the concepts.
scenarios(str(FEATURES / "the-agent-navigates-the-concepts.feature"))

# Each concept with its parents, and each page with its subjects.
CONCEPTS = {
    "data": [],
    "database": ["data"],
    "format": ["data"],
    "duckdb": ["database"],
    "practice": [],
}
SUBJECTS = {
    "both": ["database", "duckdb"],
    "data": ["data"],
    "duck": ["duckdb"],
    "format": ["format"],
    "practice": ["practice"],
    "none": [],
}


def serve_concepts(context, concepts: dict, subjects: dict) -> None:
    """Index one page per item of ``subjects``, with a scheme of ``concepts``."""
    folder = context["tmp_path"] / f"kb-{len(list(context['tmp_path'].iterdir()))}"
    folder.mkdir()
    lines = [
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .",
        "@prefix kb: <urn:local:steps:> .",
        "kb:scheme a skos:ConceptScheme .",
    ]
    for name, parents in concepts.items():
        broader = "".join(f" ;\n  skos:broader kb:{parent}" for parent in parents)
        lines.append(
            f"kb:{name} a skos:Concept ;\n  skos:inScheme kb:scheme ;\n"
            f'  skos:prefLabel "{name.upper()}"@en{broader} .'
        )
    (folder / "concepts.ttl").write_text("\n".join(lines) + "\n")
    for page, names in subjects.items():
        front = {"title": page, "skos": {"subject": [f"kb:{name}" for name in names]}}
        (folder / f"{page}.md").write_text(
            f"---\n{yaml.safe_dump(front)}---\n# {page}\n\nAbout {page}.\n"
        )
    serve(context, write_manifest(folder, skos={"scheme": "concepts.ttl"}))


def concepts_by_id(context) -> dict[str, dict]:
    return {item["id"]: item for item in context["answer"]["concepts"]}


@given("an indexed knowledge base with a scheme of three levels")
def three_levels(context):
    serve_concepts(context, CONCEPTS, SUBJECTS)


@when(parsers.parse("the agent calls list_concepts with a root at level {level:d}"))
def branch_at_level(context, level):
    context["level"] = level
    root = {1: "kb:data", 2: "kb:database", 3: "kb:duckdb"}[level]
    call(context, "list_concepts", root=root, depth=2)


@then("the answer has the root and its descendants down to the requested depth")
def branch_content(context):
    expected = {
        1: [("kb:data", 1), ("kb:database", 2), ("kb:format", 2)],
        2: [("kb:database", 2), ("kb:duckdb", 3)],
        3: [("kb:duckdb", 3)],
    }[context["level"]]
    answer = context["answer"]
    assert answer["available"] is True
    listed = [(item["id"], item["level"]) for item in answer["concepts"]]
    assert listed == expected
    assert answer["returned"] == answer["total"] == len(expected)


@then("the answer has neither its parents nor its siblings")
def no_relatives(context):
    names = set(concepts_by_id(context))
    assert "kb:practice" not in names
    if context["level"] > 1:
        assert not {"kb:data", "kb:format"} & names


@given("a document that has both a concept and a narrower one")
def both_concepts(context):
    assert SUBJECTS["both"] == ["database", "duckdb"]


@when("the agent calls list_concepts")
def all_concepts(context):
    call(context, "list_concepts", depth=10)


@then("the concept has its own number of documents")
def own_documents(context):
    found = {name: item["documents"] for name, item in concepts_by_id(context).items()}
    assert found == {
        "kb:data": 1,
        "kb:database": 1,
        "kb:duckdb": 2,
        "kb:format": 1,
        "kb:practice": 1,
    }


@then("the concept has the number of documents of its subtree")
def subtree_documents(context):
    concepts = concepts_by_id(context)
    assert concepts["kb:data"]["documents_under"] == 4
    assert concepts["kb:duckdb"]["documents_under"] == 2


@then("the document is counted once in the subtree")
def once_in_subtree(context):
    assert concepts_by_id(context)["kb:database"]["documents_under"] == 2


def list_under(context, name: str) -> None:
    list_documents(context, {"skos.subject": {"under": name}})


@when("the agent lists the documents under a returned concept id")
def documents_under(context):
    context["concept"] = concepts_by_id(context)["kb:data"]
    list_under(context, context["concept"]["id"])


@then("the documents are those of the concept and of everything narrower")
def documents_of_branch(context):
    names = names_of(context["answer"]["documents"])
    assert names == ["both.md", "data.md", "duck.md", "format.md"]
    assert context["concept"]["documents_under"] == len(names)


@given("an indexed knowledge base without scheme")
def no_scheme(context):
    folder = context["tmp_path"] / "plain"
    write_pages(folder, 2)
    serve(context, write_manifest(folder))


@then("the answer says that no scheme is available")
def scheme_unavailable(context):
    assert context["answer"]["available"] is False
    assert "no SKOS scheme" in context["answer"]["reason"]


@then("the other tools answer as usual")
def others_answer(context):
    call(context, "count_documents")
    assert context["answer"]["documents"] == 2


@given(parsers.re("a scheme with (?P<irregularity>a cycle|a concept with two parents)"))
def irregular_scheme(context, irregularity):
    if irregularity == "a cycle":
        concepts = {"one": ["two"], "two": ["one"]}
    else:
        concepts = {"one": [], "two": [], "child": ["one", "two"]}
    pages = {name: [name] for name in concepts} | {"every": list(concepts)}
    serve_concepts(context, concepts, pages)
    context["concepts"] = concepts


@then("the answer is finite")
def finite(context):
    listed = [item["id"] for item in context["answer"]["concepts"]]
    assert sorted(listed) == sorted(f"kb:{name}" for name in context["concepts"])


@then("each document is counted once in a subtree")
def counted_once(context):
    concepts = concepts_by_id(context)
    assert concepts["kb:one"]["documents_under"] == 3
    assert concepts["kb:two"]["documents_under"] == 3


@when("the agent lists the documents under an unknown concept id")
def under_unknown(context):
    list_under(context, "kb:databse")


@then("the error names the concept id")
def names_concept(context):
    assert "'kb:databse'" in context["error"]


@then("the error gives valid concepts")
def gives_concepts(context):
    assert "kb:database" in context["error"]


@scenario(
    FITS,
    "A database of an earlier release needs a new indexing for its concepts",
)
def test_a_database_of_an_earlier_release():
    pass


@given("an indexed knowledge base with a scheme, written by an earlier release")
def earlier_release(context):
    serve_concepts(context, CONCEPTS, SUBJECTS)
    context["documents"] = len(SUBJECTS)
    with VectorStore(settings=context["settings"]) as store:
        store._con.execute(
            "DELETE FROM index_state WHERE key = ?", [GRAPH_PREFIXES_KEY]
        )


@then("the answer says to index the knowledge base again")
def index_again(context):
    assert context["answer"]["available"] is False
    assert "index the knowledge base again" in context["answer"]["reason"]
