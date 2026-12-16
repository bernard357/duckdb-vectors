"""The packaged command says why it crashes when the C++ runtime is foreign (#148).

An endpoint agent can inject an old ``msvcp140.dll`` into the process. The entry
point of the Windows app warns about it, prints the Python stack on a crash, and
its self-check can preload such a DLL to reproduce the crash in the workflow.
"""

import importlib.util
from pathlib import Path

import pytest

ENTRY = (
    Path(__file__).parents[1]
    / "src/windows_installer/src/duckdb_vectors_app/__main__.py"
)


@pytest.fixture
def entry():
    spec = importlib.util.spec_from_file_location("duckdb_vectors_app_main", ENTRY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_runtime_from_another_folder_is_reported(entry, capsys):
    foreign = r"C:\Program Files\McAfee\Endpoint Security\MSVCP140.dll"
    assert entry.warn_foreign_runtime(lambda: foreign) == foreign
    warning = capsys.readouterr().err
    assert "McAfee" in warning
    assert "msvcp140.dll" in warning.lower()


@pytest.mark.parametrize("loaded", [None, "bundled"])
def test_the_bundled_runtime_or_none_is_quiet(entry, capsys, loaded):
    path = str(entry.BUNDLE / "msvcp140.dll") if loaded else None
    assert entry.warn_foreign_runtime(lambda: path) is None
    assert capsys.readouterr().err == ""


def test_the_arguments_of_the_selfcheck_are_read(entry):
    assert entry.selfcheck_arguments(["x", "--selfcheck", "a.pdf"]) == ("a.pdf", None)
    assert entry.selfcheck_arguments(
        ["x", "--selfcheck", "a.pdf", "--preload", "old.dll"]
    ) == ("a.pdf", "old.dll")
    assert entry.selfcheck_arguments(["x", "index", "kb"]) is None


def test_a_preload_that_does_not_take_fails_the_selfcheck(entry, capsys):
    loaded: list[str] = []
    code = entry.preload(
        r"C:\old\msvcp140.dll",
        load=loaded.append,
        loaded_runtime=lambda: r"C:\app\msvcp140.dll",
    )
    assert loaded == [r"C:\old\msvcp140.dll"]
    assert code == 3
    assert "did not take" in capsys.readouterr().out


def test_a_preload_that_takes_lets_the_selfcheck_go_on(entry, capsys):
    code = entry.preload(
        r"C:\old\msvcp140.dll",
        load=lambda path: None,
        loaded_runtime=lambda: r"C:\OLD\MSVCP140.DLL",
    )
    assert code == 0
    assert "msvcp140" in capsys.readouterr().out


def test_the_command_prints_the_python_stack_on_a_crash(entry, monkeypatch):
    enabled: list[bool] = []
    monkeypatch.setattr(entry.faulthandler, "enable", lambda: enabled.append(True))
    monkeypatch.setattr(entry, "warn_foreign_runtime", lambda *args: None)
    monkeypatch.setattr(entry.sys, "argv", ["duckdb-vectors", "--version"])
    with pytest.raises(SystemExit):
        entry.main()
    assert enabled == [True]


def test_the_selfcheck_indexes_markdown_and_loads_the_extensions(
    entry, tmp_path, capsys
):
    # The crash of #148 hit `index` with the hashing embedder on Markdown: the
    # self-check runs that path, and opens DuckDB with each bundled extension.
    assert entry.index_markdown(tmp_path) == 0
    printed = capsys.readouterr().out
    assert '"files": 1' in printed
    assert "extensions loaded: fts, markdown" in printed
