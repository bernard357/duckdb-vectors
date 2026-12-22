"""Check the internal links and anchors of the built documentation site.

VitePress reports dead page links but does not verify ``#anchors``. This script
parses every HTML file of the built site with ``html.parser`` and fails on an
internal link to a missing page, or to an ``id`` that the target page does not
define. External links, mail links and the links to assets are left alone.
It also checks ``documentation/.vitepress/redirects.json``: every target, a page
and an optional ``#anchor``, must exist in the built site, and so must every old
page, so that a published address never leads to a missing page.
"""

import argparse
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urldefrag, urlparse

DEFAULT_DIST = Path("documentation/.vitepress/dist")
DEFAULT_BASE = "/duckdb-vectors/"


class PageScan(HTMLParser):
    """Collect the ``id`` attributes and the ``href`` values of one page."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "id" and value:
                self.ids.add(value)
            elif name == "name" and tag == "a" and value:
                self.ids.add(value)
            elif name == "href" and tag == "a" and value:
                self.hrefs.append(value)


def scan(path: Path) -> PageScan:
    """Parse one HTML file."""
    parser = PageScan()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser


def resolve(path: str, source: Path, dist: Path, base: str) -> Path | None:
    """Return the file that an internal link path points to, or None to skip it."""
    if path == "":
        return source
    if path.startswith(base):
        full = dist / unquote(path[len(base) :])
    elif path.startswith("/"):
        return None
    else:
        full = source.parent / unquote(path)
    if full.suffix:
        return full
    candidates = [full.with_name(f"{full.name}.html"), full / "index.html"]
    return next((c for c in candidates if c.is_file()), candidates[0])


def check_links(dist: Path = DEFAULT_DIST, base: str = DEFAULT_BASE) -> list[str]:
    """Return one message per dead internal link or anchor."""
    scans = {path: scan(path) for path in sorted(dist.rglob("*.html"))}
    problems = []
    for source, page in scans.items():
        name = source.relative_to(dist)
        for href in page.hrefs:
            parts = urlparse(href)
            if parts.scheme or parts.netloc or href.startswith(("mailto:", "tel:")):
                continue
            path, fragment = urldefrag(href)
            if path.startswith("/") and not path.startswith(base):
                continue
            target = resolve(path, source, dist, base)
            if target is None:
                continue
            if target.suffix != ".html" and target.exists():
                continue
            if not target.is_file():
                problems.append(f"{name}: dead link {href}")
                continue
            if fragment and target in scans:
                if unquote(fragment) not in scans[target].ids:
                    problems.append(f"{name}: dead anchor {href}")
    return problems


def check_redirects(redirects: Path, dist: Path = DEFAULT_DIST) -> list[str]:
    """Return one message per redirect whose old page or target is not built."""
    mapping = json.loads(redirects.read_text(encoding="utf-8"))
    scans: dict[Path, PageScan] = {}
    problems = []
    for old, new in mapping.items():
        former = old.partition("#")[0]
        if not (dist / f"{former}.html").is_file():
            problems.append(f'{redirects.name}: {former} is not built, add "{former}"')
        page, _, anchor = new.partition("#")
        target = dist / f"{page}.html"
        if not target.is_file():
            problems.append(f"{redirects.name}: {old} points to a missing page {new}")
            continue
        if target not in scans:
            scans[target] = scan(target)
        if anchor and unquote(anchor) not in scans[target].ids:
            problems.append(f"{redirects.name}: {old} points to a missing anchor {new}")
    return problems


def main(argv: list[str] | None = None) -> int:
    """Print the dead links; return 1 when there is any."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST)
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument(
        "--redirects",
        type=Path,
        help="redirect map; default: redirects.json beside the dist folder",
    )
    args = parser.parse_args(argv)
    problems = check_links(args.dist, args.base)
    redirects = args.redirects or args.dist.parent / "redirects.json"
    if redirects.is_file():
        problems += check_redirects(redirects, args.dist)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
