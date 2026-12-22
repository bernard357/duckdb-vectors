"""The shared filter contract for the MCP tools and the SDK.

A filter is an AND of attributes, and each attribute is an AND of operator
constraints. Values are typed and never coerced: a string ``"3"`` does not match
the number ``3``. Array attributes are sets: one row per element is stored in
``chunk_attributes``, so ``eq`` matches any element and ``all`` requires every
value. A missing attribute never matches ``ne`` or ``nin``; use
``exists: false`` for absence.

The compiler emits a SQL predicate over ``chunk_id``. Paths and values are
validated and quoted before they reach SQL; operators come from a closed set.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from pydantic import RootModel, ValidationError, field_validator

OPERATORS = frozenset(
    {
        "eq",
        "ne",
        "in",
        "nin",
        "all",
        "exists",
        "gt",
        "gte",
        "lt",
        "lte",
        "prefix",
        "contains",
        "type",
        "caseInsensitive",
    }
)
_LIST_OPERATORS = frozenset({"in", "nin", "all"})
_ORDER_OPERATORS = frozenset({"gt", "gte", "lt", "lte"})
_TEXT_OPERATORS = frozenset({"prefix", "contains"})
_SQL_OPERATORS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}

_PATH = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*(?:\[\*\])?$")


class FilterError(ValueError):
    """An invalid filter, with a message that names the valid alternative."""


class Constraint(RootModel[dict[str, Any]]):
    """One attribute's operators, e.g. ``{"in": ["sql", "duckdb"]}``."""

    @field_validator("root")
    @classmethod
    def _known_operators(cls, value: dict[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(value) - OPERATORS)
        if unknown:
            raise FilterError(
                f"unknown operator(s) {', '.join(unknown)}; "
                f"valid operators: {', '.join(sorted(OPERATORS))}"
            )
        if not set(value) - {"caseInsensitive"}:
            raise FilterError("a constraint needs at least one operator")
        return value


class Filters(RootModel[dict[str, Constraint]]):
    """A mapping from attribute path to its constraints."""

    @field_validator("root")
    @classmethod
    def _known_paths(cls, value: dict[str, Constraint]) -> dict[str, Constraint]:
        for path in value:
            if not _PATH.fullmatch(path):
                raise FilterError(
                    f"invalid attribute path {path!r}; use dotted names such as "
                    "'topics' or 'document.title'"
                )
        return value


def attribute_rows(
    metadata: Mapping[str, Any],
) -> list[tuple[str, str, float, bool, str]]:
    """The scalar leaves of ``metadata`` as ``chunk_attributes`` rows.

    Paths match the ``kb_annotations`` view: array indices become ``[*]``.
    Values are stored as text; numbers and booleans keep a typed column so
    comparisons never coerce across types. ``None`` leaves are skipped: they
    carry no value to match and no presence worth reporting.
    """

    def walk(value: Any, path: str) -> Iterator[tuple[str, str, float, bool, str]]:
        if isinstance(value, dict):
            for key, item in value.items():
                yield from walk(item, f"{path}.{key}")
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from walk(item, f"{path}[*]")
        elif value is not None:
            if isinstance(value, bool):
                yield path, str(value).lower(), 0.0, value, "boolean"
            elif isinstance(value, (int, float)):
                yield path, str(value), float(value), False, "number"
            elif isinstance(value, (datetime.date, datetime.datetime)):
                yield path, value.isoformat(), 0.0, False, "string"
            else:
                yield path, str(value), 0.0, False, "string"

    return [row for row in walk(metadata, "$")]


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise FilterError(f"unsupported value {value!r}; use a string, number or boolean")


def _column(value: Any) -> str:
    if isinstance(value, bool):
        return "a.flag"
    if isinstance(value, (int, float)):
        return "a.num"
    return "a.value"


def _type_guard(value: Any, case_insensitive: bool) -> str:
    if isinstance(value, bool):
        return "a.type = 'boolean'"
    if isinstance(value, (int, float)):
        return "a.type = 'number'"
    if case_insensitive:
        return "a.type = 'string'"
    return "a.type IN ('string', 'date')"


def _compare(operator: str, value: Any, column: str) -> str:
    # ``ne`` selects the equal values too: the caller excludes their chunks.
    if operator in {"eq", "ne"}:
        return f"{column} = {_literal(value)}"
    if operator in _ORDER_OPERATORS:
        return f"{column} {_SQL_OPERATORS[operator]} {_literal(value)}"
    if operator == "prefix":
        return f"starts_with({column}, {_literal(value)})"
    if operator == "contains":
        return f"contains({column}, {_literal(value)})"
    raise FilterError(f"operator {operator!r} cannot compare values")


def _values(operator: str, value: Any) -> list[Any]:
    if operator in _LIST_OPERATORS:
        if not isinstance(value, (list, tuple)):
            raise FilterError(f"operator {operator!r} takes a list of values")
        if not value:
            raise FilterError(f"operator {operator!r} needs at least one value")
        return list(value)
    return [value]


def _predicate(
    path: str,
    operator: str,
    value: Any,
    case_insensitive: bool,
    known: set[str] | None = None,
) -> str:
    """One SQL predicate over ``chunk_id`` for one operator."""
    if path.startswith("$."):
        target = path
    else:
        target = "$." + path
        if known and target + "[*]" in known and target not in known:
            target += "[*]"
    base = f"a.path = {_literal(target)}"
    if operator == "exists":
        if not isinstance(value, bool):
            raise FilterError("operator 'exists' takes true or false")
        subquery = f"SELECT chunk_id FROM chunk_attributes AS a WHERE {base}"
        return f"chunk_id IN ({subquery})" if value else f"chunk_id NOT IN ({subquery})"
    if operator == "type":
        if not isinstance(value, str):
            raise FilterError("operator 'type' takes a type name such as 'number'")
        subquery = (
            "SELECT chunk_id FROM chunk_attributes AS a "
            f"WHERE {base} AND a.type = {_literal(value)}"
        )
        return f"chunk_id IN ({subquery})"

    values = _values(operator, value)
    if operator == "all":
        return " AND ".join(
            _predicate(path, "eq", item, case_insensitive, known) for item in values
        )
    if operator == "exists":  # pragma: no cover - handled above
        raise AssertionError
    by_type: dict[str, list[Any]] = {}
    for item in values:
        by_type.setdefault(_column(item), []).append(item)
    if len(by_type) > 1:
        # Each type has its own column, so a mixed list is one predicate per type.
        return (" AND " if operator == "nin" else " OR ").join(
            _predicate(path, operator, group, case_insensitive, known)
            for group in by_type.values()
        )

    column = _column(values[0])
    guard = _type_guard(values[0], case_insensitive)
    if case_insensitive and isinstance(values[0], str):
        column, guard = f"lower({column})", "a.type = 'string'"
    lowered = [
        value.lower() if case_insensitive and isinstance(value, str) else value
        for value in values
    ]
    quoted = [_literal(value) for value in lowered]
    if operator in {"in", "nin"}:
        condition = f"{column} IN ({', '.join(quoted)})"
    else:
        condition = _compare(operator, lowered[0], column)
        if len(quoted) != 1:
            raise FilterError(f"operator {operator!r} takes one value")
    subquery = (
        "SELECT chunk_id FROM chunk_attributes AS a "
        f"WHERE {base} AND {guard} AND {condition}"
    )
    present = f"chunk_id IN (SELECT chunk_id FROM chunk_attributes AS a WHERE {base})"
    if operator in {"ne", "nin"}:
        # The subquery selects the chunks to exclude, so that one matching
        # element excludes a list. Missing keys never match a negative condition.
        return f"{present} AND chunk_id NOT IN ({subquery})"
    return f"chunk_id IN ({subquery})"


def compile_filters(
    filters: Mapping[str, Any] | Filters | None,
    known: Iterable[str] | None = None,
    strict: bool = True,
) -> str:
    """Return a SQL predicate over ``chunk_id``, or ``''`` for no filter.

    ``known`` is the set of attribute paths the index actually carries: it
    tells that ``topics`` is a list, stored as ``topics[*]``. An unknown path
    raises a corrective error naming the valid ones, unless ``strict`` is
    false: it then matches as an absent attribute. When ``known`` is omitted,
    any syntactically valid dotted path is accepted, and a list attribute
    matches only when written with ``[*]``.
    """
    if filters is None:
        return ""
    # The SDK's convenience filter accepts ``{"kind": "keep"}`` as shorthand
    # for ``{"kind": {"eq": "keep"}}``; keep that contract alongside the MCP
    # operator form.
    if isinstance(filters, Mapping) and not isinstance(filters, Filters):
        filters = {
            key: value if isinstance(value, Mapping) else {"eq": value}
            for key, value in filters.items()
        }
    try:
        model = (
            filters if isinstance(filters, Filters) else Filters.model_validate(filters)
        )
    except ValidationError as error:
        raise FilterError(error.errors()[0]["msg"]) from error
    if not model.root:
        raise FilterError(
            "filters cannot be empty; omit filters for an unfiltered search or count"
        )
    available = set(known) if known is not None else None
    if available is not None and strict:
        normalized = {item.removeprefix("$.").removesuffix("[*]") for item in available}
        for path in model.root:
            if path.removeprefix("$.").removesuffix("[*]") not in normalized:
                raise FilterError(
                    f"unknown attribute {path!r}; valid attributes: "
                    + ", ".join(sorted(normalized))
                )
    clauses: list[str] = []
    for path, constraint in model.root.items():
        case_insensitive = bool(constraint.root.get("caseInsensitive", False))
        for operator, value in constraint.root.items():
            if operator == "caseInsensitive":
                continue
            clauses.append(
                _predicate(path, operator, value, case_insensitive, available)
            )
    return " AND ".join(f"({clause})" for clause in clauses)
