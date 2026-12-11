"""The Windows bundle gets its command name and the Visual C++ runtime (#114)."""

import json
import shutil
from pathlib import Path

import pytest

from scripts.prepare_windows_bundle import (
    APP,
    COMMAND,
    VC_RUNTIME,
    assemble_mcpb,
    drop_folder_permissions,
    fetch_extensions,
    main,
    prepare,
)

# The parts of the WiX file of Briefcase 0.4.8 that set the permissions of the
# install folder, as `briefcase create windows` renders them (#118).
WXS = """<Wix>
    <Package Scope="perUserOrMachine">
        <Component Id="InstallFolderPermissions"
                Guid="5b2b1c43-0d6e-5f0e-9a3b-1c2d3e4f5a6b"
                Directory="INSTALLFOLDER"
                Condition="ALLUSERS = 1">
            <CreateFolder>
                <!-- Full control for Administrators and SYSTEM only -->
                <PermissionEx
                    Sddl="D:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)"
                />
            </CreateFolder>
        </Component>
        <Feature Id="DefaultFeature">
            <ComponentGroupRef Id="duckdb_vectors_app_COMPONENTS" />
            <ComponentRef Id="InstallFolderPermissions" />
        </Feature>
    </Package>
</Wix>
"""


@pytest.fixture
def bundle(tmp_path):
    folder = tmp_path / "src"
    folder.mkdir()
    (folder / APP).write_bytes(b"stub")
    (folder / "vcruntime140.dll").write_bytes(b"python's own")
    (tmp_path / "duckdb-vectors-app.wxs").write_text(WXS, encoding="utf-8")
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


def test_the_claude_desktop_bundle_wraps_the_app(bundle, tmp_path):
    (bundle / COMMAND).write_bytes(b"stub")
    models = bundle / "app" / "duckdb_vectors_app" / "models"
    models.mkdir(parents=True)
    (models / "LICENSE").write_text("MIT")
    out = tmp_path / "mcpb"
    assemble_mcpb(bundle, out, "26.12.9")
    assert (out / "server" / COMMAND).read_bytes() == b"stub"
    assert (out / "server" / "app/duckdb_vectors_app/models/LICENSE").is_file()
    assert (out / "icon.png").read_bytes().startswith(b"\x89PNG")
    assert (out / "LICENSE").is_file()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "26.12.9"
    assert manifest["server"]["entry_point"] == f"server/{COMMAND}"


def test_the_bundle_needs_the_command(bundle, tmp_path):
    with pytest.raises(FileNotFoundError, match="prepare_windows_bundle"):
        assemble_mcpb(bundle, tmp_path / "mcpb", "26.12.9")


def test_the_bundle_replaces_an_old_one(bundle, tmp_path):
    (bundle / COMMAND).write_bytes(b"stub")
    out = tmp_path / "mcpb"
    (out / "server").mkdir(parents=True)
    (out / "server" / "stale.txt").write_text("old")
    assemble_mcpb(bundle, out, "26.12.9")
    assert not (out / "server" / "stale.txt").exists()


def test_the_command_assembles_the_bundle(bundle, tmp_path, capsys):
    (bundle / COMMAND).write_bytes(b"stub")
    out = tmp_path / "mcpb"
    assert main([str(bundle), "--mcpb", str(out), "--version", "26.12.9"]) == 0
    assert json.loads(capsys.readouterr().out)["mcpb"] == str(out)
    assert (out / "manifest.json").is_file()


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


def test_the_install_folder_keeps_its_inherited_permissions(bundle, system):
    result = prepare(bundle, system)
    wxs = (bundle.parent / "duckdb-vectors-app.wxs").read_text(encoding="utf-8")
    assert result.folder_permissions == "removed"
    assert "InstallFolderPermissions" not in wxs
    assert "PermissionEx" not in wxs
    assert '<ComponentGroupRef Id="duckdb_vectors_app_COMPONENTS" />' in wxs
    assert "<Feature" in wxs and "</Package>" in wxs


def test_a_second_pass_finds_nothing_to_remove(bundle, system):
    prepare(bundle, system)
    assert prepare(bundle, system).folder_permissions == "absent"


def test_a_component_left_behind_fails(tmp_path):
    # Another attribute order, as a later template might write it.
    wxs = tmp_path / "app.wxs"
    wxs.write_text(
        WXS.replace(
            '<Component Id="InstallFolderPermissions"',
            '<Component Directory="INSTALLFOLDER" Id="InstallFolderPermissions"',
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="InstallFolderPermissions"):
        drop_folder_permissions(wxs)


def test_a_bundle_without_its_wix_file_fails(bundle, system, capsys):
    (bundle.parent / "duckdb-vectors-app.wxs").unlink()
    assert main([str(bundle), "--system", str(system)]) == 1
    assert ".wxs" in capsys.readouterr().err


def test_the_real_briefcase_template_loses_the_component(tmp_path):
    template = Path(__file__).parents[1] / "fixtures/windows-installer"
    wxs = tmp_path / "app.wxs"
    shutil.copy2(template / "briefcase-0.4.8.wxs", wxs)
    assert drop_folder_permissions(wxs) == "removed"
    text = wxs.read_text(encoding="utf-8")
    assert "InstallFolderPermissions" not in text
    assert text.count("<Component ") + text.count("<Component\n") > 0


class _Installer:
    """Write an extension file for each INSTALL, as DuckDB would."""

    def __init__(self, skip=()):
        self.skip = skip
        self.statements = []
        self.folder = None

    def __call__(self, config):
        self.folder = Path(config["extension_directory"])
        return self

    def execute(self, statement):
        self.statements.append(statement)
        name = statement.split()[1]
        if name not in self.skip:
            target = self.folder / "v2.0.1" / "windows_amd64"
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{name}.duckdb_extension").write_bytes(b"ext")

    def close(self):
        pass


def test_the_extensions_of_the_package_are_installed_in_the_folder(tmp_path):
    installer = _Installer()
    files = fetch_extensions(tmp_path / "extensions", installer)
    assert installer.statements == ["INSTALL fts", "INSTALL markdown FROM community"]
    assert files == [
        "v2.0.1/windows_amd64/fts.duckdb_extension",
        "v2.0.1/windows_amd64/markdown.duckdb_extension",
    ]


def test_an_extension_left_out_fails(tmp_path):
    with pytest.raises(FileNotFoundError, match="markdown"):
        fetch_extensions(tmp_path, _Installer(skip=("markdown",)))
