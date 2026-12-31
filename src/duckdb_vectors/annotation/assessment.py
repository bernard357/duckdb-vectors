"""Assess a collection: propose the vocabulary that describes it, from its pages.

A vocabulary that is written from memory, before the pages are read, is either
generic enough to match nothing or shaped by what its author already believes
the collection says. ``assess-skos`` and ``assess-topics`` read the pages first
and propose a bounded vocabulary with the evidence for each candidate: the pages
it covers, the headings it sits under, and the spellings that fold into it.

The proposals are deterministic. No model runs, no page is edited, and the same
folder gives the same proposal on every run, so a person can review it as they
would review code. The two vocabularies differ only in their shape: topics are a
flat list, a scheme carries ``broader`` from the heading hierarchy. Both stop at
a documented bound—20 topics by default, a scheme depth of three—because an
unbounded vocabulary annotates every page with everything and retrieves
nothing.
"""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

import yaml
from pydantic import BaseModel

from duckdb_vectors.annotation.documents import documents, read_front_matter
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.skos import slug

if TYPE_CHECKING:
    from duckdb_vectors.annotation.topics import TopicList

MAX_TOPICS = 20
MAX_DEPTH = 3
MIN_PAGES = 2
# Below this many pages, a collection is a few long chapters rather than many
# short pages, and a term rarely names two of them: there the unit of coverage
# is the section, and a candidate qualifies when it covers MIN_SECTIONS.
SECTION_PAGES = 30
MIN_SECTIONS = 2
MAX_WORDS = 5
# The part of the passages of a cluster that must name a candidate.
CLUSTER_SHARE = 0.25
# A heading that navigates rather than names a subject, at any frequency.
FURNITURE = frozenset(
    {
        "see also",
        "next steps",
        "further reading",
        "references",
        "related",
        "table of contents",
        "appendix",
        "acknowledgements",
        "glossary",
        "index",
        "what do you need",
        "what you will build",
        "introduction",
        "conclusion",
        "definition",
        "definitions",
        "avant propos",
        "définition",
        "définitions",
        "références",
        "bibliographie",
    }
)
# A heading-only candidate that opens more than this share of the pages is
# furniture: it describes the shape of the collection, not what it is about.
FURNITURE_SHARE = 0.15
# What a term was found in, and how much a page that holds it counts.
WEIGHT = {"tag": 3, "title": 3, "heading": 2, "bold": 1, "link": 1}
KINDS = tuple(WEIGHT)
STOPWORDS = frozenset(
    """a all an and any are as at be been but by can could do does for from had
has have how i if in into is it its may more most no not of on or our shall she
so some such than that the their them then there these they this those to was we
were what when where which who why will with you your""".split()
)
# A few words that are frequent in one language and rare in the others: the most
# frequent set names the language of the pages, and so the tag of the labels.
LANGUAGE_WORDS = {
    "en": frozenset("the and of to is that for with are this be on".split()),
    "fr": frozenset("le les des et est une dans pour qui sur avec du au".split()),
    "de": frozenset("der die das und ist nicht mit den ein eine auch sich".split()),
    "es": frozenset("el los las y una para con por del se lo como".split()),
}
DEFAULT_LANGUAGE = "en"
LANGUAGE_TAG = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*$", re.MULTILINE)
_BOLD = re.compile(r"(?<!\*)\*\*(?!\s)(.{1,60}?)(?<!\s)\*\*(?!\*)")
_LINK = re.compile(r"\[([^\]\n]{1,60})\]\(([^)\s]+)\)")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
# The number of a numbered heading, as in "2.2.4 Vernalisation".
_NUMBER = re.compile(r"^\d+(?:[.\-]\d+)*[.)]?\s+(?=\S)")
# The anchor that some generators put after a heading: "Next steps {#next-steps}".
_ANCHOR = re.compile(r"\s*\{#[^{}]*\}\s*$")
# What may close a prefix shared by every page title: "Book — Chapter".
_SEPARATORS = (" — ", " – ", " - ", ": ", " | ")


class Term(BaseModel):
    """One occurrence of a candidate label in a page."""

    text: str
    kind: str
    level: int = 0
    parent: str = ""


class Candidate(BaseModel):
    """A proposed vocabulary entry, with the evidence for it."""

    label: str
    aliases: list[str] = []
    pages: list[str] = []
    kinds: dict[str, int] = {}
    parents: list[str] = []
    weight: int = 0
    sections: int = 0
    clusters: list[str] = []
    id: str = ""
    description: str = ""

    @property
    def score(self) -> int:
        """How much the pages that hold this candidate weigh."""
        return self.weight

    @property
    def detail(self) -> str:
        """Where it was found, for a description a person can read."""
        return ", ".join(
            f"{count} {kind}" for kind, count in sorted(self.kinds.items())
        )


class Cluster(BaseModel):
    """A cluster of the exploration, with the text of its passages."""

    id: str
    terms: list[str] = []
    passages: list[str] = []


class Proposal(BaseModel):
    """The outcome of an assess pass over one folder of pages."""

    pages: int = 0
    candidates: list[Candidate] = []
    matched: list[str] = []
    unmatched: list[str] = []
    folded: int = 0
    language: str = DEFAULT_LANGUAGE
    source: str = "pages"
    uncovered: list[Cluster] | None = None

    @property
    def total(self) -> int:
        return len(self.matched) + len(self.unmatched)


def normalize(text: str) -> str:
    """The key two spellings share: folded, hyphens as spaces, punctuation gone."""
    text = text.replace("-", " ").replace("_", " ")
    text = "".join(char if char.isalnum() or char.isspace() else " " for char in text)
    return " ".join(text.casefold().split())


def _usable(text: str) -> bool:
    """Whether a term may become a candidate at all."""
    words = _WORD.findall(text)
    if not 1 <= len(words) <= MAX_WORDS:
        return False
    if any(len(word) < 2 for word in words):
        return False
    content = [word for word in words if word.casefold() not in STOPWORDS]
    return bool(content) and len(" ".join(words)) <= 60


def body_of(text: str) -> str:
    """The body of a page, its front matter cut and its code blocks blanked.

    A comment in a code block, such as ``# compute the range`` in R or Python,
    reads like a heading; blanking the lines of every fenced block keeps it, and
    any bold or link inside the code, out of the candidates.
    """
    body = text.split("---\n", 2)[-1] if text.startswith("---\n") else text
    lines = body.split("\n")
    fence = ""
    for index, line in enumerate(lines):
        match = _FENCE.match(line)
        if fence:
            if match and match.group(1) == fence:
                fence = ""
            lines[index] = ""
        elif match:
            fence = match.group(1)
            lines[index] = ""
    return "\n".join(lines)


def heading_text(title: str) -> str:
    """A heading without its number and its anchor: "2.2.4 Vernalisation {#v}" is
    "Vernalisation"."""
    return _NUMBER.sub("", _ANCHOR.sub("", title.strip()), count=1)


def sections_of(body: str) -> list[str]:
    """The text of each section of a body, its heading line included."""
    starts = [match.start() for match in _HEADING.finditer(body)]
    if not starts or starts[0] > 0:
        starts.insert(0, 0)
    ends = [*starts[1:], len(body)]
    return [body[start:end] for start, end in zip(starts, ends, strict=True)]


def title_prefix(titles: list[str]) -> str:
    """The prefix every page title shares, up to a separator, or "".

    A book split into chapters often titles each one "Book — Chapter": the book
    name names nothing a page is about, and pushes a chapter title past the
    length of a label.
    """
    if len(titles) < 2:
        return ""
    common = titles[0]
    for title in titles[1:]:
        while not title.startswith(common):
            common = common[:-1]
    end = max(
        (common.rfind(sep) + len(sep) for sep in _SEPARATORS if sep in common),
        default=0,
    )
    prefix = common[:end]
    return prefix if all(len(title) > len(prefix) for title in titles) else ""


def terms_of(text: str, prefix: str = "") -> list[Term]:
    """The candidate terms of one page, with the heading each sits under.

    A term comes from the front matter (``title``, ``tags``, ``topics``), a
    heading, a bold span or the text of a link to another page; code blocks are
    left out, the number of a numbered heading is dropped, and so is ``prefix``
    from the title. The heading stack gives each term the nearest heading above
    it that opens its section, which is what ``broader`` is proposed from.
    """
    terms: list[Term] = []
    front = read_front_matter(text)
    title = front.get("title")
    if isinstance(title, str) and prefix and title.startswith(prefix):
        title = title[len(prefix) :]
    if isinstance(title, str):
        title = heading_text(title)
    if isinstance(title, str) and _usable(title):
        terms.append(Term(text=title.strip(), kind="title"))
    for key in ("tags", "topics", "keywords"):
        value = front.get(key)
        if isinstance(value, str):
            value = [value]
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and _usable(item):
                    terms.append(Term(text=item.strip(), kind="tag"))
    body = body_of(text)
    stack: list[tuple[int, str]] = []
    for match in _HEADING.finditer(body):
        level = len(match.group(1))
        title = heading_text(match.group(2))
        while stack and stack[-1][0] >= level:
            stack.pop()
        parent = stack[-1][1] if stack else ""
        stack.append((level, title))
        if _usable(title):
            # The one top heading of a page is its title, not a section heading.
            kind = "title" if level == 1 else "heading"
            terms.append(Term(text=title, kind=kind, level=level, parent=parent))
    for match in _BOLD.finditer(body):
        if _usable(match.group(1)):
            terms.append(Term(text=match.group(1).strip(), kind="bold"))
    for match in _LINK.finditer(body):
        text_of, target = match.group(1), match.group(2)
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        if not Path(target.split("#")[0]).suffix:
            continue
        if _usable(text_of):
            terms.append(Term(text=text_of.strip(), kind="link"))
    return terms


def _spelling(text: str) -> str:
    """The key under which two spellings are the same word for a reader."""
    return " ".join(text.casefold().split())


class _Group:
    """The spellings of one candidate, and the pages that hold them."""

    def __init__(self) -> None:
        self.spellings: dict[str, int] = {}
        self.kinds: dict[str, int] = {}
        self.pages: dict[str, int] = {}
        self.parents: dict[str, int] = {}

    def add(self, term: Term, page: str) -> None:
        self.spellings[term.text] = self.spellings.get(term.text, 0) + 1
        self.kinds[term.kind] = self.kinds.get(term.kind, 0) + 1
        self.pages[page] = max(self.pages.get(page, 0), WEIGHT.get(term.kind, 1))
        if term.parent and _usable(term.parent):
            self.parents[normalize(term.parent)] = (
                self.parents.get(normalize(term.parent), 0) + 1
            )

    def candidate(self) -> Candidate:
        ordered = sorted(self.spellings.items(), key=lambda item: (-item[1], item[0]))
        label = ordered[0][0]
        # A spelling that differs from the label only in case or spacing is the
        # label, not an alias: the topics check rejects an alias that repeats it.
        seen = {_spelling(label)}
        aliases = []
        for text, _ in ordered[1:]:
            if _spelling(text) not in seen:
                seen.add(_spelling(text))
                aliases.append(text)
        return Candidate(
            label=label,
            aliases=aliases,
            pages=sorted(self.pages),
            kinds={kind: count for kind, count in sorted(self.kinds.items())},
            weight=sum(self.pages.values()),
            parents=[
                key
                for key, _ in sorted(self.parents.items(), key=lambda i: (-i[1], i[0]))
            ],
        )


def _plural_fold(groups: dict[str, _Group]) -> tuple[dict[str, _Group], int]:
    """Fold a plural spelling into its singular, when both were found."""
    folded = 0
    for key in sorted(groups):
        for singular in (key[:-1], key[:-2]):
            if key.endswith(("s", "es")) and singular in groups and singular != key:
                target, extra = groups[singular], groups.pop(key)
                for text, count in extra.spellings.items():
                    target.spellings[text] = target.spellings.get(text, 0) + count
                for kind, count in extra.kinds.items():
                    target.kinds[kind] = target.kinds.get(kind, 0) + count
                for page, weight in extra.pages.items():
                    target.pages[page] = max(target.pages.get(page, 0), weight)
                for parent, count in extra.parents.items():
                    target.parents[parent] = target.parents.get(parent, 0) + count
                folded += 1
                break
    return groups, folded


def pages_of(
    folder: Path,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict[str, str]:
    """The text of every Markdown page of a folder, by its relative path."""
    return {
        path.relative_to(folder).as_posix(): path.read_text(
            encoding="utf-8", errors="replace"
        )
        for path in documents(folder, exclude, rules, recursive)
        if path.suffix.lower() in {".md", ".markdown"}
    }


def language_of(texts: Iterable[str]) -> str:
    """The language of the pages, as a BCP 47 tag for the labels of a scheme.

    A ``lang`` or ``language`` key of the front matter wins, the most frequent
    one if the pages disagree. Else the language whose frequent words the pages
    use most is picked, and English when no word of any list is found.
    """
    declared: dict[str, int] = {}
    counts = dict.fromkeys(LANGUAGE_WORDS, 0)
    for text in texts:
        front = read_front_matter(text)
        tag = front.get("lang", front.get("language"))
        if isinstance(tag, str) and LANGUAGE_TAG.match(tag.strip()):
            declared[tag.strip()] = declared.get(tag.strip(), 0) + 1
            continue
        for word in _WORD.findall(body_of(text).casefold()):
            for language, words in LANGUAGE_WORDS.items():
                if word in words:
                    counts[language] += 1
    if declared:
        return max(sorted(declared), key=lambda tag: declared[tag])
    best = max(counts, key=lambda language: counts[language])
    return best if counts[best] else DEFAULT_LANGUAGE


def collect(
    folder: Path,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> tuple[list[Candidate], int, int]:
    """Every candidate of a folder, its page count and the spellings folded."""
    texts = pages_of(folder, exclude, rules, recursive)
    pages = len(texts)
    titles = [read_front_matter(text).get("title") for text in texts.values()]
    prefix = title_prefix([t for t in titles if isinstance(t, str)])
    groups: dict[str, _Group] = {}
    for name, text in texts.items():
        for term in terms_of(text, prefix):
            key = normalize(term.text)
            if not key:
                continue
            groups.setdefault(key, _Group()).add(term, name)
    groups, folded = _plural_fold(groups)
    candidates = [group.candidate() for group in groups.values()]
    if 3 < pages < SECTION_PAGES:
        sections = [s for text in texts.values() for s in sections_of(body_of(text))]
        for candidate in candidates:
            candidate.sections = _sections_covered(candidate, sections)
    candidates = [c for c in candidates if _qualifies(c, pages)]
    limit = max(MIN_PAGES, round(pages * FURNITURE_SHARE))
    candidates = [c for c in candidates if not _structural(c, limit)]
    candidates.sort(
        key=lambda c: (-c.sections, -c.score, -len(c.pages), c.label.casefold())
    )
    return candidates, pages, folded


def _sections_covered(candidate: Candidate, sections: list[str]) -> int:
    """How many sections name the candidate, in a heading or in their text."""
    pattern = _pattern([candidate])
    return sum(1 for text in sections if pattern and pattern.search(text))


def _qualifies(candidate: Candidate, pages: int) -> bool:
    """Whether a candidate spreads enough to describe the collection.

    Up to three pages, every candidate does. Up to SECTION_PAGES, a title or a
    tag names a whole chapter and qualifies alone, and any other candidate needs
    MIN_SECTIONS sections; beyond, a candidate needs MIN_PAGES pages.
    """
    if pages <= 3 or len(candidate.pages) >= MIN_PAGES:
        return True
    if pages < SECTION_PAGES:
        if {"tag", "title"} & set(candidate.kinds):
            return True
        return candidate.sections >= MIN_SECTIONS
    return False


def _structural(candidate: Candidate, limit: int) -> bool:
    """Whether a candidate is page furniture rather than a subject.

    A heading that opens the same section of page after page—"See also", "Next
    steps"—describes the shape of the collection, not what it is about, and would
    annotate every page with everything. A navigational heading is furniture at
    any frequency, and any other heading is furniture once it opens more than
    ``limit`` pages. A term the front matter or a title carries is a subject,
    however common.
    """
    if normalize(candidate.label) in FURNITURE:
        return True
    if {"tag", "title"} & set(candidate.kinds):
        return False
    return len(candidate.pages) > limit


def _labels_of(candidates: Iterable[Candidate]) -> list[str]:
    words = sorted(
        {normalize(text) for c in candidates for text in (c.label, *c.aliases)},
        key=lambda word: (-len(word), word),
    )
    return words


def _pattern(candidates: Iterable[Candidate]) -> re.Pattern[str] | None:
    words = _labels_of(candidates)
    if not words:
        return None
    alternatives = "|".join(
        r"\s+".join(re.escape(word) for word in label.split()) for label in words
    )
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


def coverage(
    folder: Path,
    candidates: list[Candidate],
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> tuple[list[str], list[str]]:
    """The pages of ``folder`` the candidates match, and those they do not."""
    pattern = _pattern(candidates)
    matched: list[str] = []
    unmatched: list[str] = []
    for path in documents(folder, exclude, rules, recursive):
        if path.suffix.lower() not in {".md", ".markdown"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        name = path.relative_to(folder).as_posix()
        if pattern and pattern.search(text):
            matched.append(name)
        else:
            unmatched.append(name)
    return matched, unmatched


def weigh_clusters(proposal: Proposal, clusters: Iterable[Cluster]) -> None:
    """Add to ``proposal`` the clusters that each candidate covers.

    A candidate covers a cluster when its label or an alias is in at least a
    quarter of the passages, the share that ``assign_labels`` gives a label to.
    The clusters that no candidate covers are in ``uncovered``: their subject has
    no name yet. The candidates and their order do not change.
    """
    proposal.uncovered = []
    patterns = [(item, _pattern([item])) for item in proposal.candidates]
    for cluster in clusters:
        covered = False
        for candidate, pattern in patterns:
            if pattern is None or not cluster.passages:
                continue
            named = sum(1 for text in cluster.passages if pattern.search(text))
            if named / len(cluster.passages) >= CLUSTER_SHARE:
                candidate.clusters.append(cluster.id)
                covered = True
        if not covered:
            proposal.uncovered.append(cluster)


def assess_topics(
    folder: Path,
    max_topics: int = MAX_TOPICS,
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> Proposal:
    """The bounded topic proposal of a folder, with its coverage report."""
    candidates, pages, folded = collect(folder, exclude, rules, recursive)
    selected = candidates[:max_topics]
    matched, unmatched = coverage(folder, selected, exclude, rules, recursive)
    return Proposal(
        pages=pages,
        candidates=selected,
        matched=matched,
        unmatched=unmatched,
        folded=folded,
    )


def _bound_depth(candidates: list[Candidate], depth: int = MAX_DEPTH) -> None:
    """Drop the ``broader`` links that would put a concept below ``depth``."""
    keys = {normalize(candidate.label): candidate for candidate in candidates}
    depths: dict[str, int] = {}

    def parent_of(candidate: Candidate) -> Candidate | None:
        for key in candidate.parents:
            found = keys.get(key)
            if found is not None and found is not candidate:
                return found
        return None

    def level(candidate: Candidate, seen: frozenset[str] = frozenset()) -> int:
        key = normalize(candidate.label)
        if key in depths:
            return depths[key]
        if key in seen:
            return 1
        parent = parent_of(candidate)
        depths[key] = 1 if parent is None else 1 + level(parent, seen | {key})
        return depths[key]

    for candidate in candidates:
        level(candidate)
    for candidate in candidates:
        if level(candidate) > depth:
            candidate.parents = []


def assess_skos(
    folder: Path,
    max_concepts: int = MAX_TOPICS,
    depth: int = MAX_DEPTH,
    exclude: tuple[Path, ...] = (),
    topics: "TopicList | None" = None,
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> Proposal:
    """The bounded concept proposal of a folder, ``broader`` from the headings.

    A curated topic list, when given, is the proposal instead: a person already
    chose its labels, aliases and descriptions, so every topic becomes a concept
    with its id, none is cut to the bound, and only the hierarchy is left to add.
    """
    if topics is not None:
        return _seeded(folder, topics, exclude, rules, recursive)
    candidates, pages, folded = collect(folder, exclude, rules, recursive)
    selected = candidates[:max_concepts]
    _bound_depth(selected, depth)
    matched, unmatched = coverage(folder, selected, exclude, rules, recursive)
    return Proposal(
        pages=pages,
        candidates=selected,
        matched=matched,
        unmatched=unmatched,
        folded=folded,
        language=language_of(pages_of(folder, exclude, rules, recursive).values()),
    )


def _seeded(
    folder: Path,
    topics: "TopicList",
    exclude: tuple[Path, ...],
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> Proposal:
    """The concepts of a curated topic list, with the pages they cover."""
    texts = pages_of(folder, exclude, rules, recursive)
    candidates = [
        Candidate(
            label=topic.label,
            aliases=list(topic.aliases),
            id=topic.id,
            description=topic.description,
        )
        for topic in topics.topics
    ]
    matched, unmatched = coverage(folder, candidates, exclude, rules, recursive)
    return Proposal(
        pages=len(texts),
        candidates=candidates,
        matched=matched,
        unmatched=unmatched,
        language=language_of(texts.values()),
        source="topics",
    )


def _quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def description_of(candidate: Candidate, pages: int) -> str:
    """The draft description of a candidate; a person rewrites it."""
    if candidate.description:
        return candidate.description
    sections = f", {candidate.sections} sections" if candidate.sections else ""
    return (
        f"Proposed from the pages: found in {candidate.detail} on "
        f"{len(candidate.pages)} of {pages}{sections}. Rewrite this description."
    )


def _scalar(text: str) -> str:
    """``text`` as a YAML flow scalar, quoted only where YAML needs it."""
    dumped = yaml.safe_dump(
        [text], default_flow_style=True, allow_unicode=True, width=1_000_000
    )
    return dumped.strip()[1:-1]


def topics_yaml(proposal: Proposal) -> str:
    """The YAML of a ``.topics.yaml`` draft."""
    lines = ["version: 1", "topics:"]
    for candidate in proposal.candidates:
        lines.append(f"  - id: {slug(candidate.label)}")
        lines.append(f"    label: {_scalar(candidate.label)}")
        if candidate.aliases:
            aliases = ", ".join(_scalar(alias) for alias in candidate.aliases)
            lines.append(f"    aliases: [{aliases}]")
        lines.append(
            f"    description: {_scalar(description_of(candidate, proposal.pages))}"
        )
    return "\n".join(lines) + "\n"


def scheme_turtle(proposal: Proposal, name: str, language: str | None = None) -> str:
    """The Turtle of a ``.skos.ttl`` draft, with ``broader`` where one was found.

    The labels are tagged with ``language``, by default the language of the pages.
    """
    language = language or proposal.language
    ids = {normalize(c.label): c.id or slug(c.label) for c in proposal.candidates}
    tops = [c for c in proposal.candidates if not _parent_of(c, ids)]
    lines = [
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .",
        "@prefix dct: <http://purl.org/dc/terms/> .",
        f"@prefix kb: <urn:local:{name}:> .",
        "",
        "# Proposed by `duckdb-vectors assess-skos`; curate it, then run `annotate`.",
        "# Check it with `duckdb-vectors assess-skos --check`.",
        "",
        "kb:scheme a skos:ConceptScheme ;",
        f'  dct:title "{_quote(name)} concepts"@{language} ;',
    ]
    for index, candidate in enumerate(tops):
        end = " ." if index == len(tops) - 1 else " ;"
        lines.append(f"  skos:hasTopConcept kb:{ids[normalize(candidate.label)]}{end}")
    for candidate in proposal.candidates:
        key = normalize(candidate.label)
        lines += ["", f"kb:{ids[key]} a skos:Concept ;", "  skos:inScheme kb:scheme ;"]
        if not _parent_of(candidate, ids):
            lines.append("  skos:topConceptOf kb:scheme ;")
        else:
            lines.append(f"  skos:broader kb:{ids[_parent_of(candidate, ids)]} ;")
        lines.append(f'  skos:prefLabel "{_quote(candidate.label)}"@{language} ;')
        for alias in candidate.aliases:
            lines.append(f'  skos:altLabel "{_quote(alias)}"@{language} ;')
        lines.append(
            f'  skos:definition "{_quote(description_of(candidate, proposal.pages))}"'
            f"@{language} ."
        )
    return "\n".join(lines) + "\n"


def _parent_of(candidate: Candidate, ids: dict[str, str]) -> str:
    for key in candidate.parents:
        if key in ids and ids[key] != ids[normalize(candidate.label)]:
            return key
    return ""
