#!/usr/bin/env python3
"""Transcode the office files of a folder to Markdown pages, and keep their origin.

    python3 transcode.py SOURCES PAGES [--include .docx] [--dry-run]

Each page says in its front matter where it comes from: the path of its original
and the hash of its content, and the hash of the page as it was written. Run the
script again after a change: only the originals that are new or changed are
transcoded. A page that a person corrected is never replaced, and no page is
deleted: both are in the report, which is JSON on the standard output.

By default, only the formats that duckdb-vectors does not read are transcoded.
Name another one with --include. The script needs Python alone; uvx runs
markitdown, and LibreOffice reads the older formats.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# What LibreOffice makes of a format before markitdown reads it; None: nothing.
STEPS = {
    ".doc": "docx",
    ".rtf": "docx",
    ".ppt": "pptx",
    ".odt": "docx",
    ".odp": "pptx",
    ".docx": None,
    ".pptx": None,
}
# duckdb-vectors reads these files itself, and keeps their structure.
NATIVE = (".docx", ".odt", ".pptx", ".odp", ".xlsx", ".ods", ".pdf", ".html", ".htm")
OFFICE_ON_MAC = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
_FRONT = re.compile(r"\A---\n(.*?)^---[ \t]*\n", re.DOTALL | re.MULTILINE)
_ORIGIN = re.compile(r"^origin:[ \t]*\n((?:[ \t]+.*\n)*)", re.MULTILINE)
_VALUE = re.compile(r"^[ \t]+(path|sha256|page):[ \t]*(.+?)[ \t]*$", re.MULTILINE)


def digest(data):
    """The fingerprint of some bytes."""
    return hashlib.sha256(data).hexdigest()


def split_page(text):
    """The front matter without the origin, the origin, and the body of a page."""
    text = text.replace("\r\n", "\n")
    front = _FRONT.match(text)
    if front is None:
        return "", {}, text
    header, body = front.group(1), text[front.end() :]
    found = _ORIGIN.search(header)
    if found is None:
        return header, {}, body
    origin = dict(_VALUE.findall(found.group(1)))
    if "path" in origin:
        try:
            origin["path"] = json.loads(origin["path"])
        except ValueError:
            pass
    return header[: found.start()] + header[found.end() :], origin, body


def write_page(page, header, path, fingerprint, body):
    """Write a page with its origin; what a person added to the header stays."""
    body = body.replace("\r\n", "\n").strip("\n") + "\n"
    origin = (
        "origin:\n"
        f"  path: {json.dumps(path, ensure_ascii=False)}\n"
        f"  sha256: {fingerprint}\n"
        f"  page: {digest(body.encode())}\n"
    )
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(f"---\n{header}{origin}---\n{body}", encoding="utf-8", newline="\n")


def convert(source):
    """The Markdown text of an office file."""
    with tempfile.TemporaryDirectory() as scratch:
        middle = STEPS[source.suffix.lower()]
        if middle is not None:
            office = shutil.which("soffice") or OFFICE_ON_MAC
            if not Path(office).is_file():
                raise RuntimeError(f"LibreOffice is needed to read {source.suffix}")
            command = [office, "--headless", "--convert-to", middle]
            command += ["--outdir", scratch, str(source)]
            subprocess.run(command, check=True, capture_output=True)
            source = Path(scratch) / f"{source.stem}.{middle}"
        out = Path(scratch) / "page.md"
        command = ["uvx", "--from", "markitdown[docx,pptx]", "markitdown"]
        subprocess.run(
            [*command, str(source), "-o", str(out)], check=True, capture_output=True
        )
        return out.read_text(encoding="utf-8")


def transcode(sources, pages, include=(), dry_run=False, reader=None):
    """Transcode what is new or changed; returns the report."""
    reader = reader or convert
    asked = {item.lower() if item[0] == "." else f".{item.lower()}" for item in include}
    unknown = sorted(asked - set(STEPS))
    if unknown:
        raise ValueError(f"cannot transcode {', '.join(unknown)}")
    here, there = sources.resolve(), pages.resolve()
    if here == there or here in there.parents or there in here.parents:
        raise ValueError("keep the originals outside of the folder of pages")
    wanted = {suffix for suffix in STEPS if suffix not in NATIVE} | asked
    report = {
        name: []
        for name in ("written", "unchanged", "corrected", "gone", "native", "failed")
    }
    for source in sorted(path for path in here.rglob("*") if path.is_file()):
        name = source.relative_to(here).as_posix()
        # A dot file, or the lock of an open document.
        if any(part.startswith((".", "~$")) for part in Path(name).parts):
            continue
        suffix = source.suffix.lower()
        if suffix not in wanted:
            if suffix in NATIVE:
                report["native"].append(name)
            continue
        page = there / f"{name}.md"
        shown = page.relative_to(there).as_posix()
        fingerprint = digest(source.read_bytes())
        header, origin, body = "", {}, ""
        if page.exists():
            header, origin, body = split_page(page.read_text(encoding="utf-8"))
            if origin.get("sha256") == fingerprint:
                report["unchanged"].append(shown)
                continue
            if origin.get("page") != digest(body.encode()):
                report["corrected"].append(shown)
                continue
        if not dry_run:
            try:
                text = reader(source)
            except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
                detail = getattr(error, "stderr", None) or b""
                detail = detail.decode(errors="replace").strip().splitlines()[-1:]
                reason = detail[0] if detail else str(error)
                report["failed"].append({"file": name, "reason": reason})
                continue
            path = Path(os.path.relpath(source, there)).as_posix()
            write_page(page, header, path, fingerprint, text)
        report["written"].append(shown)
    for page in sorted(there.rglob("*.md")) if there.is_dir() else []:
        origin = split_page(page.read_text(encoding="utf-8", errors="replace"))[1]
        if origin.get("path") and not (there / origin["path"]).exists():
            report["gone"].append(page.relative_to(there).as_posix())
    return report


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("sources", type=Path, help="folder of the originals")
    parser.add_argument("pages", type=Path, help="folder of the Markdown pages")
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="SUFFIX",
        help="also transcode a format that duckdb-vectors reads, such as .docx",
    )
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    options = parser.parse_args(arguments)
    if not options.sources.is_dir():
        parser.error(f"{options.sources}: not a folder")
    try:
        report = transcode(
            options.sources, options.pages, options.include, options.dry_run
        )
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
