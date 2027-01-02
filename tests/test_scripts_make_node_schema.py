"""Tests for the tables that the Node entry creates (#203)."""

import pytest

from scripts import make_node_schema


@pytest.mark.requirement("203-typescript-notes", "FR-016")
def test_the_tables_of_node_are_those_of_python() -> None:
    written = make_node_schema.OUTPUT.read_text("utf-8")
    assert written == make_node_schema.render(), (
        "run: python -m scripts.make_node_schema"
    )


def test_the_schema_has_every_table_and_no_fixed_width() -> None:
    statements, state = make_node_schema.read_schema()
    created = " ".join(statements)
    for name in ("chunks", "chunk_attributes", "index_state", "kb_documents"):
        assert name in created
    assert dict(state).keys() == {"schema_version", "views"}
    assert created.count("7919") == 1
