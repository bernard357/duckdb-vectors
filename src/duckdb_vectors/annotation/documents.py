"""Pages and PDF files as the annotation commands read and write them.

What the commands share: the front matter editor, the ``crc`` of a document, the
sidematter file next to it, and the text of a PDF page. A page is Markdown with
an optional YAML front matter; a PDF has none, so its values always go to its
sidematter file.
"""

import re
import zlib
from pathlib import Path
from typing import Any

import yaml

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.sidematter import read_sidematter, sidematter_path
from duckdb_vectors.indexing import WalkRules, walk_files

# Key of the values that models derive: section contexts at
# ``sections.<path>.retrieval``. They serve retrieval, in the embedding and the
# keyword index alike. Before #66 the key was ``llm``; the commands migrate the
# fields they wrote there.
NAMESPACE = "retrieval"
LEGACY_NAMESPACE = "llm"
# Top-level key holding the CRC of the page body at annotation time.
CRC_KEY = "crc"
TARGETS = ("sidematter", "frontmatter")
_SUFFIXES = (".md", ".pdf")
_FRONT_MATTER = re.compile(r"\A---\n(.*?\n)?---\n", re.S)


class _Dumper(yaml.SafeDumper):
    """Write a string of several lines as a literal block, one line per line."""


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_str)


def dump_yaml(data: Any) -> str:
    """The YAML of ``data``, in the order given, with multi-line literal blocks."""
    return yaml.dump(
        data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=88
    )


def _kept(paths: list[Path], exclude: tuple[Path, ...]) -> list[Path]:
    skipped = [item.resolve() for item in exclude]
    return [
        path
        for path in paths
        if not any(path.resolve() == s or s in path.resolve().parents for s in skipped)
    ]


def pages(
    folder: Path,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[Path]:
    """The Markdown pages of a folder that ``index`` keeps, in a stable order.

    Paths at or under one of ``exclude`` are left out. ``rules`` are those of
    ``index_folder``, the shipped ones by default.
    """
    found = walk_files(folder, lambda p: p.suffix == ".md", rules, recursive)
    return _kept(found, exclude)


def documents(
    folder: Path,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[Path]:
    """The Markdown pages and PDF files that ``index`` keeps, in a stable order.

    ``exclude``, ``rules`` and ``recursive`` are those of :func:`pages`.
    """
    found = walk_files(folder, lambda p: p.suffix in _SUFFIXES, rules, recursive)
    return _kept(found, exclude)


def is_pdf(path: Path) -> bool:
    """Whether ``path`` is a PDF file, by its extension."""
    return path.suffix.lower() == ".pdf"


def markdown_chunker(chunking: dict | None = None) -> MarkdownChunker:
    """The Markdown chunker for the options of the manifest's ``chunking`` section.

    The options of PDF pages, such as ``drop_repeated_lines``, are left out.
    """
    options = chunking or {}
    return MarkdownChunker(
        **{
            key: value
            for key, value in options.items()
            if key in MarkdownChunker.options
        }
    )


def pdf_page_texts(path: Path, chunking: dict | None = None) -> dict[int, str]:
    """The text of each page of a PDF, ``{page_number: text}``, 1-based.

    It goes through :class:`~duckdb_vectors.chunkers.pdf.PdfChunker`, so the
    scripts read a page as the indexer does: the embedded text layer, or a local
    OCR for a scanned page, without the running headers and footers unless
    ``chunking`` sets ``drop_repeated_lines`` to false. The PDF is never modified.
    """
    options = chunking or {}
    chunker = PdfChunker(
        **{key: value for key, value in options.items() if key in PdfChunker.options}
    )
    try:
        return chunker.page_texts(path)
    finally:
        chunker.end_indexing()


def file_crc(path: Path) -> str:
    """The CRC32 of the bytes of a file, as 8 hex digits.

    It fits a PDF, which has no front matter to leave out: a re-saved PDF with
    the same text is a different file.
    """
    return f"{zlib.crc32(path.read_bytes()):08x}"


def document_crc(path: Path) -> str:
    """The ``crc`` of a document: the file bytes for a PDF, the body of a page."""
    if is_pdf(path):
        return file_crc(path)
    return page_crc(path.read_text(encoding="utf-8"))


def split_front_matter(text: str) -> tuple[str, str]:
    """Return ``(front_matter_text, body)``; the front matter is empty if none."""
    match = _FRONT_MATTER.match(text)
    if not match:
        return "", text
    return match.group(1) or "", text[match.end() :]


def read_front_matter(text: str) -> dict:
    """The parsed front matter of a page, or an empty mapping.

    It is empty as well when the block does not parse, or holds an impossible
    value such as the date ``2026-13-45``.
    """
    front, _ = split_front_matter(text)
    try:
        parsed = yaml.safe_load(front) if front else {}
    except (yaml.YAMLError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def set_front_matter_key(text: str, key: str, value: Any) -> str:
    """Return the page with the top-level front matter ``key`` set to ``value``.

    Only that key's block is rewritten, at the end of the front matter; every
    other line is kept as written. ``None`` removes the key. A page without
    front matter gains one.
    """
    front, body = split_front_matter(text)
    kept: list[str] = []
    skipping = False
    for line in front.splitlines():
        if line.startswith(f"{key}:"):
            skipping = True
            continue
        if skipping and (line.startswith((" ", "\t", "-")) or not line.strip()):
            continue
        skipping = False
        kept.append(line)
    if value is not None:
        dumped = dump_yaml({key: value})
        kept.extend(dumped.rstrip("\n").splitlines())
    if not kept:
        return body
    return "---\n" + "\n".join(kept) + "\n---\n" + body


def page_crc(text: str) -> str:
    """The CRC32 of a page body, as 8 hex digits.

    The front matter is left out, so writing tags or the CRC never changes it.
    Line endings are normalized and trailing whitespace is stripped, so that
    formatting noise does not count as an edit.
    """
    _, body = split_front_matter(text)
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    normalized = "\n".join(line.rstrip() for line in lines).rstrip("\n")
    return f"{zlib.crc32(normalized.encode('utf-8')):08x}"


def is_current(text: str, complete: bool, stored: Any = None) -> bool:
    """Whether the stored ``crc`` matches the body and the page is ``complete``.

    ``complete`` says the page already holds what the caller would write, so a
    match alone never hides work that another command has not done yet. The
    ``crc`` is the front matter's unless ``stored`` gives the one read from the
    sidematter.
    """
    if stored is None:
        stored = read_front_matter(text).get(CRC_KEY)
    return complete and isinstance(stored, str) and stored == page_crc(text)


def target_for(path: Path, target: str) -> str:
    """The file the scripts write to for ``path``: a PDF has no front matter."""
    return "sidematter" if is_pdf(path) else target


def pdf_is_current(path: Path, complete: bool, stored: Any = None) -> bool:
    """Whether the stored ``crc`` matches the PDF bytes and it is ``complete``."""
    return complete and isinstance(stored, str) and stored == file_crc(path)


def read_target(path: Path, target: str) -> dict:
    """The metadata mapping of a page in the file the scripts write to."""
    if target == "sidematter":
        return read_sidematter(path)
    return read_front_matter(path.read_text(encoding="utf-8"))


def write_sidematter(path: Path, values: dict[str, Any]) -> bool:
    """Set top-level keys in the sidematter file of ``path``; ``None`` removes one.

    Other keys are kept. The file is created when needed and deleted when it
    ends up empty. Returns whether the file changed.

    Raises:
        ValueError: the file does not parse, so its other keys would be lost.
    """
    side = sidematter_path(path)
    if side.is_file():
        try:
            yaml.safe_load(side.read_text(encoding="utf-8"))
        except (yaml.YAMLError, ValueError) as error:
            raise ValueError(
                f"{side}: the file does not parse, correct it first: {error}"
            ) from error
    current = read_sidematter(path)
    updated = dict(current)
    for key, value in values.items():
        if value is None:
            updated.pop(key, None)
        else:
            updated[key] = value
    if updated == current:
        return False
    if updated:
        dumped = dump_yaml(updated)
        side.write_text(dumped, encoding="utf-8")
    else:
        side.unlink(missing_ok=True)
    return True


def set_crc(text: str) -> str:
    """Return the page with its top-level ``crc`` set to the CRC of its body."""
    return set_front_matter_key(text, CRC_KEY, page_crc(text))
