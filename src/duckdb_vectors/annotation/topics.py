"""Topics: the bounded list of subjects that a collection is about.

A collection may keep a topic vocabulary, ``.topics.yaml``, at the root of its
pages. It is written by ``assess-topics``, which proposes candidates from the
pages, and curated by a person, who accepts, renames or prunes them::

    version: 1
    topics:
      - id: retrieval
        label: Retrieval
        aliases: [search, ranking]
        description: Finding the passage that answers a question.

``annotate`` matches each section of a page against the labels and the aliases,
whole word and case insensitive, and writes the labels it finds to ``topics`` in
the sidematter. A PDF gets them per page, under ``pages.<n>.topics``. Matching
is deterministic and needs no model, so an unchanged folder and an unchanged
vocabulary yield unchanged files.

The vocabulary never owns a page that carries its own ``topics``: page front
matter wins and is inherited by every section, and a section entry of the page's
front matter adds its topics to those of the page. Those sections are left out
of the sidematter.
``index`` copies the list into the metadata of every chunk under the reserved
``topics`` key, which ``prefix.fields`` and ``suffix.fields`` project like any
other list.
"""

import logging
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from duckdb_vectors.annotation.documents import (
    documents,
    is_pdf,
    markdown_chunker,
    pdf_page_texts,
    read_front_matter,
    write_sidematter,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import page_entries, read_sidematter
from duckdb_vectors.indexing import WalkRules

TOPICS_NAME = ".topics.yaml"
TOPICS_KEY = "topics"
# The largest list `assess-topics --max-topics` proposes: a curated book can
# keep every topic of its proposal.
MAX_TOPICS = 50
MIN_TOPICS = 1
_ID = re.compile(r"\A[a-z][a-z0-9-]*\Z")

logger = logging.getLogger(__name__)


class TopicsError(ValueError):
    """The topic vocabulary cannot be used; the message says why."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Topic(_Strict):
    """One topic of the vocabulary: an identifier, a label and its aliases."""

    id: str
    label: str
    aliases: list[str] = []
    description: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.match(value):
            raise ValueError(f"id {value!r} is not [a-z][a-z0-9-]*")
        return value

    @field_validator("label", "description")
    @classmethod
    def _text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("label and description cannot be empty")
        return value.strip()


class TopicList(_Strict):
    """A topic vocabulary, read from ``.topics.yaml``."""

    version: int = 1
    topics: list[Topic] = []

    @field_validator("version")
    @classmethod
    def _version(cls, value: int) -> int:
        if value != 1:
            raise ValueError(f"unsupported topics version {value}; expected 1")
        return value


def find_topics(folder: Path) -> Path | None:
    """The vocabulary of a folder, by convention: ``.topics.yaml``."""
    path = Path(folder) / TOPICS_NAME
    return path if path.is_file() else None


def validate_topics(data: Any, cap: int = MAX_TOPICS) -> TopicList:
    """A :class:`TopicList` from parsed YAML, or a :class:`TopicsError`.

    A duplicate identifier, a duplicate label, a duplicate alias inside a topic
    or more than ``cap`` topics are each reported with the offending entry.
    """
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise TopicsError("a topic vocabulary is a mapping, not a list or a scalar")
    try:
        topics = TopicList.model_validate(data)
    except ValidationError as error:
        raise TopicsError(f"not a valid topic vocabulary: {error}") from error
    ids = {topic.id for topic in topics.topics}
    if len(ids) != len(topics.topics):
        seen: set[str] = set()
        for topic in topics.topics:
            if topic.id in seen:
                raise TopicsError(f"duplicate topic id {topic.id!r}")
            seen.add(topic.id)
    labels: dict[str, str] = {}
    for topic in topics.topics:
        key = " ".join(topic.label.lower().split())
        if key in labels:
            raise TopicsError(
                f"label {topic.label!r} is used by {labels[key]!r} and {topic.id!r}"
            )
        labels[key] = topic.id
        for alias in topic.aliases:
            akey = " ".join(alias.lower().split())
            if akey == key:
                raise TopicsError(f"{topic.id}: alias {alias!r} repeats its label")
            if akey in labels and labels[akey] != topic.id:
                raise TopicsError(
                    f"{topic.id}: alias {alias!r} is the label of {labels[akey]!r}"
                )
    if not MIN_TOPICS <= len(topics.topics) <= cap:
        raise TopicsError(
            f"the vocabulary holds {len(topics.topics)} topics; keep between "
            f"{MIN_TOPICS} and {cap}"
        )
    return topics


def load_topics(path: Path) -> TopicList:
    """Parse the vocabulary at ``path``; a missing file raises."""
    path = Path(path)
    if not path.is_file():
        raise TopicsError(f"{path}: topic vocabulary not found")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise TopicsError(f"{path}: not readable as YAML: {error}") from error
    try:
        return validate_topics(data)
    except TopicsError as error:
        raise TopicsError(f"{path}: {error}") from error


class Matcher:
    """Find the topics of a vocabulary in text, by their labels and aliases.

    Every label and alias is matched, case insensitive, on word boundaries,
    longest first, without overlap. A word shared by two topics matches neither
    and is listed in ``shared``, so a vocabulary that overlaps annotates nothing
    ambiguous.
    """

    def __init__(self, topics: TopicList) -> None:
        self._ids = [topic.id for topic in topics.topics]
        owners: dict[str, set[str]] = {}
        spelled: dict[str, str] = {}
        for topic in topics.topics:
            for literal in (topic.label, *topic.aliases):
                key = " ".join(literal.split()).casefold()
                if key:
                    owners.setdefault(key, set()).add(topic.id)
                    spelled.setdefault(key, " ".join(literal.split()))
        self.shared = sorted(
            spelled[key] for key, ids in owners.items() if len(ids) > 1
        )
        self._owner = {
            key: next(iter(ids)) for key, ids in owners.items() if len(ids) == 1
        }
        self._label = {topic.id: topic.label for topic in topics.topics}
        words = sorted(self._owner, key=lambda key: (-len(key), key))
        alternatives = "|".join(
            r"\s+".join(re.escape(word) for word in label.split()) for label in words
        )
        self._pattern = (
            re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)
            if words
            else None
        )

    def find(self, text: str) -> list[str]:
        """The labels of the topics whose words ``text`` holds, in order of first
        match, without duplicates."""
        if self._pattern is None:
            return []
        found = (
            self._owner.get(" ".join(match.group(0).split()).casefold())
            for match in self._pattern.finditer(text)
        )
        return _unique(
            self._label[name] for name in (id_ for id_ in found if id_) if name
        )

    @property
    def ids(self) -> list[str]:
        """The identifiers of the vocabulary, in order."""
        return list(self._ids)


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def topics_of(metadata: Any) -> list[str]:
    """The ``topics`` list of a metadata mapping: a list, or one label."""
    if not isinstance(metadata, dict):
        return []
    value = metadata.get(TOPICS_KEY)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [
        str(item).strip() for item in value if item is not None and str(item).strip()
    ]


def section_topics(
    text: str, chunker: MarkdownChunker, matcher: Matcher
) -> dict[str, list[str]]:
    """``{section_path: [topic, ...]}`` of one page; sections with none are left
    out. A path the page repeats is described once.

    A section is matched on its breadcrumbs, the headings above it and its own,
    then on its body, so a topic named by the title of the page reaches every
    section of the page.
    """
    found: dict[str, list[str]] = {}
    for section in chunker.outline(text):
        heads = "\n".join(section.breadcrumbs) or section.title
        labels = matcher.find(f"{heads}\n{section.body}")
        merged = found.setdefault(section.path, [])
        merged += [label for label in labels if label not in merged]
    return {path: labels for path, labels in found.items() if labels}


def owned_topics(text: str) -> list[str]:
    """The ``topics`` of the page's own front matter, or ``[]`` when it has none."""
    return topics_of(read_front_matter(text))


def owned_sections(text: str, paths: list[str]) -> set[str]:
    """The sections whose topics the page's front matter sets."""
    from duckdb_vectors.chunkers.sidematter import resolve_sections

    sections = read_front_matter(text).get("sections")
    if not isinstance(sections, dict):
        return set()
    entries = {
        str(key): value for key, value in sections.items() if isinstance(value, dict)
    }
    resolved, _ = resolve_sections(entries, paths)
    return {path for path, entry in resolved.items() if topics_of(entry)}


def page_topics(
    path: Path, chunker: MarkdownChunker, matcher: Matcher
) -> dict[str, list[str]]:
    """The topics to write to the sidematter of one Markdown page.

    A page whose front matter carries ``topics`` is left alone: what the page
    says wins over the vocabulary.
    """
    text = path.read_text(encoding="utf-8")
    if owned_topics(text):
        return {}
    derived = section_topics(text, chunker, matcher)
    owned = owned_sections(text, [section.path for section in chunker.outline(text)])
    return {key: value for key, value in derived.items() if key not in owned}


def pdf_topics(
    path: Path, matcher: Matcher, chunking: dict | None = None
) -> dict[int, list[str]]:
    """``{page_number: [topic, ...]}`` of one PDF; pages with none are left out."""
    found = {
        number: matcher.find(text)
        for number, text in pdf_page_texts(path, chunking).items()
    }
    return {number: labels for number, labels in found.items() if labels}


def _without_topics(entry: Any) -> dict:
    """A sidematter entry with its ``topics`` key removed."""
    if not isinstance(entry, dict):
        return {}
    return {key: value for key, value in entry.items() if key != TOPICS_KEY}


def merge_topics(existing: Any, topics: dict[Any, list[str]]) -> dict:
    """The ``sections`` or ``pages`` mapping with ``topics`` in place of the old
    ones; other keys of existing entries are kept, an entry left empty is
    dropped."""
    merged: dict = {}
    if isinstance(existing, dict):
        for key, entry in existing.items():
            kept = _without_topics(entry)
            if kept:
                merged[key] = kept
    for key, labels in topics.items():
        merged[key] = {**dict(merged.get(key, {})), TOPICS_KEY: labels}
    return merged


def _stored(meta: dict, key: str) -> dict[str, list[str]]:
    entries = meta.get(key)
    if not isinstance(entries, dict):
        return {}
    stored = {str(name): topics_of(entry) for name, entry in entries.items()}
    return {name: value for name, value in stored.items() if value}


def _derived(
    path: Path, chunker: MarkdownChunker, matcher: Matcher, chunking: dict | None
) -> tuple[str, dict]:
    if is_pdf(path):
        return "pages", pdf_topics(path, matcher, chunking)
    return "sections", page_topics(path, chunker, matcher)


def apply_topics(
    folder: Path,
    topics: TopicList,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> int:
    """Write the topics of every document of ``folder``; returns the files changed."""
    matcher = Matcher(topics)
    _report_shared(matcher)
    chunker = markdown_chunker(chunking)
    changed = 0
    try:
        for path in documents(folder, exclude, rules, recursive):
            key, found = _derived(path, chunker, matcher, chunking)
            existing = read_sidematter(path).get(key)
            if key == "pages":
                existing = page_entries(existing, str(path))
            merged = merge_topics(existing, found)
            if key == "pages":
                merged = dict(sorted(merged.items()))
            changed += write_sidematter(path, {key: merged or None})
    finally:
        chunker.end_indexing()
    return changed


def stale_topics(
    folder: Path,
    topics: TopicList,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[str]:
    """Documents whose stored topics differ from those the vocabulary gives now."""
    matcher = Matcher(topics)
    chunker = markdown_chunker(chunking)
    stale = []
    try:
        for path in documents(folder, exclude, rules, recursive):
            key, found = _derived(path, chunker, matcher, chunking)
            wanted = {str(name): value for name, value in found.items()}
            if _stored(read_sidematter(path), key) != wanted:
                stale.append(path.relative_to(folder).as_posix())
    finally:
        chunker.end_indexing()
    return stale


def _report_shared(matcher: Matcher) -> None:
    if matcher.shared:
        logger.warning(
            "%d labels are shared by several topics and match none: %s",
            len(matcher.shared),
            ", ".join(matcher.shared),
        )
