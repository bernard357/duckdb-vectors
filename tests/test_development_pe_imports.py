"""The imports of Windows modules are read on any system (#148)."""

import pytest

from development.pe_imports import (
    build_pe,
    file_version,
    imports,
    plain_runtime_imports,
)

ORT = {
    "MSVCP140.dll": ["_Mtx_lock", "_Cnd_wait"],
    "VCRUNTIME140.dll": ["memcpy"],
    "KERNEL32.dll": ["LoadLibraryW"],
}


def test_the_imports_and_the_linker_are_read():
    read = imports(build_pe(ORT, linker=(14, 44)))
    assert read is not None
    assert read.linker == "14.44"
    assert read.dlls == ORT


def test_only_the_cpp_runtime_by_its_plain_name_counts():
    read = imports(build_pe(ORT))
    assert read is not None and read.plain_runtime() == ["MSVCP140.dll"]
    renamed = imports(build_pe({"msvcp140-a4c2229b.dll": ["_Mtx_lock"]}))
    assert renamed is not None and renamed.plain_runtime() == []


@pytest.mark.parametrize("data", [b"", b"not a module", b"MZ" + bytes(100)])
def test_a_file_that_is_not_a_module_has_no_imports(data):
    assert imports(data) is None


def test_the_file_version_is_read():
    assert file_version(build_pe({}, version="14.52.37029.0")) == "14.52.37029.0"
    assert file_version(build_pe({})) is None


def test_each_module_that_asks_for_the_plain_name_is_listed(tmp_path):
    capi = tmp_path / "app_packages" / "onnxruntime" / "capi"
    capi.mkdir(parents=True)
    (capi / "onnxruntime.dll").write_bytes(build_pe(ORT))
    (tmp_path / "python312.dll").write_bytes(build_pe({"VCRUNTIME140.dll": []}))
    (tmp_path / "notes.txt").write_bytes(build_pe(ORT))
    assert plain_runtime_imports(tmp_path) == {
        "app_packages/onnxruntime/capi/onnxruntime.dll": ["MSVCP140.dll"]
    }
