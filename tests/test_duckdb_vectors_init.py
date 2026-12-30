"""Importing the package turns the telemetry of ONNX Runtime off by default."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

VARIABLE = "ORT_DISABLE_TELEMETRY"


def _value_after_import(module: str, **variables: str) -> str:
    """Import `module` in a new process, and return the variable it leaves."""
    env = {k: v for k, v in os.environ.items() if k != VARIABLE} | variables
    code = f"import os, {module}; print(os.environ.get({VARIABLE!r}))"
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def test_import_turns_onnx_runtime_telemetry_off():
    assert _value_after_import("duckdb_vectors") == "1"


def test_a_submodule_import_turns_it_off_too():
    assert _value_after_import("duckdb_vectors.embedders.huggingface") == "1"


def test_a_value_set_by_the_user_is_kept():
    assert _value_after_import("duckdb_vectors", ORT_DISABLE_TELEMETRY="0") == "0"


@pytest.mark.parametrize("module", ["onnxruntime", "rdflib"])
def test_import_does_not_load_a_slow_module(module):
    code = f"import sys, duckdb_vectors; print('{module}' in sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "False"


def test_the_names_of_the_memory_are_public():
    import duckdb_vectors

    names = {"Memory", "MemoryRefusedError", "NewNote", "Note", "NoteLinks"}
    names |= {"Correction"}
    assert names <= set(duckdb_vectors.__all__)
    assert all(hasattr(duckdb_vectors, name) for name in duckdb_vectors.__all__)
