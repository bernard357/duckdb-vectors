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
