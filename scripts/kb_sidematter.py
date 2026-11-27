"""Move the tags of a Markdown knowledge base between front matter and sidematter.

``kb-context`` and ``kb-tags`` write to the sidematter file next to each page
(``page.md.sidematter.yaml``). A knowledge base tagged earlier holds the same
keys in the front matter of its pages. This script moves the top-level
``retrieval``, ``sections`` and ``crc`` keys of each page into its sidematter
file and removes them from the front matter. Every other key, and the body of
the page, stay as written.

    $ make kb-sidematter KB=path/to/pages
    $ make kb-sidematter KB=path/to/pages KB_ARGS="--dry-run"
    $ make kb-sidematter KB=path/to/pages KB_ARGS="--reverse"

When the sidematter file already exists, the moved keys are merged into it. A
key path that holds a different value in both files is a collision: it is
reported and the page is left unchanged, so nothing is lost. ``--reverse``
moves the keys back into the front matter. The script never commits; review
the change before committing it.
"""

import argparse
import sys
from pathlib import Path

from development.curation import (
    CRC_KEY,
    NAMESPACE,
    pages,
    read_front_matter,
    set_front_matter_key,
    write_sidematter,
)
from duckdb_vectors.chunkers.sidematter import deep_merge, read_sidematter

KEYS = (NAMESPACE, "sections", CRC_KEY)


def conflicts(left: dict, right: dict, path: str = "") -> list[str]:
    """Key paths that hold a different value in ``left`` and ``right``."""
    found: list[str] = []
    for key in left.keys() & right.keys():
        where = f"{path}.{key}" if path else str(key)
        a, b = left[key], right[key]
        if isinstance(a, dict) and isinstance(b, dict):
            found += conflicts(a, b, where)
        elif a != b:
            found.append(where)
    return sorted(found)


def merge_value(existing: object, moving: object) -> object:
    """``moving`` merged into ``existing`` when both are mappings, else ``moving``."""
    if isinstance(existing, dict) and isinstance(moving, dict):
        return deep_merge(existing, moving)
    return moving


def move_page(path: Path, reverse: bool, dry_run: bool) -> tuple[list[str], list[str]]:
    """Move the keys of one page; returns ``(moved_keys, conflicting_paths)``."""
    text = path.read_text(encoding="utf-8")
    source = read_sidematter(path) if reverse else read_front_matter(text)
    target = read_front_matter(text) if reverse else read_sidematter(path)
    keys = [key for key in KEYS if key in source]
    if not keys:
        return [], []
    moving = {key: source[key] for key in keys}
    found = conflicts(moving, target)
    if found:
        return [], found
    if dry_run:
        return keys, []
    merged = {key: merge_value(target.get(key), moving[key]) for key in keys}
    if reverse:
        for key in keys:
            text = set_front_matter_key(text, key, merged[key])
        path.write_text(text, encoding="utf-8")
        write_sidematter(path, dict.fromkeys(keys))
    else:
        write_sidematter(path, merged)
        for key in keys:
            text = set_front_matter_key(text, key, None)
        path.write_text(text, encoding="utf-8")
    return keys, []


def migrate(folder: Path, reverse: bool = False, dry_run: bool = False) -> dict:
    """Move the keys of every page of ``folder``; returns a report."""
    report: dict = {"moved": {}, "collisions": {}, "unchanged": 0}
    for path in pages(folder):
        name = str(path.relative_to(folder))
        keys, found = move_page(path, reverse, dry_run)
        if found:
            report["collisions"][name] = found
        elif keys:
            report["moved"][name] = keys
        else:
            report["unchanged"] += 1
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--reverse",
        action="store_true",
        help="move the keys back from the sidematter files into the front matter",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="report what would move, write nothing"
    )
    args = parser.parse_args(argv)
    report = migrate(args.folder, args.reverse, args.dry_run)
    verb = "would move" if args.dry_run else "moved"
    for name, keys in report["moved"].items():
        print(f"{verb} {', '.join(keys)}: {name}")
    for name, found in report["collisions"].items():
        print(f"collision, page left unchanged: {name}: {', '.join(found)}")
    print(
        f"{len(report['moved'])} pages {verb.replace('would move', 'to move')}, "
        f"{len(report['collisions'])} collisions, {report['unchanged']} unchanged",
        file=sys.stderr,
    )
    return 1 if report["collisions"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
