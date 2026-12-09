"""The Windows bundle gets its command name and the Visual C++ runtime (#114)."""

import json

import pytest

from scripts.prepare_windows_bundle import APP, COMMAND, VC_RUNTIME, main, prepare


@pytest.fixture
def bundle(tmp_path):
    folder = tmp_path / "src"
    folder.mkdir()
    (folder / APP).write_bytes(b"stub")
    (folder / "vcruntime140.dll").write_bytes(b"python's own")
    return folder


@pytest.fixture
def system(tmp_path):
    folder = tmp_path / "System32"
    folder.mkdir()
    for name in VC_RUNTIME[:-1]:
        (folder / name).write_bytes(b"system")
    return folder


def test_the_app_is_copied_as_the_command(bundle, system):
    prepare(bundle, system)
    assert (bundle / COMMAND).read_bytes() == b"stub"
    assert (bundle / APP).exists()


def test_the_wheel_launchers_are_removed(bundle, system):
    launchers = bundle / "app_packages" / "bin"
    launchers.mkdir(parents=True)
    (launchers / COMMAND).write_bytes(b"pip launcher")
    prepare(bundle, system)
    assert not launchers.exists()
    assert (bundle / "app_packages").is_dir()


def test_missing_runtime_libraries_come_from_the_system(bundle, system):
    result = prepare(bundle, system)
    assert "msvcp140.dll" in result.runtime
    assert (bundle / "msvcp140.dll").read_bytes() == b"system"
    assert result.already_there == ["vcruntime140.dll"]
    assert (bundle / "vcruntime140.dll").read_bytes() == b"python's own"
    assert result.not_found == [VC_RUNTIME[-1]]


def test_a_bundle_without_the_app_fails(tmp_path, system, capsys):
    assert main([str(tmp_path), "--system", str(system)]) == 1
    assert "briefcase build" in capsys.readouterr().err


def test_the_command_prints_what_it_wrote(bundle, system, capsys):
    assert main([str(bundle), "--system", str(system)]) == 0
    assert json.loads(capsys.readouterr().out)["command"] == COMMAND


def test_a_bundle_without_msvcp140_fails(bundle, tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(bundle), "--system", str(empty)]) == 1
    assert "msvcp140.dll" in capsys.readouterr().err


def test_flattening_keeps_each_model_file_once(tmp_path, capsys):
    from duckdb_vectors.embedders.base import files_under, folder_bytes

    cache = tmp_path / "models" / "models--a--b"
    (cache / "blobs").mkdir(parents=True)
    (cache / "blobs" / "abc").write_text("weights")
    shared = tmp_path / "models" / "blobs" / "de"
    shared.mkdir(parents=True)
    (shared / "def").write_text("tokens")
    snapshot = cache / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.onnx").symlink_to(cache / "blobs" / "abc")
    (snapshot / "tokenizer.json").symlink_to(shared / "def")
    assert main(["--flatten-models", str(tmp_path / "models")]) == 0
    assert json.loads(capsys.readouterr().out)["flattened"] == 2
    assert not (snapshot / "model.onnx").is_symlink()
    assert (snapshot / "model.onnx").read_text() == "weights"
    assert not (cache / "blobs").exists()
    assert not (tmp_path / "models" / "blobs").exists()
    assert files_under(str(tmp_path / "models")) == {
        "models--a--b/snapshots/rev/model.onnx",
        "models--a--b/snapshots/rev/tokenizer.json",
    }
    assert folder_bytes(str(tmp_path / "models")) == len("weights") + len("tokens")
