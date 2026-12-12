"""Stamp the release version into ``server.json``.

The MCP manifest at the repository root carries the version twice: once for
the server and once per package entry. The version is derived from the git tag
(``vYYMMDD``), never typed by hand, so the tag stays the single source of
truth.

Run it with no argument to stamp the latest tag, with ``--version X`` for an
explicit release, and with ``--check`` to fail when the file is stale or its
version fields disagree. ``make lint`` runs the consistency check.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_PATH = Path("server.json")
# YYMMDD, or YYMMDD.HHMMSS for a second release on the same day.
CALVER = re.compile(r"^\d{6}(?:\.\d{6})?$")


def latest_version() -> str:
    """Return ``YYMMDD`` from the latest git tag."""
    result = subprocess.run(
        ["git", "describe", "--tags", "--abbrev=0"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip().removeprefix("v")


def render(manifest: dict) -> str:
    """Return the manifest as two-space JSON with a trailing newline."""
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def stamped(manifest: dict, version: str) -> dict:
    """Return the manifest with the server and every package at ``version``."""
    result = json.loads(json.dumps(manifest))
    result["version"] = version
    for package in result.get("packages", []):
        package["version"] = version
    return result


def check(manifest: dict, version: str | None = None) -> list[str]:
    """Return one message per inconsistency, optionally against ``version``."""
    found = []
    declared = str(manifest.get("version", ""))
    packages = [
        str(package.get("version", "")) for package in manifest.get("packages", [])
    ]
    for label, value in [("server", declared), *[("package", v) for v in packages]]:
        if not CALVER.match(value):
            found.append(f"{label} version {value!r} is not a YYMMDD release")
    if len({declared, *packages}) > 1:
        found.append(
            f"server version {declared!r} differs from package versions {packages}"
        )
    if version is not None and declared != version:
        found.append(f"server version {declared!r} is stale, expected {version!r}")
    return found


def main(argv: list[str] | None = None) -> int:
    """Stamp or check ``server.json``; return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--version", help="release to write, default: latest tag")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    manifest = json.loads(args.path.read_text(encoding="utf-8"))
    version = args.version or (None if args.check else latest_version())
    if version is not None and not CALVER.match(version):
        parser.error(f"{version!r} is not a YYMMDD release")

    if args.check:
        problems = check(manifest, version)
        for problem in problems:
            print(f"{args.path}: {problem}")
        if problems:
            print(f"run 'make server-json' to stamp {args.path}")
            return 1
        print(f"{args.path} is up to date")
        return 0

    args.path.write_text(render(stamped(manifest, version)), encoding="utf-8")
    print(f"stamped {args.path} with {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
