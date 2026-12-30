"""Move the tags of a Markdown knowledge base between front matter and sidematter.

``annotate`` writes to the sidematter file next to each page
(``page.md.sidematter.yaml``). A knowledge base annotated earlier holds the same
keys in the front matter of its pages. ``move-tags-to-sidematter`` moves the
top-level ``retrieval``, ``sections`` and ``crc`` keys of each page into its
sidematter file and removes them from the front matter, and
``move-tags-to-frontmatter`` does the reverse. Every other key, and the body of
the page, stay as written.

When the target file already holds some of the keys, the moved keys are merged
into it. A key path that holds a different value in both files is a collision:
it is reported and the page is left unchanged, so nothing is lost. Nothing is
committed; review the change before committing it.
"""

from pathlib import Path

from duckdb_vectors.annotation.documents import (
    CRC_KEY,
    NAMESPACE,
    pages,
    read_front_matter,
    set_front_matter_key,
    write_sidematter,
)
from duckdb_vectors.chunkers.sidematter import deep_merge, read_sidematter
from duckdb_vectors.indexing import WalkRules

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


def migrate(
    folder: Path,
    reverse: bool = False,
    dry_run: bool = False,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict:
    """Move the keys of every page of ``folder``; returns a report."""
    report: dict = {"moved": {}, "collisions": {}, "unchanged": 0}
    for path in pages(folder, exclude, rules, recursive):
        name = path.relative_to(folder).as_posix()
        keys, found = move_page(path, reverse, dry_run)
        if found:
            report["collisions"][name] = found
        elif keys:
            report["moved"][name] = keys
        else:
            report["unchanged"] += 1
    return report
