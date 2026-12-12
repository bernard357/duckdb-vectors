"""Tests for the shared filter grammar (issue #129)."""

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


def test_negative_operators_exclude_missing_keys():
    sql = compile_filters({"audience": {"ne": "staff"}})
    assert "chunk_id IN (" in sql
    assert "chunk_id NOT IN (" in sql
    assert "NOT IN" in compile_filters({"topics": {"nin": ["sql"]}})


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
