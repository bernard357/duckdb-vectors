"""Read the source of the documentation site: pages, front matter, sidebar.

The three documentation guards (``docs_llms_txt.py``,
``docs_structure_check.py`` and ``docs_link_check.py``) share these helpers, so
that they agree on what a page is. A page is a ``*.md`` file of the
documentation folder whose name does not start with an underscore. A file whose
name starts with ``_`` is an include fragment, not a page.
"""

import json
import re
from collections.abc import Iterator
from pathlib import Path

import yaml
from pydantic import BaseModel

DEFAULT_ROOT = Path("documentation")
FENCE = re.compile(r"^```.*?^```", re.DOTALL | re.MULTILINE)
INCLUDE = re.compile(r"<!--@include: \./([\w.-]+)-->")
BADGE = re.compile(r"<span[^>]*>.*?</span>")
TAG = re.compile(r"<[^>]+>")


class Page(BaseModel):
    """One documentation page and the front matter that the guards read."""

    stem: str
    path: Path
    description: str = ""
    budget: int | None = None
    sidebar_label: str = ""
    body: str = ""


class SidebarItem(BaseModel):
    """A link of the sidebar, as a page stem and its label."""

    text: str
    stem: str


class SidebarGroup(BaseModel):
    """A sidebar group: its plain-text title and its links, in order."""

    text: str
    items: list[SidebarItem]


def split_front_matter(text: str) -> tuple[dict, str]:
    """Return the front matter mapping and the body of a Markdown file."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    data = yaml.safe_load(text[4:end]) or {}
    body = text[end + 4 :].lstrip("\n")
    return (data if isinstance(data, dict) else {}), body


def read_pages(root: Path = DEFAULT_ROOT) -> dict[str, Page]:
    """Return the pages of ``root`` by stem, with include fragments expanded."""
    pages = {}
    for path in sorted(root.glob("[!_]*.md")):
        meta, body = split_front_matter(path.read_text(encoding="utf-8"))
        pages[path.stem] = Page(
            stem=path.stem,
            path=path,
            description=str(meta.get("description") or "").strip(),
            budget=meta.get("budget"),
            sidebar_label=str(meta.get("sidebar_label") or "").strip(),
            body=expand_includes(body, root),
        )
    return pages


def expand_includes(body: str, root: Path) -> str:
    """Replace each VitePress include comment by the text of its fragment."""

    def load(match: re.Match[str]) -> str:
        fragment = root / match.group(1)
        if not fragment.is_file():
            return ""
        return fragment.read_text(encoding="utf-8")

    return INCLUDE.sub(load, body)


def count_words(body: str) -> int:
    """Count the words of a body, leaving out fenced code blocks."""
    return len(FENCE.sub("", body).split())


def sidebar_labels(root: Path = DEFAULT_ROOT) -> dict[str, str]:
    """Return the plain-text sidebar label of each linked page stem."""
    return {
        item.stem: TAG.sub("", BADGE.sub("", item.text)).strip()
        for group in read_sidebar(root)
        for item in group.items
    }


def _links(items: list[dict]) -> Iterator[dict]:
    """Yield the items that have a link, those of nested groups included."""
    for item in items:
        if "link" in item:
            yield item
        yield from _links(item.get("items", []))


def read_sidebar(root: Path = DEFAULT_ROOT) -> list[SidebarGroup]:
    """Return the sidebar groups from ``.vitepress/sidebar.json``."""
    raw = json.loads((root / ".vitepress" / "sidebar.json").read_text())
    groups = []
    for group in raw:
        items = [
            SidebarItem(text=item["text"], stem=item["link"].strip("/"))
            for item in _links(group["items"])
            if item["link"].startswith("/")
        ]
        groups.append(
            SidebarGroup(
                text=TAG.sub("", BADGE.sub("", group["text"])).strip(), items=items
            )
        )
    return groups


def sidebar_stems(groups: list[SidebarGroup]) -> set[str]:
    """Return every page stem linked from the sidebar."""
    return {item.stem for group in groups for item in group.items}
