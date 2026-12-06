"""Split the footnoted book of the footnote benchmark into one page per chapter.

The footnote benchmark of issue #103 runs on *Homo sapiens var. hortus*, by
Stéphane Champely, a Markdown transcription published under CC BY-NC-SA 4.0. The
licence does not fit the MIT licence of this repository, so the book is read
from a local copy and the pages are written outside the repository.

The book is one file. ``split-questions`` assigns whole pages to dev and test,
so this script cuts it into the foreword, the introduction and one page per
numbered chapter. The short introduction of a part goes with its first chapter,
and the table of contents is left out. Each page gets the front matter of the
book, with the chapter in its title. Image links stay relative to ``.assets/``,
and the output folder gets a ``.assets`` link to the folder of the book.

The script checks that every footnote called in a page is defined in the same
page, and exits with status 1 when one is not, since the benchmark measures
footnotes that a chunker can keep with their calls.

Usage (from the repo root):

    $ .venv/bin/python -m scripts.benchmark_footnotes_corpus \\
        ~/Public/pot42/fixtures/knowledge/HSVH-3.0.2.md tmp/footnotes/pages
"""

import argparse
import re
import sys
import unicodedata
from pathlib import Path

import yaml

from duckdb_vectors.annotation.documents import split_front_matter
from duckdb_vectors.chunkers.footnotes import CALL, DEFINITION, FENCE

HEADING = re.compile(r"^(#{2,3}) (.+)$")
SKIPPED = {"Table des matières"}


def slug(text: str) -> str:
    """An ASCII file-name slug of a heading."""
    ascii_text = unicodedata.normalize("NFKD", CALL.sub("", text))
    ascii_text = ascii_text.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:48]


def split_chapters(body: str) -> list[tuple[str, str]]:
    """``(heading, markdown)`` for the foreword, the introduction and each chapter.

    A level-2 heading with level-3 chapters under it is a part: its text goes in
    front of its first chapter. Headings inside fenced code are code comments.
    """
    lines = body.splitlines(keepends=True)
    pages: list[tuple[str, list[str]]] = []
    pending: list[str] = []  # the heading and text of a part, until its chapter
    current: list[str] | None = None
    fence = None
    for line in lines:
        bare = line.rstrip("\r\n")
        opening = FENCE.match(bare)
        if fence is None and opening:
            fence = opening.group(1)[0]
        elif fence is not None and opening and opening.group(1)[0] == fence:
            fence = None
        match = HEADING.match(bare) if fence is None and not opening else None
        if match and len(match.group(1)) == 2:
            title = match.group(2).strip()
            if title in SKIPPED:
                current = None
                pending = []
                continue
            if title in ("Avant-propos", "Introduction"):
                current = [line]
                pages.append((title, current))
                pending = []
                continue
            pending = [line]
            current = pending
            continue
        if match and len(match.group(1)) == 3:
            current = [*pending, line]
            pages.append((match.group(2).strip(), current))
            pending = []
            continue
        if current is not None:
            current.append(line)
    return [(title, "".join(text)) for title, text in pages]


def unresolved_calls(text: str) -> list[str]:
    """Labels called in ``text``, outside fenced code, with no definition in it."""
    calls: set[str] = set()
    defined: set[str] = set()
    fence = None
    for line in text.splitlines():
        opening = FENCE.match(line)
        if fence is None and opening:
            fence = opening.group(1)[0]
            continue
        if fence is not None:
            if opening and opening.group(1)[0] == fence:
                fence = None
            continue
        match = DEFINITION.match(line)
        if match:
            defined.add(match.group(1))
            calls.update(CALL.findall(match.group(2)))
        else:
            calls.update(CALL.findall(line))
    return sorted(calls - defined)


def write_pages(book: Path, output: Path) -> int:
    """Write the chapter pages of ``book`` into ``output``; returns the exit status."""
    front, body = split_front_matter(book.read_text(encoding="utf-8"))
    parsed = yaml.safe_load(front) if front else {}
    meta = parsed if isinstance(parsed, dict) else {}
    output.mkdir(parents=True, exist_ok=True)
    assets = output / ".assets"
    if not assets.exists() and (book.parent / ".assets").is_dir():
        assets.symlink_to((book.parent / ".assets").resolve())
    status = 0
    for number, (title, text) in enumerate(split_chapters(body)):
        page_meta = {**meta, "title": f"{meta.get('title', book.stem)} — {title}"}
        name = f"{number:02d}-{slug(title)}.md"
        header = yaml.safe_dump(page_meta, allow_unicode=True, sort_keys=False)
        (output / name).write_text(f"---\n{header}---\n\n{text}", encoding="utf-8")
        missing = unresolved_calls(text)
        if missing:
            status = 1
            print(f"{name}: no definition for {', '.join(missing)}", file=sys.stderr)
        words = len(text.split())
        print(f"{name}: {words} words")
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("book", type=Path, help="The Markdown transcription.")
    parser.add_argument("output", type=Path, help="Folder of the chapter pages.")
    args = parser.parse_args(argv)
    return write_pages(args.book.expanduser(), args.output)


if __name__ == "__main__":
    sys.exit(main())
