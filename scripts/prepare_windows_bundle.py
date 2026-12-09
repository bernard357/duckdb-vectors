"""Finish the Windows app that Briefcase built, before it is packaged as an MSI.

Run between ``briefcase build windows`` and ``briefcase package windows``:

    python -m scripts.prepare_windows_bundle BUNDLE

and, before ``briefcase create windows``, on the model folder of the app:

    python -m scripts.prepare_windows_bundle --flatten-models MODELS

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
- prints what it wrote, as JSON.

Every file it writes lands in the MSI, since the installer takes the whole
folder.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from pydantic import BaseModel

COMMAND = "duckdb-vectors.exe"
APP = "duckdb-vectors-app.exe"
SYSTEM = Path("C:/Windows/System32")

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


class Prepared(BaseModel):
    """What the script wrote into the bundle."""

    bundle: str
    command: str
    runtime: list[str]
    already_there: list[str]
    not_found: list[str]


def prepare(bundle: Path, system: Path = SYSTEM, app: str = APP) -> Prepared:
    """Add the command and the runtime libraries to ``bundle``."""
    executable = bundle / app
    if not executable.is_file():
        raise FileNotFoundError(f"{executable} is not there: run briefcase build")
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
    )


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "bundle", type=Path, nargs="?", help="The folder of the app executable."
    )
    parser.add_argument("--system", type=Path, default=SYSTEM, help=argparse.SUPPRESS)
    parser.add_argument(
        "--flatten-models", type=Path, help="Flatten this model folder instead."
    )
    args = parser.parse_args(argv)
    if args.flatten_models:
        count = flatten_models(args.flatten_models)
        print(json.dumps({"models": str(args.flatten_models), "flattened": count}))
        return 0
    if args.bundle is None:
        parser.error("give the BUNDLE folder, or --flatten-models MODELS")
    try:
        result = prepare(args.bundle, args.system)
    except FileNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result.model_dump(), indent=2))
    if "msvcp140.dll" not in result.runtime + result.already_there:
        print("error: msvcp140.dll is missing from the bundle", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
