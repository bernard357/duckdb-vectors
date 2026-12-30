"""The example check: SQL, manifests, MCP tools and deprecated names."""

import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import docs_examples_check as check  # noqa: E402

TOOLS = [
    check.Tool(name="search", defaults={"top_k": 20}),
    check.Tool(name="report"),
    check.Tool(name="find", defaults={"order": "stamp"}),
    check.Tool(name="cluster_documents"),
    check.Tool(name="index", conditional=True),
]


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return check.build_database(tmp_path_factory.mktemp("examples"))


@pytest.fixture
def problems(database: Path):
    def run(text: str) -> list[str]:
        found = check.check_text(text, database, TOOLS, ["report", "init-skos"])
        return [f"{line}: {message}" for line, message in found]

    return run


def fenced(language: str, body: str) -> str:
    return f"Text.\n\n```{language}\n{body}\n```\n"


def test_sql_that_runs_passes(problems) -> None:
    assert problems(fenced("sql", "SELECT locator FROM kb_chunks;")) == []


def test_sql_on_a_missing_column_fails_with_its_line(problems) -> None:
    (problem,) = problems(fenced("sql", "SELECT nothing FROM chunks;"))
    assert problem.startswith("4: SQL fails: Binder Error")


def test_every_statement_of_a_block_runs(problems) -> None:
    (problem,) = problems(fenced("sql", "SELECT 1;\nSELECT x FROM missing;"))
    assert "missing" in problem


def test_an_example_leaves_the_database_as_it_was(problems) -> None:
    assert problems(fenced("sql", "DROP VIEW kb_chunks;")) == []
    assert problems(fenced("sql", "SELECT count(*) FROM kb_chunks;")) == []


def test_the_sql_of_a_command_runs(problems) -> None:
    command = '$ duckdb-vectors sql --database a.duckdb "\n  SELECT y FROM kb_chunks"'
    (problem,) = problems(fenced("shell", command))
    assert "SQL fails" in problem


def test_a_named_statement_is_not_sql(problems) -> None:
    assert problems(fenced("shell", '$ dv sql "topics"')) == []


def test_a_query_vector_is_bound(problems) -> None:
    sql = (
        "SELECT chunk_id FROM chunks "
        "ORDER BY array_cosine_distance(embedding, $query::FLOAT[384]) LIMIT 1;"
    )
    assert problems(fenced("sql", sql)) == []


@pytest.mark.parametrize("gap", ["", "\n"])
def test_a_skip_comment_with_a_reason_leaves_the_block_out(problems, gap) -> None:
    text = f"<!-- example: skip, needs S3 -->\n{gap}```sql\nSELECT x;\n```\n"
    assert problems(text) == []


def test_a_skip_comment_needs_a_reason_and_covers_one_block(problems) -> None:
    block = "```sql\nSELECT x;\n```\n"
    assert problems(f"<!-- example: skip, -->\n{block}")
    assert len(problems(f"<!-- example: skip, why -->\n{block}\n{block}")) == 1


@pytest.mark.parametrize(
    "body",
    [
        'prefix:\n  fields:\n    - "topics: $.topics[*]"\nbm25: true',
        "prompts:\n  generate-local-questions: prompts/mine.md",
        'version: "15"\nagents: {}',
        "version: 1\ntopics:\n  - id: billing",
        "crc: 1\npages:\n  1: {context: x}",
        "name: ci\non: {}",
    ],
)
def test_manifests_that_load_and_other_yaml_pass(problems, body) -> None:
    assert problems(fenced("yaml", body)) == []


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("tags:\n  fields: []", "removed"),
        ("chunking:\n  max_dept: 3", "max_dept"),
        ("bm25: true\nprefx: {}", "prefx"),
    ],
)
def test_a_refused_manifest_fails(problems, body, reason) -> None:
    (problem,) = problems(fenced("yaml", body))
    assert "manifest refused" in problem
    assert reason in problem


def test_a_complete_tool_list_passes(problems) -> None:
    text = (
        "- `search(query, top_k=20)`: a.\n- `report()`: b.\n"
        "- `find(filters)`: c.\n- `cluster_documents()`: d.\n"
    )
    assert problems(text) == []


def test_a_tool_list_is_compared_with_the_server(problems) -> None:
    found = problems("- `search(query, top_k=5)`: a.\n- `report()`: b.\n")
    assert any("without find, cluster_documents" in problem for problem in found)
    assert any("default of top_k is 20" in problem for problem in found)
    (problem,) = problems("- `search()`\n- `report()`\n- `sql(statement)`\n")
    assert "no such MCP tool: sql" in problem


def test_the_methods_of_something_else_are_not_tools(problems) -> None:
    assert problems("- `query(text, top_k=5)`: a.\n- `search(text)`: b.\n") == []


def test_an_inline_list_of_tools_is_whole(problems) -> None:
    assert problems("It has the `search`, `report` and `find` tools.")
    whole = "It has the `search`, `report`, `find` and `cluster_documents` tools."
    assert problems(whole) == []
    assert problems("Call the `search` and `report` tools.") == []


@pytest.mark.parametrize(
    ("claim", "right"),
    [("five tools", True), ("4 tools", True), ("three read-only tools", True)]
    + [("two tools", False), ("four read-only tools", False)],
)
def test_the_number_of_tools_is_checked(problems, claim, right) -> None:
    assert (problems(f"The MCP server has {claim}.") == []) is right


def test_a_number_of_other_tools_is_left_alone(problems) -> None:
    assert problems("We compared two tools for conversion.") == []


def test_deprecated_commands_are_flagged(problems) -> None:
    assert problems(fenced("shell", "$ duckdb-vectors report"))
    assert problems("Run `dv init-skos` first.")
    assert problems("The CLI has the verbs `index`, `report` and `search`.")
    assert problems("`duckdb-vectors report` is deprecated.") == []
    assert problems("The agent calls `report`.") == []
    assert problems(fenced("shell", "$ dv report-card")) == []


@pytest.mark.parametrize(
    ("language", "body"),
    [
        ("sql", "SELECT source FROM kb_chunks;"),
        ("python", "print(hit.chunk.source)"),
        ("python", 'con.sql("SELECT source, 1 FROM kb_chunks")'),
        ("json", '{"source": "a.md"}'),
    ],
)
def test_the_source_field_is_flagged_in_code(problems, language, body) -> None:
    (problem,) = problems(fenced(language, body))
    assert "use locator" in problem


def test_the_source_field_is_flagged_in_prose(problems) -> None:
    assert problems("Cite the `source` of each hit.")
    assert problems("`source` is the deprecated name.") == []
    assert problems("It has `locator` and `source`.") == []


def test_the_word_source_and_the_real_payload_pass(problems) -> None:
    assert problems(fenced("shell", "$ source .venv/bin/activate")) == []
    assert problems(fenced("sql", "SELECT 'source' AS a; -- source")) == []
    body = '{"locator": "file://a.md", "source": "a.md"}'
    assert problems(fenced("json", body)) == []


def test_the_tools_and_commands_come_from_the_code() -> None:
    tools = {tool.name: tool for tool in check.mcp_tools()}
    assert tools["search"].defaults["top_k"] == 20
    conditional = {name for name, tool in tools.items() if tool.conditional}
    assert conditional == {"index", "assign_labels", "update_vocabulary"}
    assert check.WRITERS <= set(tools)
    assert "report" in check.deprecated_commands()


def test_the_settings_of_the_environment_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``make`` exports a database path, which wins over a manifest."""
    other = tmp_path / "other.duckdb"
    monkeypatch.setenv("DUCKDB_VECTORS_DATABASE", str(other))
    monkeypatch.setenv("DUCKDB_VECTORS_EMBEDDINGS", "hashing")
    folder = tmp_path / "kb"
    folder.mkdir()
    assert check.build_database(folder).is_file()
    assert not other.exists()


@pytest.mark.requirement("170-mcp-data-surface", "FR-029")
def test_the_documentation_has_no_problem() -> None:
    assert check.check_all(REPO_ROOT / "documentation") == []


@pytest.mark.requirement("170-knowledge-loop", "FR-029")
@pytest.mark.requirement("170-mcp-data-surface", "FR-029")
def test_the_upgrade_notes_map_each_removed_tool_to_a_tool() -> None:
    page = (REPO_ROOT / "documentation" / "upgrade-reference.md").read_text("utf-8")
    section = page.split("\n## MCP tools\n")[1].split("\n## ")[0]
    rows = [
        re.findall(r"`(\w+)", line.split(" | ", 1)[part])
        for line in section.splitlines()
        if line.startswith("| `")
        for part in (0, 1)
    ]
    before, now = [row[0] for row in rows[::2]], [row[0] for row in rows[1::2]]
    removed = "report schema stat find get count documents vocabulary cluster clusters"
    assert set(before) == set(removed.split())
    tools = {tool.name for tool in check.mcp_tools()}
    assert set(now) <= tools
    assert not set(before) & tools


@pytest.mark.requirement("170-knowledge-loop", "FR-029")
@pytest.mark.parametrize(
    ("page", "words"),
    [
        ("document-clustering-workbook", ["`cluster_documents`", "become labels"]),
        ("tags-reference", ["`assigned`", "`assign_labels`"]),
        ("organize-concepts-with-skos-procedure", ["`assigned`", "your approval"]),
        ("settings-reference", ["`mcp.write`"]),
    ],
)
def test_the_pages_of_the_loop_describe_it(page: str, words: list[str]) -> None:
    text = (REPO_ROOT / "documentation" / f"{page}.md").read_text("utf-8")
    assert [word for word in words if word not in text] == []


def test_main_prints_the_problems(tmp_path: Path, capsys) -> None:
    root = tmp_path / "documentation"
    root.mkdir()
    (root / "a.md").write_text("Cite the `source`.\n", encoding="utf-8")
    assert check.main(["--root", str(root)]) == 1
    assert "documentation/a.md:1: deprecated field" in capsys.readouterr().out


@pytest.mark.requirement("176-memory-skills", "FR-016")
@pytest.mark.parametrize(
    ("command", "message"),
    [
        (
            "$ uvx duckdb-vectors mcp --manifest /kb",
            "mcp has no option --manifest: write it before the command",
        ),
        ("$ dv index docs --recursif", "index has no option --recursif"),
        ("$ duckdb-vectors --databse a.duckdb status", "no global option --databse"),
        ("$ dv index docs \\\n    --recursif", "index has no option --recursif"),
        ("$ dv search q --nothing=3 | jq", "search has no option --nothing"),
    ],
)
def test_an_option_that_the_command_does_not_have(problems, command, message) -> None:
    assert problems(fenced("shell", f"$ echo hello\n{command}")) == [f"5: {message}"]


@pytest.mark.parametrize(
    "command",
    [
        "$ duckdb-vectors --manifest /kb mcp --index docs --recursive",
        "$ duckdb-vectors --manifest index mcp",
        "$ dv status --help",
        "$ dv search q | jq --raw-output .",
        "$ dv status && ls --all",
        '$ dv search "what does --nothing do"',
        "$ claude mcp add kb -- duckdb-vectors --manifest /kb mcp",
        "The duckdb-vectors package --nothing to see",
        "$ gh skill install someone/repo duckdb-vectors --agent codex",
        "$ npx skills add someone/repo --skill duckdb-vectors --agent codex",
    ],
)
def test_the_options_of_a_command_pass(problems, command) -> None:
    assert problems(fenced("shell", command)) == []


def test_the_line_is_right_after_a_command_on_several_lines(problems) -> None:
    text = fenced("shell", "$ dv index docs \\\n    --recursive\n$ dv status --old")
    assert problems(text) == ["6: status has no option --old"]


def test_an_option_is_checked_in_a_sentence_too(problems) -> None:
    text = "Start\nit.\n\nRun `duckdb-vectors mcp --manifest kb` or `mcp`.\n"
    (problem,) = problems(text)
    assert problem.startswith("4: mcp has no option --manifest")


def test_a_skipped_example_may_have_an_old_option(problems) -> None:
    text = "<!-- example: skip, removed since -->\n```shell\n$ dv index --old\n```\n"
    assert problems(text) == []
