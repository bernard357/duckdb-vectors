"""The scheme-prefixed locators: parsing, canonical form and edge cases."""

import pytest

from duckdb_vectors.locator import (
    Locator,
    LocatorError,
    canonicalize,
    for_path,
    is_file,
    is_memory,
    parse,
    path_of,
    scheme_of,
    validate,
)


@pytest.mark.parametrize(
    ("value", "scheme", "path"),
    [
        ("file://faq/billing.md", "file", "faq/billing.md"),
        ("memory://skills/rotate-keys", "memory", "skills/rotate-keys"),
        ("file://docs/guide.pdf", "file", "docs/guide.pdf"),
        ("memory://session/42/notes", "memory", "session/42/notes"),
    ],
)
def test_parse_splits_a_locator_into_scheme_and_path(value, scheme, path):
    locator = parse(value)
    assert locator == Locator(scheme, path)
    assert locator.scheme == scheme
    assert locator.path == path
    assert str(locator) == value


def test_canonicalize_collapses_a_doubled_colon():
    assert canonicalize("file:://a/b.md") == "file://a/b.md"
    assert parse("file:://a/b.md") == Locator("file", "a/b.md")


def test_canonicalize_is_idempotent():
    once = canonicalize("  memory:://a/b.md ")
    assert canonicalize(once) == once == "memory://a/b.md"


def test_a_backslash_is_opaque_not_a_separator():
    assert parse("file://a\\b.md").path == "a\\b.md"


def test_the_path_is_not_percent_decoded():
    assert parse("file://a%20b.md").path == "a%20b.md"


def test_the_path_is_case_sensitive():
    value = "file://Guides/Getting Started.md"
    assert parse(value).path == "Guides/Getting Started.md"


def test_a_colon_and_hash_stay_in_the_path():
    assert parse("memory://legacy/faq:3").path == "legacy/faq:3"


@pytest.mark.parametrize(
    "value",
    [
        "faq/billing.md",
        "file:a/b.md",
        "http://a/b.md",
        "FILE://a/b.md",
        "file://",
        "file:///a/b.md",
        "file://a/",
        "file://a//b.md",
        "file://./a.md",
        "file://../a.md",
        "file://a/../b.md",
    ],
)
def test_parse_rejects(value):
    with pytest.raises(LocatorError):
        parse(value)


def test_locator_error_is_a_value_error():
    assert issubclass(LocatorError, ValueError)


def test_validate_returns_the_canonical_form():
    assert validate("file:://a/b.md") == "file://a/b.md"


def test_scheme_of_and_path_of():
    assert scheme_of("file://a/b.md") == "file"
    assert path_of("file://a/b.md") == "a/b.md"


def test_for_path_builds_a_file_locator():
    assert for_path("faq/billing.md") == Locator("file", "faq/billing.md")
    assert str(for_path("faq/billing.md")) == "file://faq/billing.md"
    with pytest.raises(LocatorError):
        for_path("../escape.md")


def test_is_file_and_is_memory_read_the_scheme():
    assert is_file("file://a.md")
    assert not is_file("memory://a.md")
    assert is_memory("memory://a.md")
    assert not is_memory("file://a.md")
