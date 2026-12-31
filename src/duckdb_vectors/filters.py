"""The shared filter contract for the MCP tools and the SDK.

A filter is an AND of attributes, and each attribute is an AND of operator
constraints. Values are typed and never coerced: a string ``"3"`` does not match
the number ``3``. Array attributes are sets: one row per element is stored in
``chunk_attributes``, so ``eq`` matches any element and ``all`` requires every
value. A missing attribute never matches ``ne`` or ``nin``; use
``exists: false`` for absence.

The name ``cluster_group`` is always a group of a saved draft. Two extensions
are opt-in, so that the SDK keeps its results. Built-in fields (``text``,
``locator``, ``title``, ``position``, ``indexed_at``) are columns of the chunks. The
unit ``document`` matches whole documents: a document has the values of all its
chunks, and a negative condition means that none has it.

The compiler emits a SQL predicate over ``chunk_id``, or over ``locator`` for
documents, to use in the ``WHERE`` of a query on ``chunks``. Paths and values are
validated and quoted before they reach SQL; operators come from a closed set.
"""

from __future__ import annotations

import datetime
import difflib
import re
from collections.abc import Iterable, Iterator, Mapping
from functools import lru_cache
from typing import Any, Literal

import duckdb
from pydantic import RootModel, ValidationError, field_validator

from duckdb_vectors.extensions import connect
from duckdb_vectors.locator import as_locator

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
        "matches",
        "type",
        "under",
        "caseInsensitive",
    }
)
_LIST_OPERATORS = frozenset({"in", "nin", "all"})
_ORDER_OPERATORS = frozenset({"gt", "gte", "lt", "lte"})
# The function of each one. An expression comes last: it is the slowest, and the
# strings beside it leave it fewer chunks to read.
_TEXT_FUNCTIONS = {
    "prefix": "starts_with",
    "contains": "contains",
    "matches": "regexp_matches",
}
_TEXT_OPERATORS = frozenset(_TEXT_FUNCTIONS)
_SQL_OPERATORS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}

# The built-in fields: the column of ``chunks`` and the kind of its values.
FIELDS = {
    "text": ("text", "text"),
    "locator": ("locator", "text"),
    "title": ("title", "text"),
    "position": ("position", "number"),
    "indexed_at": ("stamped_at", "time"),
    # Not a column: the members of a group are in their own table.
    "cluster_group": ("", "group"),
}
_EQUALITY = frozenset({"eq", "ne", "in", "nin"})
_FIELD_OPERATORS = {
    "text": _EQUALITY | _TEXT_OPERATORS,
    "number": _EQUALITY | _ORDER_OPERATORS,
    "time": _EQUALITY | _ORDER_OPERATORS,
    "group": _EQUALITY,
}
GROUP = "cluster_group"
SUBJECT_PATH = "skos.subject"
_MAX_NAMES = 20

# Dotted names as people write them in front matter: letters of any language,
# spaces inside a name, and ``[*]`` for the items of a list.
_PATH = re.compile(r"^(?:\$\.)?[^\W\d](?:[\w .-]|\[\*\])*$")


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


def refused_expression(reason: str) -> str:
    """What to do about an expression that DuckDB refuses, from its message.

    The TypeScript SDK gives the same texts.
    """
    reason = reason.partition("Invalid Input Error: ")[2] or reason
    kind, _, part = reason.partition(": ")
    as_text = "put a backslash before it to find it as text, or use 'contains'"
    wider = "match a wider pattern, or add a condition 'contains'"
    if part in {"(?=", "(?!"}:
        return f"lookahead '{part}' is not supported by 'matches': {wider}"
    if part == "(?<":
        return (
            f"lookbehind '(?<' is not supported by 'matches': {wider}. "
            "A group with a name is written '(?P<name>...)'"
        )
    if part == "(?>":
        return "atomic group '(?>' is not supported by 'matches': write '(?:...)'"
    if kind == "invalid perl operator":
        return (
            f"'{part}' is not supported by 'matches': the options are '(?i)', "
            "'(?m)' and '(?s)'"
        )
    if kind == "invalid escape sequence":
        if part[1:].isdigit():
            return (
                f"backreference '{part}' is not supported by 'matches': write the "
                "repeated text, or match a wider pattern"
            )
        return (
            f"'{part}' is not an escape of 'matches': to find it as text, use "
            "'contains'"
        )
    if kind == "bad repetition operator":
        return (
            f"'{part}' is not supported by 'matches': keep one repetition, as in 'a+'"
        )
    if kind == "invalid repetition size":
        return f"'{part}' is too large for 'matches': 1,000 repetitions at most"
    if kind == "no argument for repetition operator":
        return f"'{part}' has nothing to repeat in 'matches': {as_text}"
    if kind in {"missing )", "unexpected )", "missing ]"}:
        sign = "[" if kind == "missing ]" else "( or )"
        return f"{kind} in the expression of 'matches': for the sign {sign}, {as_text}"
    return (
        f"'matches' cannot read the expression, {reason}: to find a text, use "
        "'contains'"
    )


@lru_cache(maxsize=256)
def _expression(value: str) -> str:
    """An expression that DuckDB accepts, checked before the query that uses it."""
    if not value:
        raise FilterError("operator 'matches' takes an expression that is not empty")
    with connect() as con:
        try:
            con.execute("SELECT regexp_matches('', ?)", [value])
        except duckdb.InvalidInputException as error:
            raise FilterError(refused_expression(str(error))) from error
    return value


def _text_condition(
    operator: str, column: str, value: Any, case_insensitive: bool
) -> str:
    """A condition on a text: how it starts, what it contains or matches."""
    if not isinstance(value, str):
        raise FilterError(f"operator {operator!r} takes a text, not {value!r}")
    if operator == "matches":
        # Never in lowercase, which would turn ``W`` classes into ``w`` ones.
        option = ", 'i'" if case_insensitive else ""
        return f"regexp_matches({column}, {_literal(_expression(value))}{option})"
    quoted = _literal(value)
    if case_insensitive:
        column, quoted = f"lower({column})", f"lower({quoted})"
    return f"{_TEXT_FUNCTIONS[operator]}({column}, {quoted})"


def _compare(operator: str, value: Any, column: str) -> str:
    # ``ne`` selects the equal values too: the caller excludes their chunks.
    if operator in {"eq", "ne"}:
        return f"{column} = {_literal(value)}"
    if operator in _ORDER_OPERATORS:
        return f"{column} {_SQL_OPERATORS[operator]} {_literal(value)}"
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
    merged: bool = False,
) -> str:
    """One SQL predicate over ``chunk_id`` for one operator.

    ``merged`` matches an attribute under both paths when some documents hold
    one value and others a list.
    """
    if path.startswith("$."):
        target = path
    else:
        target = "$." + path
        if known and target + "[*]" in known and target not in known:
            target += "[*]"
    base = f"a.path = {_literal(target)}"
    if merged and known and {target, target + "[*]"} <= known:
        base = f"a.path IN ({_literal(target)}, {_literal(target + '[*]')})"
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
            _predicate(path, "eq", item, case_insensitive, known, merged)
            for item in values
        )
    if operator == "exists":  # pragma: no cover - handled above
        raise AssertionError
    by_type: dict[str, list[Any]] = {}
    for item in values:
        by_type.setdefault(_column(item), []).append(item)
    if len(by_type) > 1:
        # Each type has its own column, so a mixed list is one predicate per type.
        return (" AND " if operator == "nin" else " OR ").join(
            _predicate(path, operator, group, case_insensitive, known, merged)
            for group in by_type.values()
        )

    if operator in _TEXT_OPERATORS:
        guard = _type_guard("", case_insensitive)
        condition = _text_condition(operator, "a.value", value, case_insensitive)
        return (
            "chunk_id IN (SELECT chunk_id FROM chunk_attributes AS a "
            f"WHERE {base} AND {guard} AND {condition})"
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


def closest(name: str, valid: Iterable[str]) -> str:
    """The valid names as a list; the closest to ``name`` first when many."""
    names = sorted(set(valid))
    if len(names) <= _MAX_NAMES:
        return ", ".join(names)

    def distance(item: str) -> float:
        return -difflib.SequenceMatcher(None, name.lower(), item.lower()).ratio()

    shown = sorted(names, key=distance)[:_MAX_NAMES]
    return ", ".join(shown) + f", and {len(names) - _MAX_NAMES} more"


def _field_literal(name: str, kind: str, value: Any) -> str:
    if kind == "text":
        if not isinstance(value, str):
            raise FilterError(f"{name!r} takes a text, not {value!r}")
        return _literal(value)
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise FilterError(f"{name!r} takes a number, not {value!r}")
        return _literal(value)
    try:
        moment = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise FilterError(
            f"{name!r} takes an ISO 8601 time such as '2026-12-22T21:00:00Z', "
            f"not {value!r}"
        ) from error
    if moment.tzinfo is not None:
        moment = moment.astimezone(datetime.UTC).replace(tzinfo=None)
    return f"TIMESTAMP '{moment.isoformat(sep=' ')}'"


def _field_condition(
    name: str, operator: str, value: Any, case_insensitive: bool
) -> str:
    """The SQL condition on ``chunks`` for one operator on a built-in field."""
    column, kind = FIELDS[name]
    if operator not in _FIELD_OPERATORS[kind]:
        raise FilterError(
            f"operator {operator!r} does not apply to {name!r}; "
            f"valid operators: {', '.join(sorted(_FIELD_OPERATORS[kind]))}"
        )
    if operator in _TEXT_OPERATORS:
        return _text_condition(operator, column, value, case_insensitive)
    values = _values(operator, value)
    if name == "locator" and operator in _EQUALITY:
        # ``clusters`` gives the path of a file without its scheme.
        values = [as_locator(v) if isinstance(v, str) else v for v in values]
    quoted = [_field_literal(name, kind, item) for item in values]
    if case_insensitive and kind == "text":
        column = f"lower({column})"
        quoted = [f"lower({item})" for item in quoted]
    if operator in _ORDER_OPERATORS:
        return f"{column} {_SQL_OPERATORS[operator]} {quoted[0]}"
    negation = "NOT " if operator in {"ne", "nin"} else ""
    return f"{column} {negation}IN ({', '.join(quoted)})"


def _on_chunks(conditions: Iterable[str]) -> str:
    """One predicate over ``chunk_id``, so one scan, for conditions on the fields."""
    ordered = sorted(conditions, key=lambda item: item.startswith("regexp_matches("))
    return f"chunk_id IN (SELECT chunk_id FROM chunks WHERE {' AND '.join(ordered)})"


def section_key(alias: str) -> str:
    """The SQL text that names the section of a chunk: its path, or its page."""
    return (
        f"coalesce({alias}.metadata ->> '$.section_path', "
        f"{alias}.metadata ->> '$.page', '')"
    )


def _group_predicate(operator: str, value: Any, groups: Iterable[str] | None) -> str:
    """The chunks of one or several groups of a draft."""
    if operator not in _FIELD_OPERATORS["group"]:
        raise FilterError(
            f"operator {operator!r} does not apply to 'cluster_group'; "
            f"valid operators: {', '.join(sorted(_FIELD_OPERATORS['group']))}"
        )
    known = set(groups or ())
    if not known:
        raise FilterError("there is no group yet: call cluster_chunks first")
    pairs = []
    for item in _values(operator, value):
        if item not in known:
            raise FilterError(
                f"unknown group {item!r}; valid groups: {closest(str(item), known)}"
            )
        draft, number = item.rsplit("/", 1)
        pairs.append(f"({_literal(draft)}, {int(number)})")
    negation = "NOT " if operator in {"ne", "nin"} else ""
    return (
        f"chunk_id {negation}IN (SELECT chunk_id FROM cluster_members "
        f"WHERE (draft, number) IN ({', '.join(pairs)}))"
    )


def _under_predicate(path: str, value: Any, concepts: Mapping[str, str] | None) -> str:
    """The chunks about a concept or a narrower one, at any depth.

    ``UNION`` drops the concepts already seen, so a cycle ends.
    """
    if path.removeprefix("$.").removesuffix("[*]") != SUBJECT_PATH:
        raise FilterError(
            f"operator 'under' applies to {SUBJECT_PATH!r}, not to {path!r}"
        )
    if not isinstance(value, str):
        raise FilterError("operator 'under' takes one concept id")
    if concepts is None:
        raise FilterError(
            "operator 'under' needs the concepts of a SKOS scheme, and the index "
            "has none: set a scheme, or index the knowledge base again if an "
            "earlier release wrote it"
        )
    iri = concepts.get(value, value if value in concepts.values() else None)
    if iri is None:
        raise FilterError(
            f"unknown concept {value!r}; valid concepts: {closest(value, concepts)}"
        )
    return (
        "chunk_id IN (WITH RECURSIVE branch(iri) AS ("
        f"SELECT {_literal(iri)} UNION SELECT e.from_iri FROM concept_edges AS e "
        "JOIN branch ON e.to_iri = branch.iri WHERE e.kind = 'broader') "
        "SELECT chunk_id FROM chunk_subjects WHERE iri IN (SELECT iri FROM branch))"
    )


def _documents(predicate: str) -> str:
    """The locators of the chunks that match ``predicate``."""
    return f"(SELECT locator FROM chunks WHERE {predicate})"


def compile_filters(
    filters: Mapping[str, Any] | Filters | None,
    known: Iterable[str] | None = None,
    strict: bool = True,
    *,
    unit: Literal["chunk", "document"] = "chunk",
    fields: bool = False,
    concepts: Mapping[str, str] | None = None,
    groups: Iterable[str] | None = None,
) -> str:
    """Return a SQL predicate over ``chunk_id``, or ``''`` for no filter.

    ``known`` is the set of attribute paths the index actually carries: it
    tells that ``topics`` is a list, stored as ``topics[*]``. An unknown path
    raises a corrective error naming the valid ones, unless ``strict`` is
    false: it then matches as an absent attribute. When ``known`` is omitted,
    any syntactically valid dotted path is accepted, and a list attribute
    matches only when written with ``[*]``.

    With ``unit="document"``, the predicate is over ``locator`` and selects
    every chunk of the documents that match as a whole. Each attribute may be
    matched by another chunk, and so may each value of ``all``; the other
    positive operators of one attribute hold together in one chunk.

    With ``fields``, the names of :data:`FIELDS` are the built-in fields, and
    ``$.title`` is the attribute. ``concepts`` maps the concept ids to their
    IRIs, for the operator ``under``. ``groups`` holds the group ids of the
    drafts, for ``cluster_group``, which needs no ``fields``: the attribute with
    this name is ``$.cluster_group``.
    """
    if filters is None:
        return ""

    def built_in(path: str) -> bool:
        return path == GROUP or (fields and path in FIELDS)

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
        for path, constraint in model.root.items():
            if built_in(path):
                continue
            if set(constraint.root) == {"under"}:
                continue  # answered by the graph tables, even for an unused scheme
            if path.removeprefix("$.").removesuffix("[*]") not in normalized:
                valid = normalized | set(FIELDS) if fields else normalized
                raise FilterError(
                    f"unknown attribute {path!r}; valid attributes: "
                    + closest(path, valid)
                )

    def predicate(path: str, operator: str, value: Any, lowered: bool) -> str:
        if operator == "under":
            return _under_predicate(path, value, concepts)
        if path == GROUP:
            return _group_predicate(operator, value, groups)
        if fields and path in FIELDS:
            return _on_chunks([_field_condition(path, operator, value, lowered)])
        return _predicate(path, operator, value, lowered, available, merged=fields)

    clauses: list[str] = []
    on_chunks: list[str] = []
    for path, constraint in model.root.items():
        lowered = bool(constraint.root.get("caseInsensitive", False))
        field = fields and path in FIELDS and path != GROUP
        together: list[str] = []
        same_chunk: list[str] = []
        for operator, value in constraint.root.items():
            if operator == "caseInsensitive":
                continue
            if field and (unit == "chunk" or operator not in {"ne", "nin"}):
                condition = _field_condition(path, operator, value, lowered)
                (on_chunks if unit == "chunk" else same_chunk).append(condition)
                continue
            clause = predicate(path, operator, value, lowered)
            if unit == "chunk":
                clauses.append(clause)
            elif operator == "all":
                clauses += [
                    f"locator IN {_documents(predicate(path, 'eq', item, lowered))}"
                    for item in value
                ]
            elif operator in {"ne", "nin"}:
                same = "eq" if operator == "ne" else "in"
                excluded = _documents(predicate(path, same, value, lowered))
                if not built_in(path):  # a built-in field has a value
                    present = _documents(predicate(path, "exists", True, lowered))
                    clauses.append(f"locator IN {present}")
                clauses.append(f"locator NOT IN {excluded}")
            elif operator == "exists" and not value:
                present = _documents(predicate(path, "exists", True, lowered))
                clauses.append(f"locator NOT IN {present}")
            else:
                together.append(f"({clause})")
        if same_chunk:
            together.append(f"({_on_chunks(same_chunk)})")
        if together:
            clauses.append(f"locator IN {_documents(' AND '.join(together))}")
    if on_chunks:
        clauses.append(_on_chunks(on_chunks))
    return " AND ".join(f"({clause})" for clause in clauses)
