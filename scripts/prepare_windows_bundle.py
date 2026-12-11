"""Finish the Windows app that Briefcase built, before it is packaged as an MSI.

Run between ``briefcase build windows`` and ``briefcase package windows``:

    python -m scripts.prepare_windows_bundle BUNDLE

and, before ``briefcase create windows``, on the model folder of the app:

    python -m scripts.prepare_windows_bundle --flatten-models MODELS

and, before ``briefcase create windows`` too, on the extension folder of the app,
with the version of DuckDB that the app freezes (#118):

    python -m scripts.prepare_windows_bundle --fetch-extensions EXTENSIONS

and, once the bundle is prepared, to lay out the Claude Desktop extension (#115):

    python -m scripts.prepare_windows_bundle BUNDLE --mcpb OUT --version 26.12.9

then ``mcpb pack OUT``.

A Hugging Face cache keeps each file once in ``blobs`` and links to it from
``snapshots``; a copy that follows the links would ship each model twice.
Flattening puts the real file in the snapshot and drops the blob store and the
locks, a layout that both libraries still read offline.

``BUNDLE`` is the folder that holds the app executable, such as
``src/windows_installer/build/duckdb-vectors-app/windows/app/src``. The script:

- removes the console-script launchers that pip put in ``app_packages/bin``;
- copies the executable to ``duckdb-vectors.exe``, the command users type: the
  Briefcase stub reads the module to run from its version resources, so the copy
  runs the same app under the name of the package;
- copies the Visual C++ runtime libraries that the folder lacks from the system
  folder of the build machine, so onnxruntime and OpenCV load them from beside
  the program rather than from whatever copy a machine has, or has not;
- removes the ``InstallFolderPermissions`` component from the WiX file of the
  app, ``BUNDLE/../<app>.wxs``, before ``briefcase package`` compiles it: its
  ACL gives write access to administrators only, so a standard user cannot
  write the first file into the install folder (error 1310, then 1603). It
  serves a per-machine install, and this MSI installs per user (#118);
- prints what it wrote, as JSON.

Every file it writes lands in the MSI, since the installer takes the whole
folder.

With ``--mcpb OUT``, it copies the prepared bundle to ``OUT/server`` instead,
beside ``manifest.json`` with the version set, ``icon.png`` and ``LICENSE``: the
layout of an MCP bundle of the ``binary`` type. The models come with the app,
with their licences, and the frozen entry point already defaults to them and to
the offline mode, so the manifest sets no environment.
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

COMMAND = "duckdb-vectors.exe"
APP = "duckdb-vectors-app.exe"
SYSTEM = Path("C:/Windows/System32")
ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "src/windows_installer/mcpb/manifest.json"
ICON = ROOT / "documentation/public/duckdb-vectors-square.png"
LICENCE = ROOT / "LICENSE"

# The Visual C++ 2015-2022 runtime, as Microsoft allows an app to carry it.
VC_RUNTIME = (
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "concrt140.dll",
    "vcomp140.dll",
)


# The Briefcase template sets a protected ACL on the install folder, meant for
# a per-machine install, and applies it on the quiet install of a standard user.
PERMISSIONS = "InstallFolderPermissions"
_COMPONENT = re.compile(
    rf'[ \t]*<Component\s+Id="{PERMISSIONS}"[^>]*>.*?</Component>[ \t]*\n?', re.DOTALL
)
_REFERENCE = re.compile(rf'[ \t]*<ComponentRef\s+Id="{PERMISSIONS}"\s*/>[ \t]*\n?')


class Prepared(BaseModel):
    """What the script wrote into the bundle."""

    bundle: str
    command: str
    runtime: list[str]
    already_there: list[str]
    not_found: list[str]
    folder_permissions: str = ""


def drop_folder_permissions(wxs: Path) -> str:
    """Remove the folder-permissions component of ``wxs``: removed or absent."""
    text = wxs.read_text(encoding="utf-8")
    cleaned = _REFERENCE.sub("", _COMPONENT.sub("", text))
    if PERMISSIONS in cleaned:
        raise ValueError(
            f"{wxs} still names {PERMISSIONS}: the WiX file of Briefcase changed, "
            "update scripts/prepare_windows_bundle.py"
        )
    if cleaned == text:
        return "absent"
    wxs.write_text(cleaned, encoding="utf-8")
    return "removed"


def _wix_file(bundle: Path) -> Path:
    found = sorted(bundle.parent.glob("*.wxs"))
    if len(found) != 1:
        raise FileNotFoundError(
            f"expected one .wxs file beside {bundle}, found {len(found)}: "
            "run briefcase create"
        )
    return found[0]


def prepare(bundle: Path, system: Path = SYSTEM, app: str = APP) -> Prepared:
    """Add the command and the runtime libraries to ``bundle``."""
    executable = bundle / app
    if not executable.is_file():
        raise FileNotFoundError(f"{executable} is not there: run briefcase build")
    permissions = drop_folder_permissions(_wix_file(bundle))
    shutil.copy2(executable, bundle / COMMAND)
    # pip writes launchers for the wheel's console scripts here; they look for a
    # Python that the frozen app does not have, and one of them is also called
    # duckdb-vectors.exe.
    shutil.rmtree(bundle / "app_packages" / "bin", ignore_errors=True)
    copied, present, missing = [], [], []
    for name in VC_RUNTIME:
        if (bundle / name).exists():
            present.append(name)
        elif (system / name).is_file():
            shutil.copy2(system / name, bundle / name)
            copied.append(name)
        else:
            missing.append(name)
    return Prepared(
        bundle=str(bundle),
        command=COMMAND,
        runtime=copied,
        already_there=present,
        not_found=missing,
        folder_permissions=permissions,
    )


def assemble_mcpb(bundle: Path, out: Path, version: str) -> Path:
    """Lay out the Claude Desktop extension of ``bundle`` in ``out``."""
    if not (bundle / COMMAND).is_file():
        raise FileNotFoundError(
            f"{bundle / COMMAND} is not there: run prepare_windows_bundle first"
        )
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    shutil.copytree(bundle, out / "server")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["version"] = version
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    shutil.copy2(ICON, out / "icon.png")
    shutil.copy2(LICENCE, out / "LICENSE")
    return out


def flatten_models(models: Path) -> int:
    """Replace the snapshot links of a hub cache with files; return the count."""
    replaced = 0
    for link in sorted(models.rglob("*")):
        if link.is_symlink():
            target = link.resolve()
            link.unlink()
            shutil.copy2(target, link)
            replaced += 1
    # huggingface_hub 1.x shares one blob store at the top of the cache; older
    # versions keep one per model.
    for store in [models / "blobs", models / ".locks", *models.glob("models--*/blobs")]:
        if store.is_dir():
            shutil.rmtree(store)
    return replaced


def fetch_extensions(folder: Path, connect: Any = None) -> list[str]:
    """Install the DuckDB extensions of the package into ``folder``.

    ``INSTALL`` downloads each one for this machine and this version of DuckDB,
    under ``folder/v<version>/<platform>/``; the app then finds them there
    with no network. Returns the paths of the files, relative to ``folder``.
    """
    from duckdb_vectors.extensions import EXTENSIONS

    folder.mkdir(parents=True, exist_ok=True)
    con = (connect or _duckdb_connect)(config={"extension_directory": str(folder)})
    for name, repository in EXTENSIONS:
        suffix = "" if repository == "core" else f" FROM {repository}"
        con.execute(f"INSTALL {name}{suffix}")
    con.close()
    found = sorted(folder.rglob("*.duckdb_extension"))
    names = {path.name.split(".")[0] for path in found}
    missing = [name for name, _ in EXTENSIONS if name not in names]
    if missing:
        raise FileNotFoundError(f"no file in {folder} for {', '.join(missing)}")
    return [path.relative_to(folder).as_posix() for path in found]


def _duckdb_connect(**kwargs: Any) -> Any:
    import duckdb

    return duckdb.connect(**kwargs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "bundle", type=Path, nargs="?", help="The folder of the app executable."
    )
    parser.add_argument("--system", type=Path, default=SYSTEM, help=argparse.SUPPRESS)
    parser.add_argument(
        "--flatten-models", type=Path, help="Flatten this model folder instead."
    )
    parser.add_argument(
        "--fetch-extensions",
        type=Path,
        help="Install the DuckDB extensions of the package here instead.",
    )
    parser.add_argument(
        "--mcpb", type=Path, help="Lay out the Claude Desktop extension here instead."
    )
    parser.add_argument("--version", help="The version of the extension.")
    args = parser.parse_args(argv)
    if args.flatten_models:
        count = flatten_models(args.flatten_models)
        print(json.dumps({"models": str(args.flatten_models), "flattened": count}))
        return 0
    if args.fetch_extensions:
        try:
            files = fetch_extensions(args.fetch_extensions)
        except FileNotFoundError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(json.dumps({"extensions": str(args.fetch_extensions), "files": files}))
        return 0
    if args.bundle is None:
        parser.error("give the BUNDLE folder, or --flatten-models MODELS")
    if args.mcpb:
        if not args.version:
            parser.error("--mcpb needs --version")
        try:
            out = assemble_mcpb(args.bundle, args.mcpb, args.version)
        except FileNotFoundError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(json.dumps({"mcpb": str(out), "version": args.version}))
        return 0
    try:
        result = prepare(args.bundle, args.system)
    except (FileNotFoundError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result.model_dump(), indent=2))
    if "msvcp140.dll" not in result.runtime + result.already_there:
        print("error: msvcp140.dll is missing from the bundle", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
