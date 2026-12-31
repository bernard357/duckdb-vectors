"""Tests for the shared filter grammar (issue #129)."""

import duckdb
import pytest

from duckdb_vectors.filters import (
    FilterError,
    attribute_rows,
    compile_filters,
)


def test_attribute_rows_normalize_arrays_and_types():
    rows = attribute_rows(
        {"topics": ["sql", "duckdb"], "audience": "staff", "priority": 3, "ok": True}
    )
    assert ("$.topics[*]", "sql", 0.0, False, "string") in rows
    assert ("$.topics[*]", "duckdb", 0.0, False, "string") in rows
    assert ("$.audience", "staff", 0.0, False, "string") in rows
    assert ("$.priority", "3", 3.0, False, "number") in rows
    assert ("$.ok", "true", 0.0, True, "boolean") in rows


def test_eq_compares_typed_values():
    assert "a.num = 3" in compile_filters({"priority": {"eq": 3}})
    assert "a.value = 'staff'" in compile_filters({"audience": {"eq": "staff"}})
    assert "a.flag = TRUE" in compile_filters({"reviewed": {"eq": True}})
    assert "a.num = '3'" not in compile_filters({"priority": {"eq": "3"}})


def test_in_and_all_use_set_semantics():
    sql = compile_filters({"topics": {"in": ["sql", "duckdb"]}})
    assert "a.value IN ('sql', 'duckdb')" in sql
    all_sql = compile_filters({"topics": {"all": ["sql", "duckdb"]}})
    assert all_sql.count("chunk_id IN") == 2


CHUNKS = {
    "staff": {"audience": "staff", "topics": ["sql", "duckdb"], "priority": 3},
    "public": {"audience": "public", "topics": ["python"], "priority": 1},
    "flagged": {"reviewed": True, "code": "3"},
    "unflagged": {"reviewed": False, "code": 3},
}


def matching(filters):
    """The ids in ``CHUNKS`` that the compiled predicate selects."""
    rows = {chunk_id: attribute_rows(item) for chunk_id, item in CHUNKS.items()}
    known = {row[0] for items in rows.values() for row in items}
    with duckdb.connect() as con:
        con.execute("CREATE TABLE chunks (chunk_id TEXT)")
        con.execute(
            "CREATE TABLE chunk_attributes (chunk_id TEXT, path TEXT, value TEXT, "
            "num DOUBLE, flag BOOLEAN, type TEXT)"
        )
        for chunk_id, items in rows.items():
            con.execute("INSERT INTO chunks VALUES (?)", [chunk_id])
            for row in items:
                con.execute(
                    "INSERT INTO chunk_attributes VALUES (?, ?, ?, ?, ?, ?)",
                    [chunk_id, *row],
                )
        predicate = compile_filters(filters, known=known)
        found = con.execute(f"SELECT chunk_id FROM chunks WHERE {predicate}")
        return {chunk_id for (chunk_id,) in found.fetchall()}


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        pytest.param({"audience": {"ne": "staff"}}, {"public"}, id="ne-text"),
        pytest.param({"audience": {"nin": ["staff"]}}, {"public"}, id="nin-text"),
        pytest.param(
            {"audience": {"nin": ["staff", "public"]}}, set(), id="nin-every-value"
        ),
        pytest.param(
            {"audience": {"ne": "other"}}, {"staff", "public"}, id="ne-unused-value"
        ),
        # One matching element is enough to exclude a chunk.
        pytest.param({"topics": {"ne": "sql"}}, {"public"}, id="ne-list"),
        pytest.param({"topics": {"nin": ["sql", "go"]}}, {"public"}, id="nin-list"),
        pytest.param({"priority": {"ne": 3}}, {"public"}, id="ne-number"),
        pytest.param({"priority": {"nin": [3, 4]}}, {"public"}, id="nin-number"),
        pytest.param({"reviewed": {"ne": True}}, {"unflagged"}, id="ne-boolean"),
        pytest.param({"reviewed": {"nin": [True]}}, {"unflagged"}, id="nin-boolean"),
        pytest.param(
            {"audience": {"ne": "STAFF", "caseInsensitive": True}},
            {"public"},
            id="ne-case-insensitive",
        ),
        pytest.param(
            {"audience": {"nin": ["STAFF"], "caseInsensitive": True}},
            {"public"},
            id="nin-case-insensitive",
        ),
        pytest.param(
            {"audience": {"ne": "STAFF"}}, {"staff", "public"}, id="ne-case-sensitive"
        ),
        # The number 3 is not the string "3", so it differs from it.
        pytest.param({"code": {"ne": "3"}}, {"unflagged"}, id="ne-other-type"),
        pytest.param({"code": {"nin": [3]}}, {"flagged"}, id="nin-other-type"),
    ],
)
def test_negative_operators_exclude_matches_and_missing_keys(filters, expected):
    assert matching(filters) == expected


def test_exists_and_absence():
    present = compile_filters({"priority": {"exists": True}})
    absent = compile_filters({"priority": {"exists": False}})
    assert "NOT IN" not in present
    assert "NOT IN" in absent


def test_comparisons_are_numeric_for_numbers():
    sql = compile_filters({"priority": {"gte": 2}})
    assert "a.num >= 2" in sql
    assert "a.value" not in sql.split("AND")[-1]


def test_case_insensitive_text():
    sql = compile_filters({"audience": {"eq": "STAFF", "caseInsensitive": True}})
    assert "lower(a.value) = 'staff'" in sql


def test_unknown_operator_names_valid_ones():
    with pytest.raises(FilterError, match="valid operators"):
        compile_filters({"topics": {"regex": "sql"}})


def test_unknown_attribute_names_known_ones():
    with pytest.raises(FilterError, match="valid attributes"):
        compile_filters({"audiance": {"eq": "staff"}}, known={"audience", "topics"})


def test_empty_filters_are_rejected():
    with pytest.raises(FilterError, match="cannot be empty"):
        compile_filters({})


@pytest.mark.parametrize("value", ["O'Brien", "'; DROP TABLE chunks; --", "plain"])
def test_string_values_are_escaped(value):
    sql = compile_filters({"title": {"eq": value}})
    assert value.replace("'", "''") in sql


MIXED = {
    "text": {"x": "staff"},
    "digits": {"x": "3"},
    "number": {"x": 3},
    "one": {"x": 1},
    "flag": {"x": True},
    "other": {"x": "public"},
    "absent": {"y": "staff"},
}


def select_mixed(filters):
    """The ids in ``MIXED`` that the compiled predicate selects when executed."""
    with duckdb.connect() as con:
        con.execute("CREATE TABLE chunks (chunk_id TEXT)")
        con.execute(
            "CREATE TABLE chunk_attributes (chunk_id TEXT, path TEXT, value TEXT, "
            "num DOUBLE, flag BOOLEAN, type TEXT)"
        )
        for chunk_id, metadata in MIXED.items():
            con.execute("INSERT INTO chunks VALUES (?)", [chunk_id])
            for row in attribute_rows(metadata):
                con.execute(
                    "INSERT INTO chunk_attributes VALUES (?, ?, ?, ?, ?, ?)",
                    [chunk_id, *row],
                )
        found = con.execute(
            f"SELECT chunk_id FROM chunks WHERE {compile_filters(filters)}"
        )
        return {chunk_id for (chunk_id,) in found.fetchall()}


@pytest.mark.parametrize(
    ("constraint", "expected"),
    [
        pytest.param({"in": ["staff", 3]}, {"text", "number"}, id="text-first"),
        pytest.param({"in": [3, "staff"]}, {"text", "number"}, id="number-first"),
        pytest.param({"in": [True, 3]}, {"flag", "number"}, id="boolean-is-not-1"),
        pytest.param({"in": [1, "3"]}, {"one", "digits"}, id="number-is-not-text"),
        pytest.param(
            {"in": [3, "STAFF"], "caseInsensitive": True},
            {"text", "number"},
            id="case-insensitive",
        ),
        pytest.param({"all": ["staff", 3]}, set(), id="all"),
    ],
)
def test_mixed_lists_match_each_value_by_its_own_type(constraint, expected):
    assert select_mixed({"x": constraint}) == expected


@pytest.mark.parametrize("values", [["staff", 3], [3, "staff"], [3, "staff", True]])
def test_mixed_nin_excludes_each_value_by_its_own_type(values):
    separately = [select_mixed({"x": {"nin": [value]}}) for value in values]
    assert select_mixed({"x": {"nin": values}}) == set.intersection(*separately)


@pytest.mark.parametrize("operator", ["in", "nin", "all"])
def test_empty_lists_are_rejected(operator):
    with pytest.raises(FilterError, match=f"'{operator}' needs at least one value"):
        compile_filters({"x": {operator: []}})


# The surface of issue #170: documents, built-in fields and concepts.

STAMP = "2026-12-22 21:00:00"
PASSAGES = [
    # chunk, locator, position, title, stamp, metadata
    ("a0", "file://a.md", 0, "One", STAMP, {"topics": ["x"], "effort": 1}),
    ("a1", "file://a.md", 1, "Two", STAMP, {"topics": ["y"], "effort": 9}),
    ("b0", "file://b.md", 0, "One", "2026-12-22 22:00:00", {"topics": ["x"]}),
    ("b1", "file://b.md", 1, "Two", "2026-12-22 22:00:00", {"effort": 5}),
    ("c0", "file://c.md", 0, "One", "2026-12-23 00:00:00", {"title": "Alpha"}),
]
CONCEPTS = {f"kb:{name}": f"urn:kb:{name}" for name in ("top", "mid", "low", "other")}
# "low" has two parents, and "top" is under "low": a cycle.
EDGES = [("mid", "top"), ("low", "mid"), ("low", "top"), ("top", "low")]
SUBJECTS = [("a0", "low"), ("a1", "mid"), ("b0", "other")]


@pytest.fixture(scope="module")
def surface():
    with duckdb.connect() as con:
        con.execute(
            "CREATE TABLE chunks (chunk_id TEXT, locator TEXT, position INTEGER, "
            "title TEXT, stamped_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE chunk_attributes (chunk_id TEXT, path TEXT, value TEXT, "
            "num DOUBLE, flag BOOLEAN, type TEXT)"
        )
        con.execute(
            "CREATE TABLE concept_edges (from_iri TEXT, to_iri TEXT, kind TEXT)"
        )
        con.execute("CREATE TABLE chunk_subjects (chunk_id TEXT, iri TEXT)")
        for *columns, metadata in PASSAGES:
            con.execute("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)", columns)
            for row in attribute_rows(metadata):
                con.execute(
                    "INSERT INTO chunk_attributes VALUES (?, ?, ?, ?, ?, ?)",
                    [columns[0], *row],
                )
        for low, high in EDGES:
            con.execute(
                "INSERT INTO concept_edges VALUES (?, ?, 'broader')",
                [f"urn:kb:{low}", f"urn:kb:{high}"],
            )
        con.execute(
            "INSERT INTO concept_edges VALUES ('urn:kb:other', 'urn:kb:top', 'related')"
        )
        for chunk_id, name in SUBJECTS:
            con.execute(
                "INSERT INTO chunk_subjects VALUES (?, ?)", [chunk_id, f"urn:kb:{name}"]
            )
        yield con


def selected(con, filters, unit="chunk"):
    """The chunks, or the documents, that the predicate selects."""
    known = [
        row[0] for row in con.execute("SELECT path FROM chunk_attributes").fetchall()
    ]
    where = compile_filters(filters, known, unit=unit, fields=True, concepts=CONCEPTS)
    rows = con.execute(f"SELECT chunk_id, locator FROM chunks WHERE {where}").fetchall()
    if unit == "chunk":
        return {row[0] for row in rows}
    return {row[1].removeprefix("file://").removesuffix(".md") for row in rows}


@pytest.mark.requirement("170-mcp-data-surface", "FR-003", "FR-004")
@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"topics": {"eq": "x"}}, "ab"),
        ({"topics": "x"}, "ab"),
        ({"topics": {"all": ["x", "y"]}}, "a"),
        ({"topics": {"in": ["y", "z"]}}, "a"),
        ({"topics": {"ne": "y"}}, "b"),
        ({"topics": {"nin": ["y", "z"]}}, "b"),
        ({"topics": {"nin": ["y", 3]}}, "b"),
        ({"topics": {"exists": True}}, "ab"),
        ({"topics": {"exists": False}}, "c"),
        ({"topics": {"eq": "x"}, "effort": {"eq": 9}}, "a"),
        ({"effort": {"gt": 3, "lt": 7}}, "b"),
        ({"topics": {"eq": "X", "caseInsensitive": True}}, "ab"),
        ({"topics": {"ne": "Y", "caseInsensitive": True}}, "b"),
        ({"title": {"eq": "Two"}, "topics": {"eq": "x"}}, "ab"),
        ({"title": {"ne": "Two"}}, "c"),
    ],
)
def test_documents_match_as_a_whole(surface, filters, expected):
    assert selected(surface, filters, "document") == set(expected)


@pytest.mark.requirement("170-mcp-data-surface", "FR-003")
def test_every_chunk_of_a_matching_document_is_selected(surface):
    where = compile_filters({"topics": {"eq": "y"}}, ["$.topics[*]"], unit="document")
    rows = surface.execute(f"SELECT chunk_id FROM chunks WHERE {where}").fetchall()
    assert {row[0] for row in rows} == {"a0", "a1"}


@pytest.mark.requirement("170-mcp-data-surface", "FR-002")
@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"locator": {"in": ["file://a.md", "file://c.md"]}}, {"a0", "a1", "c0"}),
        ({"locator": {"prefix": "file://b"}}, {"b0", "b1"}),
        ({"locator": {"ne": "file://a.md"}}, {"b0", "b1", "c0"}),
        # A path without scheme, as ``clusters`` gives it.
        ({"locator": {"eq": "a.md"}}, {"a0", "a1"}),
        ({"locator": {"nin": ["a.md", "file://c.md"]}}, {"b0", "b1"}),
        ({"title": "One"}, {"a0", "b0", "c0"}),
        ({"title": {"contains": "TW", "caseInsensitive": True}}, {"a1", "b1"}),
        ({"title": {"eq": "Alpha"}}, set()),
        ({"$.title": {"eq": "Alpha"}}, {"c0"}),
        ({"position": {"gte": 1}}, {"a1", "b1"}),
        ({"position": {"nin": [1]}}, {"a0", "b0", "c0"}),
        ({"indexed_at": {"gte": "2026-12-22T22:00:00Z"}}, {"b0", "b1", "c0"}),
        ({"indexed_at": {"gte": "2026-12-22T22:00:00"}}, {"b0", "b1", "c0"}),
        ({"indexed_at": {"gt": "2026-12-22T23:00:00+01:00"}}, {"c0"}),
        ({"indexed_at": {"lt": "2026-12-22T22:00:00Z"}}, {"a0", "a1"}),
        ({"indexed_at": {"gte": "2026-12-23"}}, {"c0"}),
    ],
)
def test_built_in_fields(surface, filters, expected):
    assert selected(surface, filters) == expected


def test_built_in_fields_are_opt_in():
    known = ["$.title"]
    assert "a.path = '$.title'" in compile_filters({"title": {"eq": "Alpha"}}, known)
    with pytest.raises(FilterError, match="unknown attribute 'locator'"):
        compile_filters({"locator": {"eq": "file://a.md"}}, known)


def test_a_group_needs_no_option():
    """A filter copied from an MCP tool selects the same group (issue #181)."""
    asked = {"cluster_group": {"eq": "categories/1"}}
    known = ["$.topics[*]"]
    for unit in ("chunk", "document"):
        alone = compile_filters(asked, known, unit=unit, groups=["categories/1"])
        assert alone == compile_filters(
            asked, known, unit=unit, fields=True, groups=["categories/1"]
        )
    with pytest.raises(FilterError, match="there is no group yet"):
        compile_filters(asked, known)
    attribute = compile_filters({"$.cluster_group": {"eq": "x"}}, ["$.cluster_group"])
    assert "a.path = '$.cluster_group'" in attribute


@pytest.mark.parametrize(
    ("filters", "message"),
    [
        ({"locator": {"exists": True}}, "'exists'.*'locator'.*valid operators: .*eq"),
        ({"title": {"gt": "a"}}, "'gt'.*'title'"),
        ({"position": {"prefix": "1"}}, "'prefix'.*'position'"),
        ({"position": {"eq": "1"}}, "'position' takes a number"),
        ({"position": {"eq": True}}, "'position' takes a number"),
        ({"title": {"eq": 3}}, "'title' takes a text"),
        ({"locator": {"in": []}}, "at least one value"),
        ({"indexed_at": {"gte": "yesterday"}}, "'indexed_at' takes an ISO 8601 time"),
        ({"indexed_at": {"gte": 3}}, "'indexed_at' takes an ISO 8601 time"),
    ],
)
def test_a_built_in_field_refuses_what_it_cannot_compare(filters, message):
    with pytest.raises(FilterError, match=message):
        compile_filters(filters, ["$.topics[*]"], fields=True)


@pytest.mark.requirement("170-mcp-data-surface", "FR-006")
@pytest.mark.parametrize("name", ["kb:top", "urn:kb:top"])
def test_under_matches_a_branch_and_ends_on_a_cycle(surface, name):
    assert selected(surface, {"skos.subject": {"under": name}}) == {"a0", "a1"}
    assert selected(surface, {"skos.subject": {"under": name}}, "document") == {"a"}


@pytest.mark.requirement("170-mcp-data-surface", "FR-008")
def test_under_needs_a_known_concept():
    def refuse(filters, message, concepts=CONCEPTS):
        with pytest.raises(FilterError, match=message):
            compile_filters(filters, ["$.topics[*]"], concepts=concepts)

    refuse({"skos.subject": {"under": "kb:topp"}}, "unknown concept 'kb:topp'.*kb:top")
    refuse({"skos.subject": {"under": ["kb:top"]}}, "takes one concept id")
    refuse({"topics": {"under": "kb:top"}}, "'under' applies to 'skos.subject'")
    refuse({"skos.subject": {"under": "kb:top"}}, "index .* again", concepts=None)


@pytest.mark.requirement("170-mcp-data-surface", "FR-008")
def test_errors_give_the_closest_names_when_there_are_many():
    known = [f"$.attribute_{number:03}" for number in range(60)] + ["$.topics[*]"]
    with pytest.raises(FilterError) as caught:
        compile_filters({"topik": {"eq": "x"}}, known, fields=True)
    names = str(caught.value).partition("valid attributes: ")[2]
    assert names.startswith("topics, ")
    assert names.count(",") == 20 and names.endswith("and 47 more")


# --- Exact matches on the text (issue #191) -----------------------------------

TEXTS = {
    "code": "def compile_filters(x):\n    return my_compile_filters(x)",
    "accents": "Un ÉTÉ à Zürich, l'été.",
    "lines": "first line\nsecond line",
    "option": r"run --no-index in C:\temp, 100% of 'it'",
}


@pytest.fixture(scope="module")
def written():
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE chunks (chunk_id TEXT, locator TEXT, title TEXT, text TEXT)"
    )
    con.execute(
        "CREATE TABLE chunk_attributes "
        "(chunk_id TEXT, path TEXT, value TEXT, num DOUBLE, flag BOOLEAN, type TEXT)"
    )
    for name, text in TEXTS.items():
        con.execute(
            "INSERT INTO chunks VALUES (?, ?, 'Title', ?)",
            [name, f"file://{name}.md", text],
        )
        for row in attribute_rows({"text": f"about {name}", "size": len(name)}):
            con.execute(
                "INSERT INTO chunk_attributes VALUES (?, ?, ?, ?, ?, ?)", [name, *row]
            )
    return con


def found(con, filters) -> set[str]:
    where = compile_filters(filters, ["$.text", "$.size"], fields=True)
    rows = con.execute(f"SELECT chunk_id FROM chunks WHERE {where}").fetchall()
    return {row[0] for row in rows}


@pytest.mark.requirement("191-exact-matches", "FR-001", "FR-002")
@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"text": {"contains": "compile_filters"}}, {"code"}),
        ({"text": {"contains": "COMPILE", "caseInsensitive": True}}, {"code"}),
        ({"text": {"contains": "it'"}}, {"option"}),
        ({"text": {"contains": "C:\\temp, 100%"}}, {"option"}),
        ({"text": {"contains": "nowhere"}}, set()),
        ({"text": {"matches": r"\bcompile_filters\("}}, {"code"}),
        ({"text": {"matches": "Zürich|--no-[a-z]+"}}, {"accents", "option"}),
        ({"text": {"matches": "'it'"}}, {"option"}),
        ({"text": {"matches": "zürich"}}, set()),
        ({"text": {"matches": "zÜRICH", "caseInsensitive": True}}, {"accents"}),
        # The option of the engine, not a lowercase copy: \W is not \w.
        ({"text": {"matches": r"^\W", "caseInsensitive": True}}, set()),
        ({"text": {"contains": "line", "matches": "^second"}}, set()),
        ({"text": {"contains": "line", "matches": "(?m)^second"}}, {"lines"}),
        ({"locator": {"matches": r"(code|lines)\.md$"}}, {"code", "lines"}),
        ({"title": {"matches": "^T"}, "text": {"contains": "ÉTÉ"}}, {"accents"}),
        ({"$.text": {"matches": "^about (code|lines)$"}}, {"code", "lines"}),
        ({"$.text": {"matches": "^ABOUT C", "caseInsensitive": True}}, {"code"}),
        ({"size": {"matches": "4"}}, set()),
    ],
)
def test_strings_and_expressions_select_by_the_text(written, filters, expected):
    assert found(written, filters) == expected


def test_the_text_of_a_chunk_needs_the_built_in_fields():
    assert "a.path = '$.text'" in compile_filters({"text": "x"}, ["$.text"])


def test_conditions_on_one_field_share_one_scan():
    """The string removes most chunks before the expression runs."""
    where = compile_filters(
        {"text": {"matches": "a.b", "contains": "ab"}, "locator": {"prefix": "file"}},
        fields=True,
    )
    assert where.count("SELECT") == 1
    assert where.index("contains(") < where.index("regexp_matches(")


# What the documentation tells agents: a new DuckDB must not change it unnoticed.
@pytest.mark.requirement("191-exact-matches", "FR-002")
@pytest.mark.parametrize(
    ("expression", "text", "expected"),
    [
        ("ab", "xaby", True),
        ("^b", "a\nb", False),
        ("(?m)^b", "a\nb", True),
        ("a$", "a\nb", False),
        ("a.b", "a\nb", False),
        ("(?s)a.b", "a\nb", True),
        (r"^\w$", "é", False),
        (r"^\p{L}$", "é", True),
        (r"\bété\b", "un été ici", False),
        (r"\bindex\b", "--no-index", True),
        (r"\bcompile_filters\b", "my_compile_filters", False),
        ("(?i)abc", "ABC", True),
        ("a+?b", "aab", True),
        ("(?P<name>a)", "a", True),
    ],
)
def test_the_engine_behaves_as_documented(expression, text, expected):
    con = duckdb.connect()
    con.execute("CREATE TABLE chunks AS SELECT 'a' AS chunk_id, ? AS text", [text])
    where = compile_filters({"text": {"matches": expression}}, fields=True)
    row = con.execute(f"SELECT count(*) FROM chunks WHERE {where}").fetchone()
    assert row == (int(expected),)


@pytest.mark.requirement("191-exact-matches", "FR-004")
@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("a(?=b)", r"lookahead '\(\?='.*not supported.*wider"),
        ("a(?!b)", r"lookahead '\(\?!'.*not supported"),
        ("(?<=a)b", r"lookbehind.*'\(\?<'.*not supported"),
        ("(?<n>a)", r"'\(\?P<name>"),
        (r"(a)\1", r"backreference '\\1'.*not supported"),
        ("a++", r"'\+\+'.*not supported.*one"),
        ("(?>a)", r"atomic group '\(\?>'.*not supported"),
        ("a{1001}", "1,000"),
        ("(a", r"missing \).*backslash.*'contains'"),
        ("[a", r"\]"),
        (r"\Z", r"'\\Z'"),
        ("*a", r"'\*'"),
        ("", "empty"),
        (3, "takes a text"),
    ],
)
def test_a_refused_expression_says_what_to_do(expression, message):
    for name in ("text", "$.text"):
        with pytest.raises(FilterError, match=message) as caught:
            compile_filters({name: {"matches": expression}}, ["$.text"], fields=True)
        assert "Invalid Input Error" not in str(caught.value)


def test_matches_does_not_apply_to_a_number_field():
    with pytest.raises(FilterError, match="'matches'.*'position'"):
        compile_filters({"position": {"matches": "1"}}, fields=True)
