"""SKOS concept schemes: load, match, resolve and check.

A knowledge base may keep a SKOS concept scheme, ``.skos.ttl``, with its policy,
``.skos.yaml``, next to it—at the root of its pages. The scheme is the only
source of concept labels:

- ``annotate`` finds the labels of the scheme in each section of a page, and
  writes the concepts found to ``skos.subject`` in the sidematter;
- ``index`` resolves the subjects of every chunk into the reserved ``skos``
  mapping of its metadata (``subject``, ``labels``, ``broader``, ``narrower``,
  ``related``), which ``prefix.fields`` and ``suffix.fields`` project like any
  other tag, and writes the graph tables of the database.

The Turtle file is parsed with ``rdflib``, an optional dependency of the
``skos`` extra, into a :class:`Scheme`. Everything downstream works on that
model, never on the RDF graph: ``broader`` and ``narrower`` are made inverse of
each other, and ``related`` symmetric, so a scheme may assert either side.
"""

import hashlib
import json
import logging
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

SKOS_NS = "http://www.w3.org/2004/02/skos/core#"
DCT_NS = "http://purl.org/dc/terms/"
EXTRA = "skos"
SKOS_KEY = "skos"
SUBJECT = "subject"
SCHEME_NAME = ".skos.ttl"
POLICY_NAME = ".skos.yaml"
LEGACY_SCHEME_NAME = "skos.ttl"
LEGACY_POLICY_NAME = "skos.yaml"
RESOLVED = ("labels", "broader", "narrower", "related")
HIERARCHY = ("broader", "narrower", "related")
RELATIONS = (
    "broader",
    "narrower",
    "related",
    "broaderTransitive",
    "narrowerTransitive",
    "broadMatch",
    "narrowMatch",
    "relatedMatch",
    "exactMatch",
    "closeMatch",
)
REQUIRED = {
    "skos:prefLabel": "pref",
    "skos:inScheme": "in_scheme",
    "skos:definition": "definition",
}
MISSING = {
    "skos:prefLabel": "no preferred label",
    "skos:inScheme": "not in a scheme",
    "skos:definition": "no definition",
}
DEFAULT_NAMESPACE = "urn:local:"

logger = logging.getLogger(__name__)


class SkosError(ValueError):
    """The scheme or its policy cannot be used; the message says why."""


def _rdflib() -> Any:
    """The ``rdflib`` module, or an error that names the ``skos`` extra."""
    try:
        import rdflib
    except ImportError as error:
        raise SkosError(
            "reading a SKOS scheme needs rdflib: install the extra with "
            f"pip install 'duckdb-vectors[{EXTRA}]'"
        ) from error
    return rdflib


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RelationsPolicy(_Strict):
    """The ``relations`` section of a policy."""

    allowed: list[str] = list(HIERARCHY)
    forbid_cycles: bool = True
    max_depth: int = 6

    @field_validator("allowed")
    @classmethod
    def _allowed(cls, value: list[str]) -> list[str]:
        unknown = [name for name in value if name not in RELATIONS]
        if unknown:
            raise ValueError(f"unknown SKOS relations: {', '.join(unknown)}")
        return value


class ProjectionPolicy(_Strict):
    """What ``index`` may put in the text it embeds.

    ``exclude`` names the concepts, by id or prefixed name, that stay subjects
    of their sections but whose labels are never projected, not even as the
    broader, narrower or related label of another concept: a concept that tags
    most sections pulls every vector the same way. ``max_share`` is the share
    of sections above which ``assess-skos --check`` warns about a concept.
    """

    exclude: list[str] = []
    max_share: float = 0.25

    @field_validator("max_share")
    @classmethod
    def _share(cls, value: float) -> float:
        if not 0 < value <= 1:
            raise ValueError(f"max_share {value} is not a share in (0, 1]")
        return value


class Policy(_Strict):
    """The policy of a scheme, read from ``skos.yaml``.

    ``namespace`` is the prefix every concept IRI starts with, ``language`` the
    language of the labels that are projected, ``required`` the properties every
    concept must have, ``projection`` the concepts that are never projected.
    """

    namespace: str | None = None
    language: str = "en"
    required: list[str] = ["skos:prefLabel", "skos:inScheme"]
    relations: RelationsPolicy = RelationsPolicy()
    projection: ProjectionPolicy = ProjectionPolicy()

    @field_validator("required")
    @classmethod
    def _required(cls, value: list[str]) -> list[str]:
        unknown = [name for name in value if name not in REQUIRED]
        if unknown:
            known = ", ".join(REQUIRED)
            raise ValueError(f"unknown properties {unknown}; use some of: {known}")
        return value


def policy_path(scheme: Path) -> Path:
    """The policy file that pairs with ``scheme``: ``.skos.ttl`` → ``.skos.yaml``."""
    return Path(scheme).with_suffix(".yaml")


def find_scheme(folder: Path) -> Path | None:
    """The scheme of a folder, by convention: ``.skos.ttl``, else ``skos.ttl``."""
    for name in (SCHEME_NAME, LEGACY_SCHEME_NAME):
        path = Path(folder) / name
        if path.is_file():
            return path
    return None


def load_policy(path: Path) -> Policy:
    """The policy at ``path``, or the default policy when there is no file.

    A dot scheme pairs with its dot policy; a folder that still carries the
    legacy ``skos.yaml`` is read with it until the legacy names are removed.
    """
    path = Path(path)
    if not path.is_file() and path.name == POLICY_NAME:
        legacy = path.with_name(LEGACY_POLICY_NAME)
        if legacy.is_file():
            logger.warning(
                "%s: legacy policy name; rename it to %s", legacy, POLICY_NAME
            )
            path = legacy
    if not path.is_file():
        return Policy()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return Policy.model_validate(data)
    except (yaml.YAMLError, ValidationError) as error:
        raise SkosError(f"{path}: not a valid SKOS policy: {error}") from error


class Label(BaseModel):
    """A label or a definition, with its language tag (empty when none)."""

    text: str
    language: str = ""


class Concept(BaseModel):
    """One ``skos:Concept`` of a scheme, with both sides of its relations."""

    iri: str
    pref: list[Label] = []
    alt: list[Label] = []
    hidden: list[Label] = []
    definition: list[Label] = []
    in_scheme: list[str] = []
    broader: list[str] = []
    narrower: list[str] = []
    related: list[str] = []
    relations: list[str] = []


class Finding(BaseModel):
    """One problem of a scheme: the concept and what is wrong with it."""

    concept: str
    message: str

    def __str__(self) -> str:
        return f"{self.concept}: {self.message}"


def _pick(literals: list[Label], language: str) -> str | None:
    """The literal in ``language``, else one with no language, else the first."""
    for wanted in (language, ""):
        for literal in literals:
            if literal.language == wanted:
                return literal.text
    ordered = sorted(literals, key=lambda item: (item.language, item.text))
    return ordered[0].text if ordered else None


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


class Matcher:
    """Find the concepts of a scheme in text, by their labels.

    Every preferred, alternative and hidden label is matched, case-insensitive,
    on word boundaries, longest first, without overlap. A label that several
    concepts share matches none of them, and is listed in ``shared``.
    """

    def __init__(self, scheme: "Scheme") -> None:
        owners: dict[str, set[str]] = {}
        spelled: dict[str, str] = {}
        for concept in scheme.concepts.values():
            for literal in (*concept.pref, *concept.alt, *concept.hidden):
                key = " ".join(literal.text.split()).casefold()
                if key:
                    owners.setdefault(key, set()).add(concept.iri)
                    spelled.setdefault(key, " ".join(literal.text.split()))
        self.shared = sorted(
            spelled[key] for key, iris in owners.items() if len(iris) > 1
        )
        self._owner = {
            key: next(iter(iris)) for key, iris in owners.items() if len(iris) == 1
        }
        labels = sorted(self._owner, key=lambda key: (-len(key), key))
        alternatives = "|".join(
            r"\s+".join(re.escape(word) for word in label.split()) for label in labels
        )
        self._pattern = (
            re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)
            if labels
            else None
        )

    def find(self, text: str) -> list[str]:
        """The IRIs of the concepts whose labels ``text`` holds, in order of first
        match, without duplicates."""
        if self._pattern is None:
            return []
        found = (
            self._owner.get(" ".join(match.group(0).split()).casefold())
            for match in self._pattern.finditer(text)
        )
        return _unique(iri for iri in found if iri)


class Scheme(BaseModel):
    """A concept scheme, as parsed from a Turtle file, with its policy."""

    path: str
    policy: Policy = Policy()
    concepts: dict[str, Concept] = {}
    prefixes: dict[str, str] = {}
    schemes: dict[str, str] = {}
    undefined: dict[str, list[str]] = {}

    @property
    def namespace(self) -> str:
        """The namespace of the concepts: the policy's, else the most used prefix."""
        if self.policy.namespace:
            return self.policy.namespace
        counts: dict[str, int] = {}
        for iri in self.concepts:
            for namespace in self.prefixes.values():
                if iri.startswith(namespace):
                    counts[namespace] = counts.get(namespace, 0) + 1
        if not counts:
            return DEFAULT_NAMESPACE
        return max(counts, key=lambda name: (counts[name], len(name)))

    def expand(self, name: str) -> str:
        """The IRI of a prefixed name such as ``kb:duckdb``; others are kept."""
        name = name.strip()
        if name.startswith("<") and name.endswith(">"):
            return name[1:-1]
        prefix, separator, local = name.partition(":")
        if separator and prefix in self.prefixes:
            return self.prefixes[prefix] + local
        return name

    def compact(self, iri: str) -> str:
        """The prefixed name of ``iri`` with the longest matching namespace."""
        candidates = [
            (len(namespace), prefix)
            for prefix, namespace in self.prefixes.items()
            if iri.startswith(namespace)
            and re.fullmatch(r"[\w.-]*", iri[len(namespace) :])
        ]
        if candidates:
            prefix = max(candidates)[1]
            return f"{prefix}:{iri[len(self.prefixes[prefix]) :]}"
        return iri

    def excluded(self) -> list[str]:
        """The IRIs of the concepts that are never projected, in policy order.

        A name with a prefix is expanded; a bare id is read in the namespace.
        """
        return _unique(
            self.expand(name) if ":" in name else self.namespace + name
            for name in (raw.strip() for raw in self.policy.projection.exclude)
            if name
        )

    def label(self, iri: str) -> str:
        """The preferred label of a concept, in the policy language if any."""
        concept = self.concepts.get(iri)
        picked = _pick(concept.pref, self.policy.language) if concept else None
        return picked or self.compact(iri)

    def labels(self, iri: str) -> list[str]:
        """The preferred label then the alternative labels of a concept.

        Alternative labels in the policy language, or with no language, are kept;
        when there are none, all of them. Hidden labels are never returned.
        """
        concept = self.concepts.get(iri)
        if concept is None:
            return []
        language = self.policy.language
        alt = [item for item in concept.alt if item.language in (language, "")]
        return _unique([self.label(iri), *(item.text for item in alt or concept.alt)])

    def definition(self, iri: str) -> str:
        """The definition of a concept in the policy language, or an empty text."""
        concept = self.concepts.get(iri)
        return (
            (_pick(concept.definition, self.policy.language) or "") if concept else ""
        )

    def matcher(self) -> Matcher:
        """A :class:`Matcher` of the labels of this scheme."""
        return Matcher(self)

    def resolve(
        self, subjects: Iterable[str]
    ) -> tuple[dict[str, list[str]], list[str]]:
        """The reserved ``skos`` mapping of a chunk, and the unknown subjects.

        ``subject`` lists the subjects as prefixed names; ``labels`` the labels of
        the known ones; ``broader``, ``narrower`` and ``related`` the preferred
        labels one hop away. Each list has no duplicates. A concept that the
        policy excludes from projection stays a subject and gives no label.
        """
        excluded = set(self.excluded())
        iris = _unique(self.expand(str(name)) for name in subjects)
        known = [iri for iri in iris if iri in self.concepts]
        projected = [iri for iri in known if iri not in excluded]
        unknown = [self.compact(iri) for iri in iris if iri not in self.concepts]
        mapping: dict[str, list[str]] = {
            SUBJECT: [self.compact(iri) for iri in iris],
            "labels": _unique(label for iri in projected for label in self.labels(iri)),
        }
        for relation in HIERARCHY:
            mapping[relation] = _unique(
                self.label(other)
                for iri in projected
                for other in getattr(self.concepts[iri], relation)
                if other in self.concepts and other not in excluded
            )
        return mapping, unknown

    def fingerprint(self) -> str:
        """A digest of what the scheme gives the index: labels and relations."""
        payload = json.dumps(
            [
                [iri, self.labels(iri), *(getattr(c, r) for r in HIERARCHY)]
                for iri, c in sorted(self.concepts.items())
            ]
            + [sorted(self.excluded())]
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def check(self) -> list[Finding]:
        """The findings of the policy check, in concept order."""
        findings: list[Finding] = []
        policy = self.policy
        allowed = set(policy.relations.allowed)
        for iri, concept in sorted(self.concepts.items()):
            name = self.compact(iri)
            findings += [
                Finding(concept=name, message=MISSING[required])
                for required in policy.required
                if not getattr(concept, REQUIRED[required])
            ]
            languages = [literal.language for literal in concept.pref]
            for language in sorted(
                {lang for lang in languages if languages.count(lang) > 1}
            ):
                tag = f"@{language}" if language else "with no language"
                findings.append(
                    Finding(concept=name, message=f"two preferred labels {tag}")
                )
            if policy.namespace and not iri.startswith(policy.namespace):
                findings.append(
                    Finding(
                        concept=name,
                        message=f"outside the namespace {policy.namespace}",
                    )
                )
            for relation in sorted(set(concept.relations) - allowed):
                findings.append(
                    Finding(
                        concept=name,
                        message=f"uses skos:{relation}, which the policy forbids",
                    )
                )
            for target in self.undefined.get(iri, []):
                findings.append(
                    Finding(
                        concept=name,
                        message=f"refers to {self.compact(target)}, "
                        "which is not a concept of the scheme",
                    )
                )
        for iri in self.excluded():
            if iri not in self.concepts:
                findings.append(
                    Finding(
                        concept=self.compact(iri),
                        message="excluded from projection, but not a concept "
                        "of the scheme",
                    )
                )
        if policy.relations.forbid_cycles:
            for cycle in self._cycles():
                path = " > ".join(self.compact(iri) for iri in [*cycle, cycle[0]])
                findings.append(
                    Finding(
                        concept=self.compact(cycle[0]),
                        message=f"is in a cycle of broader: {path}",
                    )
                )
        limit = policy.relations.max_depth
        for iri, depth in sorted(self._depths().items()):
            if depth > limit:
                findings.append(
                    Finding(
                        concept=self.compact(iri),
                        message=f"is {depth} levels deep, over max_depth {limit}",
                    )
                )
        return findings

    def _cycles(self) -> list[list[str]]:
        """Each cycle of ``broader`` once, starting at its smallest IRI."""
        cycles: set[tuple[str, ...]] = set()
        state: dict[str, int] = {}
        stack: list[str] = []

        def visit(iri: str) -> None:
            state[iri] = 1
            stack.append(iri)
            for parent in self.concepts[iri].broader:
                if parent not in self.concepts:
                    continue
                if state.get(parent) == 1:
                    loop = stack[stack.index(parent) :]
                    start = loop.index(min(loop))
                    cycles.add(tuple(loop[start:] + loop[:start]))
                elif parent not in state:
                    visit(parent)
            stack.pop()
            state[iri] = 2

        for iri in sorted(self.concepts):
            if iri not in state:
                visit(iri)
        return [list(cycle) for cycle in sorted(cycles)]

    def _depths(self) -> dict[str, int]:
        """The level of each concept, 1 for a concept with no broader one.

        Concepts in a cycle are left out: their depth has no meaning.
        """
        in_cycle = {iri for cycle in self._cycles() for iri in cycle}
        depths: dict[str, int] = {}

        def depth(iri: str) -> int:
            if iri not in depths:
                parents = [
                    p
                    for p in self.concepts[iri].broader
                    if p in self.concepts and p not in in_cycle
                ]
                depths[iri] = 1 + max((depth(p) for p in parents), default=0)
            return depths[iri]

        for iri in self.concepts:
            if iri not in in_cycle:
                depth(iri)
        return depths


def load_scheme(path: str | Path) -> Scheme:
    """Parse the Turtle scheme at ``path``, with the policy next to it.

    Raises :class:`SkosError` when ``rdflib`` is missing, when the file is
    missing or does not parse, or when its policy is not valid.
    """
    rdflib = _rdflib()
    path = Path(path)
    if not path.is_file():
        raise SkosError(f"{path}: SKOS scheme not found")
    policy = load_policy(policy_path(path))
    graph = rdflib.Graph(bind_namespaces="none")
    try:
        graph.parse(str(path), format="turtle")
    except Exception as error:  # rdflib raises several unrelated types
        raise SkosError(f"{path}: the SKOS scheme does not parse: {error}") from error
    skos = rdflib.Namespace(SKOS_NS)
    concepts: dict[str, Concept] = {}
    for subject in graph.subjects(rdflib.RDF.type, skos.Concept):
        if isinstance(subject, rdflib.URIRef):
            concepts[str(subject)] = Concept(iri=str(subject))

    def literals(subject: Any, predicate: Any) -> list[Label]:
        return [
            Label(text=str(value), language=value.language or "")
            for value in graph.objects(subject, predicate)
            if isinstance(value, rdflib.Literal)
        ]

    undefined: dict[str, list[str]] = {}
    for iri, concept in concepts.items():
        node = rdflib.URIRef(iri)
        concept.pref = literals(node, skos.prefLabel)
        concept.alt = literals(node, skos.altLabel)
        concept.hidden = literals(node, skos.hiddenLabel)
        concept.definition = literals(node, skos.definition)
        concept.in_scheme = sorted(
            {str(o) for o in graph.objects(node, skos.inScheme)}
            | {str(o) for o in graph.objects(node, skos.topConceptOf)}
        )
        used = {
            str(p)[len(SKOS_NS) :]
            for p in graph.predicates(node, None)
            if str(p).startswith(SKOS_NS) and str(p)[len(SKOS_NS) :] in RELATIONS
        }
        concept.relations = sorted(used)
        for relation in HIERARCHY:
            for target in graph.objects(node, skos[relation]):
                if str(target) not in concepts:
                    undefined.setdefault(iri, []).append(str(target))
    for iri, concept in concepts.items():
        node = rdflib.URIRef(iri)
        broader = {str(o) for o in graph.objects(node, skos.broader)}
        broader |= {str(s) for s in graph.subjects(skos.narrower, node)}
        narrower = {str(o) for o in graph.objects(node, skos.narrower)}
        narrower |= {str(s) for s in graph.subjects(skos.broader, node)}
        related = {str(o) for o in graph.objects(node, skos.related)}
        related |= {str(s) for s in graph.subjects(skos.related, node)}
        concept.broader = sorted(broader - {iri})
        concept.narrower = sorted(narrower - {iri})
        concept.related = sorted(related - {iri})
    schemes = {}
    for node in graph.subjects(rdflib.RDF.type, skos.ConceptScheme):
        title = graph.value(node, rdflib.URIRef(DCT_NS + "title"))
        schemes[str(node)] = str(title) if title is not None else ""
    prefixes = {
        str(prefix): str(namespace)
        for prefix, namespace in graph.namespaces()
        if str(prefix) and not str(namespace).startswith("http://www.w3.org/")
    }
    return Scheme(
        path=str(path),
        policy=policy,
        concepts=concepts,
        prefixes=prefixes,
        schemes=schemes,
        undefined={key: sorted(value) for key, value in undefined.items()},
    )


def subjects_of(metadata: Any) -> list[str]:
    """The ``skos.subject`` list of a metadata mapping: a list, or one name."""
    if not isinstance(metadata, dict):
        return []
    block = metadata.get(SKOS_KEY)
    if not isinstance(block, dict):
        return []
    value = block.get(SUBJECT)
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(item) for item in value if item is not None and str(item).strip()]
    return []


def graph_rows(
    scheme: Scheme, chunks: Iterable[Any]
) -> dict[str, list[tuple[str, ...]]]:
    """The rows of the graph tables, for ``scheme`` and the indexed ``chunks``.

    ``concepts`` holds (IRI, preferred label, definition, scheme);
    ``concept_edges`` (from IRI, to IRI, kind), with ``broader`` from the
    narrower concept to the broader one and ``related`` once per pair;
    ``chunk_subjects`` (chunk id, concept IRI) for every subject of a chunk.
    """
    concepts: list[tuple[str, ...]] = [
        (
            iri,
            scheme.label(iri),
            scheme.definition(iri),
            concept.in_scheme[0] if concept.in_scheme else "",
        )
        for iri, concept in sorted(scheme.concepts.items())
    ]
    edges: set[tuple[str, str, str]] = set()
    for iri, concept in scheme.concepts.items():
        for parent in concept.broader:
            if parent in scheme.concepts:
                edges.add((iri, parent, "broader"))
        for other in concept.related:
            if other in scheme.concepts:
                low, high = sorted((iri, other))
                edges.add((low, high, "related"))
    links: list[tuple[str, ...]] = sorted(
        {
            (str(chunk.chunk_id), scheme.expand(name))
            for chunk in chunks
            for name in subjects_of(chunk.metadata)
        }
    )
    return {
        "concepts": concepts,
        "concept_edges": sorted(edges),
        "chunk_subjects": links,
    }


# Letters that no Unicode decomposition turns into plain ones.
_LIGATURES = str.maketrans({"œ": "oe", "æ": "ae", "ß": "ss", "ø": "o", "ł": "l"})


def slug(name: str) -> str:
    """A namespace-safe name: lower case letters, digits and dashes.

    Accents fold into the plain letter, so "Maïs" gives "mais" and not "ma-s".
    """
    folded = unicodedata.normalize("NFKD", name.lower().translate(_LIGATURES))
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "knowledge-base"


def scheme_template(name: str, example: bool = True) -> str:
    """The Turtle of a new scheme, with or without an example concept."""
    header = f"""\
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix kb: <urn:local:{name}:> .

# The concept scheme of the knowledge base. annotate finds the labels of each
# concept in the pages, and index projects them with prefix.fields and
# suffix.fields. Check it with `duckdb-vectors assess-skos --check`.

kb:scheme a skos:ConceptScheme ;
  dct:title "{name} concepts"@en"""
    if not example:
        return f"{header} .\n"
    return f"""\
{header} ;
  skos:hasTopConcept kb:example .

kb:example a skos:Concept ;
  skos:inScheme kb:scheme ;
  skos:topConceptOf kb:scheme ;
  skos:prefLabel "example concept"@en ;
  skos:definition "Replace this concept with one of your own."@en .
"""


def policy_template(name: str, language: str = "en") -> str:
    """The YAML of the policy of a new scheme, for labels in ``language``."""
    return f"""\
# The policy of .skos.ttl: `assess-skos --check` and `status` check the scheme
# against it.
namespace: "urn:local:{name}:"
language: {language:<22}# the language of the labels that are projected
required:                       # skos:prefLabel, skos:inScheme, skos:definition
  - skos:prefLabel
  - skos:inScheme
relations:
  allowed: [broader, narrower, related]
  forbid_cycles: true
  max_depth: 6
projection:
  exclude: []                   # concepts kept as subjects, never embedded
  max_share: 0.25               # assess-skos --check warns above this share
"""


def _mermaid_text(text: str) -> str:
    return text.replace('"', "#quot;")


def to_mermaid(
    concepts: list[tuple[str, str]],
    edges: list[tuple[str, str, str]],
    links: list[tuple[str, str]],
) -> str:
    """A Mermaid flowchart of the concept tree and of the pages that link to it.

    ``concepts`` holds (IRI, label), ``edges`` (from IRI, to IRI, kind) and
    ``links`` (page, IRI). A ``broader`` edge is drawn from the broader concept
    down to the narrower one; ``related`` as a dotted line; a page as a
    parallelogram linked to each of its concepts.
    """
    ids = {iri: f"c{number}" for number, (iri, _) in enumerate(concepts)}
    pages = {
        page: f"p{number}" for number, page in enumerate(sorted({p for p, _ in links}))
    }
    lines = ["flowchart TD"]
    lines += [f'  {ids[iri]}["{_mermaid_text(label)}"]' for iri, label in concepts]
    lines += [f'  {node}[/"{_mermaid_text(page)}"/]' for page, node in pages.items()]
    for low, high, kind in edges:
        if low in ids and high in ids:
            if kind == "broader":
                lines.append(f"  {ids[high]} --> {ids[low]}")
            else:
                lines.append(f"  {ids[low]} -. {kind} .- {ids[high]}")
    lines += [f"  {pages[page]} -.-> {ids[iri]}" for page, iri in links if iri in ids]
    return "\n".join(lines) + "\n"


def to_turtle(
    concepts: list[tuple[str, str, str, str]],
    edges: list[tuple[str, str, str]],
    links: list[tuple[str, str]],
    namespace: str,
) -> str:
    """The concepts, their relations and the subjects of the pages, as Turtle.

    ``concepts`` holds (IRI, label, definition, scheme). A page is named
    ``<namespace>page/<source>`` and linked to its concepts with ``dct:subject``.
    """
    rdflib = _rdflib()
    from urllib.parse import quote

    skos = rdflib.Namespace(SKOS_NS)
    dct = rdflib.Namespace(DCT_NS)
    graph = rdflib.Graph(bind_namespaces="none")
    graph.bind("skos", skos)
    graph.bind("dct", dct)
    graph.bind("kb", rdflib.Namespace(namespace))
    for iri, label, definition, scheme in concepts:
        node = rdflib.URIRef(iri)
        graph.add((node, rdflib.RDF.type, skos.Concept))
        graph.add((node, skos.prefLabel, rdflib.Literal(label)))
        if definition:
            graph.add((node, skos.definition, rdflib.Literal(definition)))
        if scheme:
            graph.add((node, skos.inScheme, rdflib.URIRef(scheme)))
    for low, high, kind in edges:
        graph.add((rdflib.URIRef(low), skos[kind], rdflib.URIRef(high)))
    for page, iri in links:
        node = rdflib.URIRef(f"{namespace}page/{quote(page)}")
        graph.add((node, dct.subject, rdflib.URIRef(iri)))
    return str(graph.serialize(format="turtle"))
