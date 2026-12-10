"""Steps of the ``schema`` and ``sql`` tool scenarios in ``features/`` (issue #122).

The server is built in-process over the pages of ``fixtures/topics``, indexed
with the ``hashing`` embedder by the ``topics_settings`` fixture. Tools are
called through the server's own ``call_tool`` API, as in the unit tests.
"""

import asyncio
import json
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.mcp_server import build_server

FEATURES = Path(__file__).resolve().parent.parent / "features"

scenarios(str(FEATURES / "the-agent-queries-the-knowledge-base.feature"))


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return {"tmp_path": tmp_path}


def _call(context, tool: str, arguments: dict | None = None) -> None:
    context.pop("error", None)
    try:
        result = asyncio.run(context["server"].call_tool(tool, arguments or {}))
    except ToolError as error:
        context["error"] = str(error)
        return
    context[tool] = json.loads(result.content[0].text)


@given("the pages of fixtures/topics are indexed")
def indexed(context, topics_settings):
    context["server"] = build_server(
        topics_settings, sql_folder=context["tmp_path"] / ".sql"
    )


@when("the agent calls schema")
def call_schema(context):
    _call(context, "schema")


@when("the agent calls report")
def call_report(context):
    _call(context, "report")


@when(parsers.parse('the agent calls sql with "{statement}" and at most {rows:d} row'))
def call_sql_capped(context, statement, rows):
    _call(context, "sql", {"statement": statement, "max_rows": rows})


@when(parsers.parse('the agent calls sql with "{statement}"'))
def call_sql(context, statement):
    _call(context, "sql", {"statement": statement})


@then(
    parsers.parse(
        'schema lists the view "{view}" with the columns "{first}" and "{second}"'
    )
)
def view_listed(context, view, first, second):
    views = {item["name"]: item for item in context["schema"]["views"]}
    assert [column["name"] for column in views[view]["columns"]] == [first, second]


@then(
    parsers.parse('schema lists the statement "{name}" from the "{origin}" statements')
)
def statement_listed(context, name, origin):
    statements = {item["name"]: item for item in context["schema"]["statements"]}
    assert statements[name]["origin"] == origin


@then(parsers.parse('sql returns the statement "{name}"'))
def returns_statement(context, name):
    assert context["sql"]["statement"] == name


@then(parsers.parse('sql returns a row whose "{column}" is "{value}"'))
def returns_row(context, column, value):
    assert value in [row[column] for row in context["sql"]["rows"]]


@then(parsers.parse('sql returns the columns "{column}"'))
def returns_columns(context, column):
    assert context["sql"]["columns"] == [column]


@then(parsers.parse("sql returns {count:d} row"))
def returns_count(context, count):
    assert context["sql"]["row_count"] == count
    assert len(context["sql"]["rows"]) == count


@then("sql says the answer is truncated")
def truncated(context):
    assert context["sql"]["truncated"] is True


@then(parsers.parse('the tool call fails with "{words}"'))
def fails(context, words):
    assert words in context.get("error", "")


@then(parsers.parse('no file "{name}" was written'))
def no_file(context, name):
    assert not (context["tmp_path"] / name).exists()


@then(parsers.parse("report counts {documents:d} documents and {topics:d} topic"))
def report_counts(context, documents, topics):
    assert context["report"]["documents"] == documents
    assert context["report"]["topics"] == topics
