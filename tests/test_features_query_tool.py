"""Steps of the typed MCP tool scenarios in ``features/`` (issue #129).

The server is built in-process over the pages of ``fixtures/typed-metadata``,
indexed with the ``hashing`` embedder. Tools are called through the server's
own ``call_tool`` API, as in the unit tests.
"""

import asyncio
import json
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
PAGES = Path(__file__).parent.parent / "fixtures" / "typed-metadata" / "pages"
PAGED_PAGES = Path(__file__).parent.parent / "fixtures" / "paged-groups" / "pages"

scenarios(str(FEATURES / "the-agent-queries-the-knowledge-base.feature"))


@pytest.fixture
def context(tmp_path):
    return {"tmp_path": tmp_path}


def _call(context, tool: str, arguments: dict | None = None) -> None:
    context.pop("error", None)
    try:
        result = asyncio.run(context["server"].call_tool(tool, arguments or {}))
    except ToolError as error:
        context["error"] = str(error)
        return
    context[tool] = result.structured_content or json.loads(result.content[0].text)


@given("the pages of fixtures/typed-metadata are indexed")
def indexed(context):
    settings = Settings(
        db_path=str(context["tmp_path"] / "typed.duckdb"), backend="hashing"
    )
    store = VectorStore(settings=settings)
    try:
        index_folder(store, PAGES)
    finally:
        store.close()
    context["server"] = build_server(settings)


@given("the pages of fixtures/paged-groups are indexed")
def indexed_paged(context):
    settings = Settings(
        db_path=str(context["tmp_path"] / "paged.duckdb"), backend="hashing"
    )
    store = VectorStore(settings=settings)
    try:
        index_folder(store, PAGED_PAGES)
    finally:
        store.close()
    context["server"] = build_server(settings)


@when("the agent calls schema")
def call_schema(context):
    _call(context, "schema")


@when(parsers.parse('the agent calls stat for "{name}"'))
def call_stat(context, name):
    _call(context, "stat", {"attributes": [name]})


@when(parsers.parse('the agent searches for "{query}" with audience "{audience}"'))
def call_search(context, query, audience):
    _call(
        context,
        "search",
        {
            "query": query,
            "filters": {"audience": {"eq": audience}},
            "attributes": ["audience"],
        },
    )


@when(
    parsers.parse('the agent calls find with audience "{audience}" and limit {limit:d}')
)
def call_find(context, audience, limit):
    context["find_filters"] = {"audience": {"eq": audience}}
    _call(context, "find", {"filters": context["find_filters"], "limit": limit})


@when(parsers.parse('the agent follows the cursor with audience "{audience}"'))
def follow_cursor(context, audience):
    context["previous_chunk_id"] = context["find"]["chunks"][0]["chunk_id"]
    context["previous_chunk"] = context["find"]["chunks"][0]
    _call(
        context,
        "find",
        {
            "filters": {"audience": {"eq": audience}},
            "limit": 1,
            "cursor": context["find"]["next_cursor"],
        },
    )


@when(
    parsers.parse(
        'the agent calls find with audience "{audience}" and limit {limit:d} '
        'in "{order}" order'
    )
)
def call_find_in_order(context, audience, limit, order):
    context["find_filters"] = {"audience": {"eq": audience}}
    _call(
        context,
        "find",
        {
            "filters": context["find_filters"],
            "limit": limit,
            "order": order,
        },
    )


@when(
    parsers.parse(
        'the agent calls find with topic "{topic}" and limit {limit:d} '
        'in "{order}" order'
    )
)
def call_find_by_topic_in_order(context, topic, limit, order):
    context["find_filters"] = {"topics": {"in": [topic]}}
    _call(
        context,
        "find",
        {
            "filters": context["find_filters"],
            "limit": limit,
            "order": order,
        },
    )


@when(parsers.parse('the agent follows the cursor in "{order}" order'))
def follow_cursor_in_order(context, order):
    context["previous_chunk"] = context["find"]["chunks"][0]
    _call(
        context,
        "find",
        {
            "filters": context["find_filters"],
            "limit": 1,
            "order": order,
            "cursor": context["find"]["next_cursor"],
        },
    )


@when(parsers.parse('the agent counts chunks with audience "{audience}"'))
def call_count(context, audience):
    _call(context, "count", {"filters": {"audience": {"eq": audience}}})


@when(parsers.parse('the agent groups the count by "{path}"'))
def group_count(context, path):
    _call(
        context,
        "count",
        {"filters": {"audience": {"eq": "staff"}}, "group_by": path},
    )


def _collect_groups(context) -> None:
    context.setdefault("grouped_values", []).extend(context["count"]["groups"])


@when(parsers.parse('the agent pages grouped counts by "{path}" with limit {limit:d}'))
def page_grouped_count(context, path, limit):
    context["group_args"] = {"group_by": path, "limit": limit}
    _call(context, "count", context["group_args"])
    _collect_groups(context)


@when("the agent follows the grouped count cursor")
def follow_grouped_cursor(context):
    args = {**context["group_args"], "cursor": context["count"]["next_cursor"]}
    _call(context, "count", args)
    _collect_groups(context)


@when("the agent pages all remaining group counts")
def page_all_grouped_counts(context):
    while context["count"]["has_more"]:
        follow_grouped_cursor(context)


@then(parsers.parse("grouped count returns {count:d} values and more groups remain"))
def grouped_page_has_more(context, count):
    assert context["count"]["returned"] == count
    assert context["count"]["has_more"] is True
    assert context["count"]["next_cursor"] is not None
    assert "other" not in context["count"]
    assert "truncated" not in context["count"]


@then(parsers.parse("grouped count returns {count:d} more values"))
def grouped_page_count(context, count):
    assert context["count"]["returned"] == count


@then(
    parsers.parse("all {total:d} topic values appeared once in count then value order")
)
def grouped_values_complete(context, total):
    values = [item["value"] for item in context["grouped_values"]]
    assert len(values) == total
    assert len(set(values)) == total
    tuples = [(-item["count"], item["value"]) for item in context["grouped_values"]]
    assert tuples == sorted(tuples)


@when("the agent calls vocabulary")
def call_vocabulary(context):
    _call(context, "vocabulary")


@when("the agent calls report")
def call_report(context):
    _call(context, "report")


@then(parsers.parse('schema lists the attribute "{path}" of type "{kind}"'))
def attribute_listed(context, path, kind):
    attributes = {item["path"]: item for item in context["schema"]["attributes"]}
    assert attributes[path]["type"] == kind


@then("schema has no views")
def no_views(context):
    assert "views" not in context["schema"]


@then(parsers.parse('stat returns an example filter for "{name}"'))
def example_returned(context, name):
    assert context["stat"][name]["example"] == {"audience": {"eq": "staff"}}


@then(parsers.parse('every search hit has audience "{audience}"'))
def hits_have_audience(context, audience):
    hits = context["search"]["result"]
    assert hits
    assert all(hit["attributes"] == {"audience": audience} for hit in hits)


@then(parsers.parse("find returns {count:d} chunk and more chunks remain"))
def find_pages(context, count):
    assert context["find"]["returned"] == count
    assert context["find"]["has_more"] is True


@then("the next chunk has a different id")
def next_chunk_differs(context):
    assert context["find"]["chunks"][0]["chunk_id"] != context["previous_chunk_id"]


@then("the next chunk has a higher source position")
def next_chunk_has_higher_position(context):
    previous = context["previous_chunk"]
    chunk = context["find"]["chunks"][0]
    assert (chunk["locator"], chunk["position"]) > (
        previous["locator"],
        previous["position"],
    )


@then("the next chunk follows the previous in title order")
def next_chunk_follows_in_title_order(context):
    def key(chunk):
        return (
            chunk["title"],
            chunk["locator"],
            chunk["position"],
            chunk["chunk_id"],
        )

    assert key(context["find"]["chunks"][0]) > key(context["previous_chunk"])


@then("find reports a stale cursor")
def find_reports_stale_cursor(context):
    assert "stale cursor" in context["error"]
    assert "locator" in context["error"]


@then("the count is positive")
def count_positive(context):
    assert context["count"]["count"] > 0


@then("grouped results include values and counts")
def grouped_results(context):
    assert context["count"]["groups"]
    assert all(
        "value" in group and "count" in group for group in context["count"]["groups"]
    )


@then("vocabulary says it is unavailable")
def vocabulary_unavailable(context):
    assert context["vocabulary"]["available"] is False


@then(parsers.parse("report counts {documents:d} documents and {topics:d} topics"))
def report_counts(context, documents, topics):
    assert context["report"]["documents"] == documents
    assert context["report"]["topics"] == topics
