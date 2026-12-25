"""Adding approved entries to the topics and to the concepts."""

import os
import shutil
from pathlib import Path

import pytest
import yaml

from duckdb_vectors.annotation.topics import load_topics
from duckdb_vectors.edits import LabelError
from duckdb_vectors.skos import load_scheme
from duckdb_vectors.vocabulary import (
    Change,
    extend_vocabulary,
    read_vocabulary,
    resolve_label,
)

SKOS = Path(__file__).resolve().parent.parent / "fixtures" / "skos"
TOPICS = """\
# The subjects that we agreed on.
version: 1
topics:
  # the first one
  - id: engine
    label: Engine  # short
    aliases: [motor, turbine]
    description: What pushes.

  - id: wing
    label: Wing
# the end
"""


def extend(folder, *changes, dry_run=False):
    vocabulary = read_vocabulary(folder)
    items = [Change(**change) for change in changes]
    return extend_vocabulary(vocabulary, items, "My base", dry_run)


def topic(label, **fields):
    return {"add": "topic", "label": label, **fields}


def concept(label, **fields):
    return {"add": "concept", "label": label, **fields}


@pytest.fixture
def folder(tmp_path):
    (tmp_path / ".topics.yaml").write_text(TOPICS)
    return tmp_path


@pytest.fixture
def skos(folder):
    pytest.importorskip("rdflib")
    for name in (".skos.ttl", ".skos.yaml"):
        shutil.copyfile(SKOS / name, folder / name)
    return folder


def kept_in_order(before: str, after: str) -> bool:
    """Whether every line of ``before`` is still there, in the same order."""
    lines = iter(after.splitlines())
    return all(line in lines for line in before.splitlines())


@pytest.mark.requirement("170-knowledge-loop", "FR-017", "FR-018")
def test_topics_are_added_at_the_end_and_nothing_else_changes(folder):
    answer = extend(
        folder, topic("Cabin crew", description="Who: serves."), topic("2D")
    )
    assert answer == {
        "written": True,
        "files": [".topics.yaml"],
        "entries": ["cabin-crew", "topic-2d"],
    }
    text = (folder / ".topics.yaml").read_text()
    assert kept_in_order(TOPICS, text)
    assert text.endswith("# the end\n")
    topics = load_topics(folder / ".topics.yaml").topics
    assert [item.id for item in topics] == ["engine", "wing", "cabin-crew", "topic-2d"]
    assert topics[2].description == "Who: serves."


@pytest.mark.requirement("170-knowledge-loop", "FR-017", "FR-018")
@pytest.mark.parametrize(
    "text",
    [
        "version: 1\ntopics:\n- id: engine\n  label: Engine\n",
        "version: 1\ntopics:\n- id: engine\n  label: Engine",
        "topics:\n    -   id: engine\n        label: Engine\n",
        "topics:\n  - label: Engine\n    id: engine\n    aliases:\n      - a\n"
        "      - b\n",
        "topics:\n  - {id: engine, label: Engine}\n",
        "topics: [{id: engine, label: Engine}]\nversion: 1\n",
        "topics:\n  - id: engine\n    label: Engine\n    description: |\n      Two\n"
        "      lines\n\nversion: 1\n",
        "topics:\n  - id: engine\n    label: Engine\n    description: >-\n      Two\n"
        "      lines\n",
        "topics:\r\n  - id: engine\r\n    label: Engine\r\n",
        'topics:\n  - id: engine\n    label: "Engine"\n    aliases: []\n',
        "topics:\n  - id: engine\n    label: Engine\n    description: on\n"
        "      several lines\n",
    ],
)
def test_every_layout_of_the_list_is_kept(tmp_path, text):
    path = tmp_path / ".topics.yaml"
    path.write_bytes(text.encode())
    held = load_topics(path).topics[0]
    extend(
        tmp_path,
        topic("Wing", aliases=["flap, slat", "x: y"]),
        topic("Tail"),
        {"add": "aliases", "of": "Engine", "aliases": ["motor", "power plant"]},
    )
    found = load_topics(path).topics
    assert [item.label for item in found] == ["Engine", "Wing", "Tail"]
    assert found[0].aliases == [*held.aliases, "motor", "power plant"]
    assert found[0].description == held.description
    assert found[1].aliases == ["flap, slat", "x: y"]
    raw = path.read_bytes().decode()
    assert raw.count("\r\n") == (raw.count("\n") if "\r\n" in text else 0)


@pytest.mark.requirement("170-knowledge-loop", "FR-017")
@pytest.mark.parametrize(
    "text", [None, "", "version: 1\n", "version: 1\ntopics: []\n", "topics:\n"]
)
def test_a_first_topic_creates_or_fills_the_list(tmp_path, text):
    path = tmp_path / ".topics.yaml"
    if text is not None:
        path.write_text(text)
    extend(tmp_path, topic("Engine"))
    assert [item.id for item in load_topics(path).topics] == ["engine"]


@pytest.mark.requirement("170-knowledge-loop", "FR-019")
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (topic("engine"), "duplicate topic id"),
        (topic("Engine", id="other"), "is used by"),
        (topic("Fan", aliases=["wing"]), "is the label of"),
        (topic("Fan", aliases=["Motor"]), "used by two topics"),
        (topic("Fan", id="Bad id"), "is not"),
        (topic(""), "needs a label"),
        (topic("Fan", broader="engine"), "only a concept"),
        ({"add": "aliases", "of": "wing"}, "aliases need"),
        ({"add": "aliases", "of": "tail", "aliases": ["x"]}, "unknown label 'tail'"),
    ],
)
def test_one_wrong_change_refuses_them_all(folder, change, reason):
    with pytest.raises(LabelError, match=reason):
        extend(folder, topic("Valid"), change)
    assert (folder / ".topics.yaml").read_text() == TOPICS


@pytest.mark.parametrize("new", [topic("Cabin"), concept("Cabin")])
def test_aliases_of_an_entry_of_the_same_request(skos, new):
    aliases = {"add": "aliases", "of": "cabin", "aliases": ["seats"]}
    with pytest.raises(LabelError, match="add it before them"):
        extend(skos, aliases, new)
    extend(skos, new, aliases)
    assert (
        "seats"
        in (skos / ".topics.yaml").read_text() + (skos / ".skos.ttl").read_text()
    )


@pytest.mark.requirement("170-knowledge-loop", "FR-019")
def test_too_many_topics_are_refused(folder):
    with pytest.raises(LabelError, match="holds 52 topics"):
        extend(folder, *(topic(f"Subject {number}") for number in range(50)))


def test_a_list_that_does_not_parse_is_left_alone(tmp_path):
    (tmp_path / ".topics.yaml").write_text("topics: [\n")
    with pytest.raises(LabelError, match="parse"):
        extend(tmp_path, topic("Engine"))
    assert (tmp_path / ".topics.yaml").read_text() == "topics: [\n"


@pytest.mark.requirement("170-knowledge-loop", "FR-021")
def test_a_preview_gives_the_text_and_writes_nothing(folder):
    answer = extend(folder, topic("Cabin"), dry_run=True)
    assert answer["written"] is False
    assert yaml.safe_load(answer["text"][".topics.yaml"]) == [
        {"id": "cabin", "label": "Cabin"}
    ]
    assert (folder / ".topics.yaml").read_text() == TOPICS


def test_an_alias_that_exists_changes_nothing(folder):
    answer = extend(folder, {"add": "aliases", "of": "engine", "aliases": ["motor"]})
    assert answer["written"] is False
    assert (folder / ".topics.yaml").read_text() == TOPICS


@pytest.mark.requirement("170-knowledge-loop", "FR-017", "FR-018")
def test_concepts_are_added_after_the_text(skos):
    before = (skos / ".skos.ttl").read_text()
    answer = extend(
        skos,
        concept("Vector store", broader="kb:database", aliases=['the "index"']),
        concept("Embedding", broader="vector-store", description="A vector."),
        concept("Safety"),
        {"add": "aliases", "of": "kb:parquet", "aliases": ["PQ"]},
    )
    assert answer["entries"] == [
        "kb:vector-store",
        "kb:embedding",
        "kb:safety",
        "kb:parquet",
    ]
    text = (skos / ".skos.ttl").read_text()
    assert text.startswith(before)
    assert "kb:embedding a skos:Concept ;\n  skos:inScheme kb:scheme ;" in text
    scheme = load_scheme(skos / ".skos.ttl")
    store = scheme.concepts[scheme.expand("kb:vector-store")]
    assert store.broader == [scheme.expand("kb:database")]
    assert store.alt[0].text == 'the "index"'
    assert scheme.label(scheme.expand("kb:embedding")) == "Embedding"
    assert "PQ" in scheme.labels(scheme.expand("kb:parquet"))
    assert scheme.check() == []


@pytest.mark.requirement("170-knowledge-loop", "FR-019")
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (concept("DuckDB"), "exists already"),
        (concept("Parquet", id="other"), "used by two concepts"),
        (concept("New", broader="kb:nothing"), "unknown parent"),
        (concept("New", id="a b"), "is not an id"),
        (concept("New", id="skos:Concept"), "is not an id"),
        (concept("New", id="http://example.org/x"), "is not an id"),
        (concept("New", id="x> . <urn:evil"), "is not an id"),
    ],
)
def test_a_wrong_concept_refuses_topics_too(skos, change, reason):
    before = (skos / ".skos.ttl").read_text()
    with pytest.raises(LabelError, match=reason):
        extend(skos, topic("Valid"), concept("Fine"), change)
    assert (skos / ".skos.ttl").read_text() == before
    assert (skos / ".topics.yaml").read_text() == TOPICS


def test_a_concept_below_the_deepest_level_is_refused(skos):
    chain = [concept("Level 1", broader="kb:database")]
    chain += [concept(f"Level {n}", broader=f"level-{n - 1}") for n in range(2, 9)]
    with pytest.raises(LabelError, match="max_depth"):
        extend(skos, *chain)


@pytest.mark.requirement("170-knowledge-loop", "FR-017")
def test_a_first_concept_creates_the_scheme_and_its_policy(tmp_path):
    pytest.importorskip("rdflib")
    answer = extend(tmp_path, concept("Engine"), concept("Blade", broader="engine"))
    assert sorted(answer["files"]) == [".skos.ttl", ".skos.yaml"]
    scheme = load_scheme(tmp_path / ".skos.ttl")
    assert [scheme.compact(iri) for iri in scheme.concepts] == ["kb:engine", "kb:blade"]
    assert scheme.namespace == "urn:local:my-base:"
    assert scheme.check() == []


def test_a_scheme_with_other_prefixes(tmp_path):
    pytest.importorskip("rdflib")
    path = tmp_path / ".skos.ttl"
    text = (
        "PREFIX s: <http://www.w3.org/2004/02/skos/core#>\n"
        "<urn:x:all> a s:ConceptScheme .\n"
        '<urn:x:one> a s:Concept ; s:inScheme <urn:x:all> ; s:prefLabel "One"@en .\n'
        '<urn:x:two> a s:Concept ; s:inScheme <urn:x:all> ; s:prefLabel "Two"@en .'
    )
    path.write_text(text)
    (tmp_path / ".skos.yaml").write_text('namespace: "urn:x:"\n')
    extend(tmp_path, concept("Three", broader="one"))
    assert path.read_text().startswith(text)
    scheme = load_scheme(path)
    assert scheme.concepts["urn:x:three"].broader == ["urn:x:one"]


def test_without_the_support_for_concepts_topics_still_work(skos, monkeypatch):
    from duckdb_vectors import skos as module
    from duckdb_vectors.skos import SkosError

    def missing():
        raise SkosError("install duckdb-vectors[skos]")

    monkeypatch.setattr(module, "_rdflib", missing)
    assert extend(skos, topic("Cabin"))["written"] is True
    with pytest.raises(LabelError, match=r"duckdb-vectors\[skos\]"):
        extend(skos, concept("Cabin"))


@pytest.mark.requirement("170-knowledge-loop", "FR-023")
def test_a_failure_on_the_second_file_puts_back_the_first(skos, monkeypatch):
    replace, calls = os.replace, []

    def fails_once(source, target):
        calls.append(target)
        if len(calls) == 2:
            raise OSError(28, "No space left")
        replace(source, target)

    monkeypatch.setattr(os, "replace", fails_once)
    with pytest.raises(LabelError, match="No space left"):
        extend(skos, topic("Cabin"), concept("Cabin"))
    assert (skos / ".topics.yaml").read_text() == TOPICS


@pytest.mark.requirement("170-knowledge-loop", "FR-023")
def test_an_edit_made_meanwhile_is_not_lost(folder, monkeypatch):
    from duckdb_vectors import vocabulary

    check = vocabulary.validate_topics

    def edited(data):
        (folder / ".topics.yaml").write_text(TOPICS + "# mine\n")
        return check(data)

    monkeypatch.setattr(vocabulary, "validate_topics", edited)
    with pytest.raises(LabelError, match="has just changed"):
        extend(folder, topic("Cabin"))
    assert (folder / ".topics.yaml").read_text() == TOPICS + "# mine\n"


@pytest.mark.requirement("170-knowledge-loop", "FR-015")
def test_a_label_is_found_by_id_or_by_name(skos):
    vocabulary = read_vocabulary(skos)
    assert resolve_label(vocabulary, "engine") == ("topic", "Engine")
    assert resolve_label(vocabulary, " WING ") == ("topic", "Wing")
    assert resolve_label(vocabulary, "kb:duckdb") == ("concept", "kb:duckdb")
    assert resolve_label(vocabulary, "duckdb") == ("concept", "kb:duckdb")
    with pytest.raises(LabelError, match="unknown label 'wings'; valid labels: "):
        resolve_label(vocabulary, "wings")


def test_no_vocabulary_at_all(tmp_path):
    with pytest.raises(LabelError, match="has no vocabulary"):
        resolve_label(read_vocabulary(tmp_path), "engine")
