"""Finish the Windows app that Briefcase built, before it is packaged as an MSI.

Run between ``briefcase build windows`` and ``briefcase package windows``:

    python -m scripts.prepare_windows_bundle BUNDLE

and, before ``briefcase create windows``, on the model folder of the app:

    python -m scripts.prepare_windows_bundle --flatten-models MODELS

and, before ``briefcase create windows`` too, on the extension folder of the app,
with the version of DuckDB that the app freezes (#118):

    python -m scripts.prepare_windows_bundle --fetch-extensions EXTENSIONS

and, to reproduce an endpoint agent that injects an old C++ runtime, to fetch
``msvcp140.dll`` 14.29 from a pinned wheel on PyPI into ``OLD`` (#148):

    python -m scripts.prepare_windows_bundle --fetch-old-runtime OLD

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
- copies the Visual C++ runtime libraries from the system folder of the build
  machine, all of them from one release, the older ``vcruntime140.dll`` of the
  Python runtime included, and fails if their versions differ (#148);
- fails if a module asks for the C++ runtime by its plain name, such as
  ``msvcp140.dll``: an endpoint agent that injects an old copy of that name
  wins over the copy beside the program, and the module crashes. Each module
  must carry its own renamed copy, as ``delvewheel`` lays it out (#148);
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
import hashlib
import io
import json
import re
import shutil
import sys
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from development.pe_imports import file_version, plain_runtime_imports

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

# An msvcp140.dll older than 14.40, which modules built with a newer toolset
# crash on: the copy that delvewheel put in shapely 2.0.4, version 14.29.
OLD_RUNTIME_WHEEL = (
    "https://files.pythonhosted.org/packages/81/35/"
    "6d8b5cf9a747b94e8940619d914280fc4ce8e86e411ad19d39e7e8be036c/"
    "shapely-2.0.4-cp312-cp312-win_amd64.whl"
)
OLD_RUNTIME_SHA256 = "03152442d311a5e85ac73b39680dd64a9892fa42bb08fd83b3bab4fe6999bfa0"

# Modules that ask for the C++ runtime by its plain name, and are never loaded:
# pywin32 ships its MAPI bindings, which the package does not use.
ALLOWED_PLAIN_RUNTIME = (
    "app_packages/win32comext/mapi/exchange.pyd",
    "app_packages/win32comext/mapi/mapi.pyd",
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
    replaced: list[str]
    not_found: list[str]
    runtime_version: str | None = None
    plain_runtime: list[str] = []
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
    copied, replaced, missing = [], [], []
    versions: dict[str, str | None] = {}
    for name in VC_RUNTIME:
        if not (system / name).is_file():
            missing.append(name)
            continue
        if (bundle / name).exists():
            replaced.append(name)
        shutil.copy2(system / name, bundle / name)
        copied.append(name)
        versions[name] = file_version((bundle / name).read_bytes())
    if len(set(versions.values())) > 1:
        found = ", ".join(f"{name} {version}" for name, version in versions.items())
        raise ValueError(f"the Visual C++ runtime mixes versions: {found}")
    runtime = set(VC_RUNTIME)
    plain = [
        module
        for module in plain_runtime_imports(bundle)
        if module not in ALLOWED_PLAIN_RUNTIME and module not in runtime
    ]
    if plain:
        raise ValueError(
            "these modules ask for the C++ runtime by its plain name, and crash "
            f"when an older copy is injected: {', '.join(plain)}"
        )
    return Prepared(
        bundle=str(bundle),
        command=COMMAND,
        runtime=copied,
        replaced=replaced,
        not_found=missing,
        runtime_version=next(iter(versions.values()), None),
        plain_runtime=plain,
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


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def fetch_old_runtime(
    folder: Path,
    opener: Callable[[str], bytes] = _download,
    digest: str = OLD_RUNTIME_SHA256,
) -> Path:
    """Write an msvcp140.dll older than 14.40 to ``folder``, from a pinned wheel."""
    wheel = opener(OLD_RUNTIME_WHEEL)
    found = hashlib.sha256(wheel).hexdigest()
    if found != digest:
        raise ValueError(f"{OLD_RUNTIME_WHEEL} has sha256 {found}, not {digest}")
    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        name = next(n for n in archive.namelist() if "/msvcp140-" in n.lower())
        data = archive.read(name)
    version = file_version(data) or "?"
    major, _, rest = version.partition(".")
    if (int(major or 0), int(rest.partition(".")[0] or 0)) >= (14, 40):
        raise ValueError(f"{name} is version {version}, not older than 14.40")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "msvcp140.dll"
    path.write_bytes(data)
    return path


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
        "--fetch-old-runtime",
        type=Path,
        help="Write an old msvcp140.dll here instead, to reproduce an injection.",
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
    if args.fetch_old_runtime:
        path = fetch_old_runtime(args.fetch_old_runtime)
        version = file_version(path.read_bytes())
        print(json.dumps({"old_runtime": str(path), "version": version}))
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
    if "msvcp140.dll" not in result.runtime:
        print("error: msvcp140.dll is missing from the bundle", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
