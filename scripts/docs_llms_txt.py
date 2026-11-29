"""Generate ``documentation/public/llms.txt`` from the sidebar and descriptions.

The file is a curated index for language models, in the llms.txt convention: an
H1, the pitch as a blockquote, then one H2 per sidebar group with a link and
the ``description`` of each page. A fixed Resources group closes the file with
the links that are not pages of the site.

Run it with no argument to write the file. Run it with ``--check`` to fail when
the committed file differs, as ``make lint`` does.
"""

import argparse
import sys
from pathlib import Path

from docs_site import DEFAULT_ROOT, read_pages, read_sidebar

SITE_URL = "https://bernard357.github.io/duckdb-vectors"
TITLE = "duckdb-vectors"
RESOURCES = [
    (
        "AGENTS.md",
        "https://github.com/bernard357/duckdb-vectors/blob/main/AGENTS.md",
        "how an agent works on this repository and adopts the package.",
    ),
    (
        "PyPI project",
        "https://pypi.org/project/duckdb-vectors/",
        "install with `pip install duckdb-vectors`.",
    ),
    (
        "Source repository",
        "https://github.com/bernard357/duckdb-vectors",
        "code, examples, and issues.",
    ),
]


def build_llms_txt(root: Path = DEFAULT_ROOT) -> str:
    """Return the text of ``llms.txt`` for the documentation folder ``root``."""
    pages = read_pages(root)
    lines = [f"# {TITLE}", ""]
    pitch = pages["index"].description if "index" in pages else ""
    if pitch:
        lines += [f"> {pitch}", ""]
    for group in read_sidebar(root):
        lines += [f"## {group.text}", ""]
        for item in group.items:
            page = pages.get(item.stem)
            description = f": {page.description}" if page and page.description else ""
            lines.append(f"- [{item.text}]({SITE_URL}/{item.stem}){description}")
        lines.append("")
    lines += ["## Resources", ""]
    lines += [f"- [{name}]({url}): {text}" for name, url, text in RESOURCES]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Write or check ``llms.txt``; return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    target = args.root / "public" / "llms.txt"
    expected = build_llms_txt(args.root)
    if args.check:
        current = target.read_text(encoding="utf-8") if target.is_file() else ""
        if current != expected:
            print(f"{target} is out of date; run scripts/docs_llms_txt.py")
            return 1
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(expected, encoding="utf-8")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
