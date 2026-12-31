"""Read the vocabulary of a knowledge base, and add approved entries to it.

The vocabulary is made of topics, in ``.topics.yaml``, and of concepts, in
``.skos.ttl``. Additions keep every line that exists, except the list of other
names of a topic that gets one. The result passes the checks of the vocabulary
before anything is written: all the additions are applied, or none.
"""

import json
import re
import tempfile
from collections.abc import Iterable, Mapping
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from duckdb_vectors.annotation.topics import (
    TOPICS_NAME,
    TopicList,
    TopicsError,
    find_topics,
    load_topics,
    validate_topics,
)
from duckdb_vectors.annotation.topics import Matcher as TopicMatcher
from duckdb_vectors.edits import (
    LabelError,
    append_to_sequence,
    flow,
    insert,
    line_end,
    load_mapping,
    read_text,
    replace_file,
    top_mapping,
    value_of,
    verify,
    with_lines_of,
)
from duckdb_vectors.filters import closest
from duckdb_vectors.skos import (
    SCHEME_NAME,
    SKOS_NS,
    Scheme,
    SkosError,
    find_scheme,
    load_scheme,
    policy_path,
    policy_template,
    scheme_template,
    slug,
)

MAX_CHANGES = 50
_LOCAL_NAME = re.compile(r"[A-Za-z0-9](?:[\w-]*[A-Za-z0-9])?")


class Vocabulary(BaseModel):
    """The topics and the concepts of a knowledge base, with their files."""

    topics_path: Path
    scheme_path: Path
    topics: TopicList | None = None
    scheme: Scheme | None = None
    problems: list[str] = []

    def size(self) -> int:
        """The number of topics and concepts."""
        topics = len(self.topics.topics) if self.topics else 0
        return topics + (len(self.scheme.concepts) if self.scheme else 0)


def read_vocabulary(
    folder: Path, topics_path: str | None = None, scheme_path: str | None = None
) -> Vocabulary:
    """The vocabulary at the given paths, else at the usual names in ``folder``.

    A part that cannot be read is absent, and ``problems`` says why.
    """
    topics_file = Path(topics_path) if topics_path else find_topics(folder)
    scheme_file = Path(scheme_path) if scheme_path else find_scheme(folder)
    found = Vocabulary(
        topics_path=topics_file or folder / TOPICS_NAME,
        scheme_path=scheme_file or folder / SCHEME_NAME,
    )
    if found.topics_path.is_file():
        try:
            found.topics = load_topics(found.topics_path)
        except TopicsError as error:
            found.problems.append(str(error))
    if found.scheme_path.is_file():
        try:
            found.scheme = load_scheme(found.scheme_path)
        except SkosError as error:
            found.problems.append(str(error))
    return found


def _iri_of(scheme: Scheme, name: str) -> str:
    """The IRI of a concept id, given with or without its prefix."""
    name = name.strip()
    return scheme.expand(name) if ":" in name else scheme.namespace + name


def resolve_label(
    vocabulary: Vocabulary, label: str
) -> tuple[Literal["topic", "concept"], str]:
    """The kind of ``label``, and how sidematter files write it.

    Raises:
        LabelError: no topic and no concept has this name.
    """
    wanted = " ".join(label.split()).casefold()
    names: list[str] = []
    for topic in vocabulary.topics.topics if vocabulary.topics else []:
        if wanted in (topic.id, topic.label.casefold()):
            return "topic", topic.label
        names += [topic.label]
    scheme = vocabulary.scheme
    if scheme is not None:
        iri = _iri_of(scheme, label)
        if iri in scheme.concepts:
            return "concept", scheme.compact(iri)
        names += [scheme.compact(iri) for iri in scheme.concepts]
    reason = f"unknown label {label!r}; "
    if names:
        reason += f"valid labels: {closest(label, names)}"
    else:
        reason += "the knowledge base has no vocabulary: add entries first"
    raise LabelError("; ".join([reason, *vocabulary.problems]))


def words_of(vocabulary: Vocabulary, kind: str, name: str) -> str:
    """The name and the description of a label, to compare them with a text."""
    if kind == "concept" and vocabulary.scheme is not None:
        iri = vocabulary.scheme.expand(name)
        words = [vocabulary.scheme.label(iri), vocabulary.scheme.definition(iri)]
    else:
        topics = vocabulary.topics.topics if vocabulary.topics else []
        about = next((item.description for item in topics if item.label == name), "")
        words = [name, about]
    return ". ".join(word for word in words if word)


class Change(BaseModel):
    """One addition to the vocabulary."""

    model_config = ConfigDict(extra="forbid")

    add: Literal["topic", "concept", "aliases"]
    label: str = Field(default="", description="Name of the topic or concept")
    id: str = Field(default="", description="Made from the label by default")
    description: str = ""
    broader: str = Field(default="", description="Id of the parent concept")
    aliases: list[str] = []
    of: str = Field(default="", description="With aliases: the topic or concept")


def _clean(change: Change) -> Change:
    """``change`` with single spaces, and its required fields.

    Raises:
        LabelError: a field is missing, or does not apply.
    """
    one_line = {
        name: " ".join(getattr(change, name).split())
        for name in ("label", "id", "description", "broader", "of")
    }
    aliases = [" ".join(alias.split()) for alias in change.aliases]
    change = change.model_copy(
        update={**one_line, "aliases": list(dict.fromkeys(filter(None, aliases)))}
    )
    if change.add == "aliases":
        if not change.of or not change.aliases:
            raise LabelError("aliases need `of`, a topic or a concept, and `aliases`")
    elif not change.label:
        raise LabelError(f"a {change.add} needs a label")
    if change.broader and change.add != "concept":
        raise LabelError(f"{change.label or change.of!r}: only a concept has `broader`")
    return change


def _add_topic(text: str, entry: dict[str, Any]) -> str:
    root = top_mapping(text)
    held = value_of(root, "topics")
    if held is None:
        separator = "" if not text or text.endswith("\n") else "\n"
        return text + with_lines_of(
            text, separator + "topics:\n" + _indented([entry], "  ")
        )
    key, node = held
    if isinstance(node, yaml.SequenceNode) and (node.value or not node.flow_style):
        lines = [f"{name}: {flow(value)}" for name, value in entry.items()]
        return append_to_sequence(text, node, ["\n".join(lines)], [flow(entry)])
    # An empty list, or no value at all.
    start, end = key.end_mark.index + 1, node.end_mark.index
    end = max(start, end)
    return (
        text[:start]
        + with_lines_of(text, "\n" + _indented([entry], "  ").rstrip("\n"))
        + text[end:]
    )


def _indented(entries: list[dict[str, Any]], margin: str) -> str:
    return "".join(
        f"{margin}{'- ' if number == 0 else '  '}{name}: {flow(value)}\n"
        for entry in entries
        for number, (name, value) in enumerate(entry.items())
    )


def _id_of(node: Any) -> str:
    held = value_of(node, "id")
    return str(held[1].value) if held else ""


def _add_topic_aliases(text: str, topic_id: str, aliases: list[str]) -> str:
    held = value_of(top_mapping(text), "topics")
    entries = held[1].value if held else []
    node = next(item for item in entries if _id_of(item) == topic_id)
    names = [flow(alias) for alias in aliases]
    known = value_of(node, "aliases")
    if known is not None and isinstance(known[1], yaml.SequenceNode):
        return append_to_sequence(text, known[1], names, names)
    line = f"aliases: [{', '.join(names)}]"
    if node.flow_style:
        return insert(text, node.value[-1][1].end_mark.index, f", {line}")
    label = value_of(node, "label")
    assert label is not None  # the vocabulary was validated
    at = line_end(text, label[1].end_mark.index)
    newline = "" if text[:at].endswith("\n") else "\n"
    margin = " " * node.start_mark.column
    return insert(text, at, f"{newline}{margin}{line}\n")


def _topic_id(change: Change) -> str:
    """The id of a new topic, which starts with a letter."""
    made = slug(change.label)
    return change.id or (made if made[0].isalpha() else f"topic-{made}")


def _shared(before: Iterable[str], after: Iterable[str]) -> list[str]:
    """The names that belong to several entries, and did not before."""
    old = {name.casefold() for name in before}
    return [name for name in after if name.casefold() not in old]


def add_topics(text: str, changes: list[Change]) -> tuple[str, list[str]]:
    """``text`` of a topic list with the changes, and the ids that they concern.

    Raises:
        LabelError: a change that breaks a rule of the vocabulary.
    """
    data = load_mapping(text)
    expected = {**data, "topics": [dict(item) for item in data.get("topics") or []]}
    before = TopicList.model_validate({"topics": data.get("topics") or []}).topics
    names = {topic.id: topic.id for topic in before}
    names |= {topic.label.casefold(): topic.id for topic in before}
    ids = []
    for change in changes:
        if change.add == "topic":
            entry: dict[str, Any] = {"id": _topic_id(change), "label": change.label}
            if change.aliases:
                entry["aliases"] = change.aliases
            if change.description:
                entry["description"] = change.description
            text = _add_topic(text, entry)
            expected["topics"].append(entry)
            names |= {entry["id"]: entry["id"], change.label.casefold(): entry["id"]}
            ids.append(entry["id"])
            continue
        topic_id = names.get(change.of.casefold(), "")
        if not topic_id:
            raise LabelError(f"aliases of {change.of!r}: add it before them")
        entry = next(item for item in expected["topics"] if item["id"] == topic_id)
        held = entry.get("aliases") or []
        fresh = [alias for alias in change.aliases if alias not in held]
        if fresh:
            text = _add_topic_aliases(text, topic_id, fresh)
            entry["aliases"] = [*held, *fresh]
        ids.append(topic_id)
    if "version" not in data and "version" in (yaml.safe_load(text) or {}):
        expected["version"] = 1
    verify(text, expected)
    try:
        after = validate_topics(expected)
    except TopicsError as error:
        raise LabelError(str(error)) from error
    shared = _shared(
        TopicMatcher(TopicList(topics=before)).shared, TopicMatcher(after).shared
    )
    if shared:
        raise LabelError(f"used by two topics: {', '.join(shared)}")
    return text, ids


def _literal(text: str, language: str) -> str:
    quoted = json.dumps(text, ensure_ascii=False)
    return f"{quoted}@{language}" if language else quoted


def _term(text: str, namespace: str, name: str, usual: str) -> str:
    """A name of a vocabulary, short when the file declares the usual prefix."""
    declared = rf"(?im)^\s*@?prefix\s+{usual}:\s*<{re.escape(namespace)}>"
    if len(re.findall(rf"(?im)^\s*@?prefix\s+{usual}:", text)) == 1 and re.search(
        declared, text
    ):
        return f"{usual}:{name}"
    return f"<{namespace}{name}>"


def add_concepts(
    text: str, scheme: Scheme, changes: list[Change]
) -> tuple[str, list[str]]:
    """``text`` of a scheme with the changes at its end, and their concept ids.

    Raises:
        LabelError: a change that breaks a rule of the vocabulary.
    """

    def skos(name: str) -> str:
        return _term(text, SKOS_NS, name, "skos")

    def written(iri: str) -> str:
        short = scheme.compact(iri)
        return f"<{iri}>" if short == iri else short

    language = scheme.policy.language
    known = set(scheme.concepts)
    used = [name for concept in scheme.concepts.values() for name in concept.in_scheme]
    home = max(sorted(set(used)), key=used.count) if used else None
    home = home or next(iter(sorted(scheme.schemes)), None)
    blocks, iris = [], []
    for change in changes:
        if change.add == "concept":
            iri = _iri_of(scheme, change.id or slug(change.label))
            local = iri.removeprefix(scheme.namespace)
            if local == iri or not _LOCAL_NAME.fullmatch(local):
                raise LabelError(
                    f"{change.id!r} is not an id: use letters, digits and dashes, "
                    f"in the namespace {scheme.namespace}"
                )
            if iri in known:
                raise LabelError(f"the concept {scheme.compact(iri)} exists already")
            lines = [f"{written(iri)} a {skos('Concept')}"]
            if home:
                lines.append(f"{skos('inScheme')} {written(home)}")
            lines.append(f"{skos('prefLabel')} {_literal(change.label, language)}")
            lines += [
                f"{skos('altLabel')} {_literal(alias, language)}"
                for alias in change.aliases
            ]
            if change.description:
                text_of = _literal(change.description, language)
                lines.append(f"{skos('definition')} {text_of}")
            if change.broader:
                parent = _iri_of(scheme, change.broader)
                if parent not in known:
                    names = [scheme.compact(name) for name in known]
                    raise LabelError(
                        f"unknown parent {change.broader!r} of {change.label!r}"
                        + (
                            f"; valid concepts: {closest(change.broader, names)}"
                            if names
                            else ""
                        )
                    )
                lines.append(f"{skos('broader')} {written(parent)}")
            elif home:
                lines.append(f"{skos('topConceptOf')} {written(home)}")
            known.add(iri)
        else:
            iri = _iri_of(scheme, change.of)
            if iri not in known:
                raise LabelError(f"aliases of {change.of!r}: add it before them")
            held = scheme.labels(iri)
            fresh = [alias for alias in change.aliases if alias not in held]
            lines = [
                f"{skos('altLabel')} {_literal(alias, language)}" for alias in fresh
            ]
            if lines:
                lines[0] = f"{written(iri)} {lines[0]}"
        if lines:
            blocks.append(" ;\n  ".join(lines) + " .\n")
        iris.append(iri)
    separator = "" if not text or text.endswith("\n") else "\n"
    added = separator + "".join(f"\n{block}" for block in blocks)
    text += with_lines_of(text, added) if blocks else ""
    _check_scheme(text, scheme, iris)
    return text, [scheme.compact(iri) for iri in iris]


def _check_scheme(text: str, scheme: Scheme, iris: list[str]) -> None:
    """Load the candidate, and refuse the problems that the scheme had not.

    Raises:
        LabelError: with every new problem.
    """
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / SCHEME_NAME
        path.write_bytes(text.encode("utf-8"))
        try:
            candidate = load_scheme(path)
        except SkosError as error:
            raise LabelError("the scheme would no longer parse") from error
    candidate.policy = scheme.policy
    old = {str(finding) for finding in scheme.check()}
    problems = [str(item) for item in candidate.check() if str(item) not in old]
    problems += [
        f"{name!r} is used by two concepts"
        for name in _shared(scheme.matcher().shared, candidate.matcher().shared)
    ]
    missing = (set(scheme.concepts) | set(iris)) - set(candidate.concepts)
    problems += [f"{scheme.compact(iri)} would be missing" for iri in sorted(missing)]
    if problems:
        raise LabelError("; ".join(problems))


def _new_names(changes: list[Change]) -> dict[str, str]:
    """The kind of each entry that ``changes`` add, by its possible names."""
    names: dict[str, str] = {}
    for change in changes:
        if change.add == "topic":
            names[change.label.casefold()] = names[_topic_id(change)] = "topic"
        elif change.add == "concept":
            names[(change.id or slug(change.label)).rpartition(":")[2]] = "concept"
    return names


def _is_concept(vocabulary: Vocabulary, change: Change, new: dict[str, str]) -> bool:
    """Whether a change is about concepts.

    Raises:
        LabelError: other names of an entry that does not exist.
    """
    if change.add != "aliases":
        return change.add == "concept"
    kind = new.get(change.of.casefold()) or new.get(change.of.rpartition(":")[2])
    return (kind or resolve_label(vocabulary, change.of)[0]) == "concept"


def _added_lines(before: str, after: str) -> str:
    old, new = before.splitlines(), after.splitlines()
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    return "\n".join(
        line
        for tag, _, _, start, end in matcher.get_opcodes()
        if tag != "equal"
        for line in new[start:end]
    ).strip("\n")


def _has_topics(text: str) -> bool:
    """Whether a topic list has entries; a new list may have none yet."""
    return bool(load_mapping(text).get("topics"))


def extend_vocabulary(
    vocabulary: Vocabulary,
    changes: Iterable[Change],
    name: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply every change, or none when one breaks a rule.

    ``name`` is the title of the knowledge base, for a first concept scheme.

    Raises:
        LabelError: with the reason of the refusal.
    """
    cleaned = [_clean(change) for change in changes]
    new = _new_names(cleaned)
    topics: list[Change] = []
    concepts: list[Change] = []
    for change in cleaned:
        about = _is_concept(vocabulary, change, new)
        (concepts if about else topics).append(change)
    files: dict[Path, tuple[str, str]] = {}
    ids: list[str] = []
    if topics:
        path = vocabulary.topics_path
        before = read_text(path)
        if vocabulary.topics is None and _has_topics(before):
            raise LabelError("; ".join(vocabulary.problems))
        after, added = add_topics(before or "version: 1\n", topics)
        files[path] = (before, after)
        ids += added
    if concepts:
        path = vocabulary.scheme_path
        before = read_text(path)
        scheme = vocabulary.scheme
        if scheme is None:
            if before.strip():
                raise LabelError("; ".join(vocabulary.problems))
            base, scheme = _first_scheme(path, slug(name), files)
        else:
            base = before
        after, added = add_concepts(base, scheme, concepts)
        files[path] = (before, after)
        ids += added
    files = {path: pair for path, pair in files.items() if pair[0] != pair[1]}
    if not dry_run:
        _replace_all(files)
    answer: dict[str, Any] = {
        "written": bool(files) and not dry_run,
        "files": [path.name for path in files],
        "entries": ids,
    }
    if dry_run:
        answer["text"] = {
            path.name: _added_lines(*pair) for path, pair in files.items()
        }
    return answer


def _first_scheme(
    path: Path, name: str, files: dict[Path, tuple[str, str]]
) -> tuple[str, Scheme]:
    """The text of a scheme without concept; its policy joins ``files``.

    Raises:
        LabelError: the support for concepts is not installed.
    """
    text = scheme_template(name, example=False)
    policy = policy_path(path)
    if not policy.is_file():
        files[policy] = ("", policy_template(name))
    with tempfile.TemporaryDirectory() as folder:
        candidate = Path(folder) / SCHEME_NAME
        candidate.write_text(text, encoding="utf-8")
        policy_text = files[policy][1] if policy in files else read_text(policy)
        policy_path(candidate).write_text(policy_text, encoding="utf-8")
        try:
            return text, load_scheme(candidate)
        except SkosError as error:
            raise LabelError(str(error)) from error


def _replace_all(files: Mapping[Path, tuple[str, str]]) -> None:
    """Replace every file, or put back those already replaced.

    Raises:
        LabelError: a file changed since it was read, or cannot be written.
    """
    done: list[Path] = []
    try:
        for path, (before, after) in files.items():
            if read_text(path) != before:
                raise LabelError(f"{path.name} has just changed: try again")
            replace_file(path, after)
            done.append(path)
    except (OSError, LabelError) as error:
        for path in done:
            if files[path][0]:
                replace_file(path, files[path][0])
            else:
                path.unlink(missing_ok=True)
        if isinstance(error, LabelError):
            raise
        raise LabelError(f"cannot write the vocabulary: {error.strerror}") from error
