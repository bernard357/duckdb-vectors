"""SKOS schemes: parsing, names, labels, expansion, matching and the check."""

import builtins
from pathlib import Path

import pytest

from duckdb_vectors.models import Chunk
from duckdb_vectors.skos import (
    Policy,
    SkosError,
    graph_rows,
    load_policy,
    load_scheme,
    policy_template,
    scheme_template,
    slug,
    subjects_of,
    to_mermaid,
    to_turtle,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "skos"
INVALID = FIXTURE / "invalid"
KB = "urn:local:fixture:"

rdflib = pytest.importorskip("rdflib")


@pytest.fixture(scope="module")
def scheme():
    return load_scheme(FIXTURE / ".skos.ttl")


def test_scheme_loads_concepts_prefixes_and_policy(scheme):
    assert len(scheme.concepts) == 10
    assert scheme.prefixes == {"dct": "http://purl.org/dc/terms/", "kb": KB}
    assert scheme.policy.namespace == KB
    assert scheme.namespace == KB
    assert scheme.schemes == {f"{KB}scheme": "Fixture concepts"}


def test_prefixed_names_expand_and_compact(scheme):
    assert scheme.expand("kb:duckdb") == f"{KB}duckdb"
    assert scheme.expand(f"<{KB}duckdb>") == f"{KB}duckdb"
    assert scheme.expand("other:thing") == "other:thing"
    assert scheme.compact(f"{KB}duckdb") == "kb:duckdb"
    assert scheme.compact("https://example.org/x") == "https://example.org/x"


def test_broader_and_narrower_are_inverse_and_related_symmetric(scheme):
    database = scheme.concepts[f"{KB}database"]
    duckdb = scheme.concepts[f"{KB}duckdb"]
    parquet = scheme.concepts[f"{KB}parquet"]
    assert duckdb.broader == [f"{KB}database"]
    assert database.narrower == [f"{KB}duckdb", f"{KB}postgresql"]
    assert parquet.related == [f"{KB}duckdb"]


def test_labels_are_preferred_then_alternative_never_hidden(scheme):
    assert scheme.label(f"{KB}duckdb") == "DuckDB"
    assert scheme.labels(f"{KB}duckdb") == ["DuckDB", "Duck DB"]
    assert scheme.label(f"{KB}missing") == "kb:missing"
    assert scheme.definition(f"{KB}parquet").startswith("Columnar")


def test_resolve_expands_one_hop_and_reports_unknown(scheme):
    mapping, unknown = scheme.resolve(["kb:extension", "kb:duckdb", "kb:nope"])
    assert mapping == {
        "subject": ["kb:extension", "kb:duckdb", "kb:nope"],
        "labels": ["DuckDB extension", "DuckDB", "Duck DB"],
        "broader": ["DuckDB", "database"],
        "narrower": ["DuckDB extension"],
        "related": ["Parquet"],
    }
    assert unknown == ["kb:nope"]


def test_matcher_takes_the_longest_label_and_skips_shared_ones(scheme):
    matcher = scheme.matcher()
    text = "A DuckDB extension, then DuckDB; a duckbd typo; a pipeline; CI/CD."
    found = [scheme.compact(iri) for iri in matcher.find(text)]
    assert found == ["kb:extension", "kb:duckdb", "kb:cicd"]
    assert matcher.shared == ["pipeline"]


def test_matcher_is_case_insensitive_spans_whitespace_and_respects_words(scheme):
    matcher = scheme.matcher()
    assert matcher.find("DUCK\n  db") == [f"{KB}duckdb"]
    assert matcher.find("DuckDBs and Parquetry") == []


def test_fixture_scheme_passes_the_check(scheme):
    assert scheme.check() == []


@pytest.mark.parametrize(
    ("name", "message"),
    [
        (
            "cycle.ttl",
            "kb:alpha: is in a cycle of broader: kb:alpha > kb:beta > kb:alpha",
        ),
        ("no-label.ttl", "kb:nameless: no preferred label"),
        ("two-labels.ttl", "kb:duckdb: two preferred labels @en"),
    ],
)
def test_invalid_schemes_have_findings(name, message):
    assert [str(f) for f in load_scheme(INVALID / name).check()] == [message]


def test_a_scheme_that_does_not_parse_names_file_and_line():
    with pytest.raises(SkosError, match=r"syntax\.ttl.*line 8"):
        load_scheme(INVALID / "syntax.ttl")


def test_a_missing_scheme_fails(tmp_path):
    with pytest.raises(SkosError, match="not found"):
        load_scheme(tmp_path / ".skos.ttl")


def test_policy_limits_relations_depth_and_namespace(tmp_path):
    (tmp_path / ".skos.ttl").write_text(
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n"
        "@prefix x: <urn:other:> .\n"
        "x:a a skos:Concept ; skos:prefLabel 'a'@en .\n"
        "x:b a skos:Concept ; skos:prefLabel 'b'@en ; skos:broader x:a ;\n"
        "  skos:related x:a ; skos:exactMatch <https://example.org/b> .\n"
        "x:c a skos:Concept ; skos:prefLabel 'c'@en ; skos:broader x:b, x:ghost .\n",
        encoding="utf-8",
    )
    (tmp_path / ".skos.yaml").write_text(
        "namespace: 'urn:local:'\nrequired: [skos:prefLabel, skos:definition]\n"
        "relations:\n  allowed: [broader]\n  max_depth: 2\n",
        encoding="utf-8",
    )
    findings = [str(f) for f in load_scheme(tmp_path / ".skos.ttl").check()]
    assert "x:a: no definition" in findings
    assert "x:a: outside the namespace urn:local:" in findings
    assert "x:b: uses skos:exactMatch, which the policy forbids" in findings
    assert "x:b: uses skos:related, which the policy forbids" in findings
    assert "x:c: refers to x:ghost, which is not a concept of the scheme" in findings
    assert "x:c: is 3 levels deep, over max_depth 2" in findings


def test_policy_defaults_and_errors(tmp_path):
    assert load_policy(tmp_path / ".skos.yaml") == Policy()
    (tmp_path / ".skos.yaml").write_text("relations:\n  allowed: [cousin]\n")
    with pytest.raises(SkosError, match="cousin"):
        load_policy(tmp_path / ".skos.yaml")


def test_subjects_of_reads_a_list_or_a_name():
    assert subjects_of({"skos": {"subject": ["kb:a", "", None]}}) == ["kb:a"]
    assert subjects_of({"skos": {"subject": "kb:a"}}) == ["kb:a"]
    assert subjects_of({"skos": "kb:a"}) == []
    assert subjects_of(None) == []


def test_graph_rows_and_exports(scheme):
    chunks = [
        Chunk(
            chunk_id="a.md:0",
            text="x",
            locator="file://a.md",
            metadata={"skos": {"subject": ["kb:extension"]}},
        )
    ]
    rows = graph_rows(scheme, chunks)
    assert len(rows["concepts"]) == 10
    assert len(rows["concept_edges"]) == 7
    assert (f"{KB}extension", f"{KB}duckdb", "broader") in rows["concept_edges"]
    assert rows["chunk_subjects"] == [("a.md:0", f"{KB}extension")]
    labels = [(row[0], row[1]) for row in rows["concepts"]]
    links = [("a.md", f"{KB}extension")]
    mermaid = to_mermaid(labels, rows["concept_edges"], links)
    assert mermaid.startswith("flowchart TD\n")
    assert '[/"a.md"/]' in mermaid
    turtle = to_turtle(rows["concepts"], rows["concept_edges"], links, KB)
    graph = rdflib.Graph().parse(data=turtle, format="turtle")
    subject = rdflib.URIRef("http://purl.org/dc/terms/subject")
    page = rdflib.URIRef(f"{KB}page/a.md")
    assert (page, subject, rdflib.URIRef(f"{KB}extension")) in graph


def test_templates_parse_and_pass_the_check(tmp_path):
    (tmp_path / ".skos.ttl").write_text(scheme_template(slug("My KB!")))
    (tmp_path / ".skos.yaml").write_text(policy_template(slug("My KB!")))
    loaded = load_scheme(tmp_path / ".skos.ttl")
    assert list(loaded.concepts) == ["urn:local:my-kb:example"]
    assert loaded.check() == []


def test_a_missing_extra_is_named(monkeypatch):
    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "rdflib":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    with pytest.raises(SkosError, match=r"duckdb-vectors\[skos\]"):
        load_scheme(FIXTURE / ".skos.ttl")


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Température", "temperature"),
        ("Espèces", "especes"),
        ("Maïs", "mais"),
        ("Bœuf", "boeuf"),
        ("Straße", "strasse"),
        ("En eau ?", "en-eau"),
        ("My KB!", "my-kb"),
        ("日本", "knowledge-base"),
    ],
)
def test_a_slug_folds_accents_into_plain_letters(name, expected):
    assert slug(name) == expected


def test_the_policy_template_carries_the_language(tmp_path):
    (tmp_path / ".skos.yaml").write_text(policy_template("kb", "fr"))
    assert load_policy(tmp_path / ".skos.yaml").language == "fr"
    assert "language: en" in policy_template("kb")


_WATER = (
    "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n"
    "@prefix kb: <urn:local:garden:> .\n"
    "kb:eau a skos:Concept ; skos:prefLabel 'Eau'@fr ; skos:altLabel 'H2O'@fr .\n"
    "kb:irrigation a skos:Concept ; skos:prefLabel 'Irrigation'@fr ;\n"
    "  skos:broader kb:eau ; skos:related kb:pluie .\n"
    "kb:pluie a skos:Concept ; skos:prefLabel 'Pluie'@fr .\n"
)


def _water(tmp_path, exclude="[]"):
    (tmp_path / ".skos.ttl").write_text(_WATER, encoding="utf-8")
    (tmp_path / ".skos.yaml").write_text(
        f"namespace: 'urn:local:garden:'\nlanguage: fr\n"
        f"projection:\n  exclude: {exclude}\n",
        encoding="utf-8",
    )
    return load_scheme(tmp_path / ".skos.ttl")


def test_an_excluded_concept_is_kept_as_subject_but_never_projected(tmp_path):
    scheme = _water(tmp_path, "[eau, kb:pluie]")
    mapping, unknown = scheme.resolve(["kb:irrigation", "kb:eau", "kb:pluie"])
    assert unknown == []
    assert mapping["subject"] == ["kb:irrigation", "kb:eau", "kb:pluie"]
    assert mapping["labels"] == ["Irrigation"]
    assert mapping["broader"] == []
    assert mapping["related"] == []
    assert mapping["narrower"] == []


def test_without_exclusion_every_concept_is_projected(tmp_path):
    mapping, _ = _water(tmp_path).resolve(["kb:irrigation"])
    assert mapping["labels"] == ["Irrigation"]
    assert mapping["broader"] == ["Eau"]
    assert mapping["related"] == ["Pluie"]


def test_the_exclusion_changes_the_fingerprint(tmp_path):
    before = _water(tmp_path).fingerprint()
    assert _water(tmp_path, "[eau]").fingerprint() != before


def test_an_excluded_name_outside_the_scheme_is_a_finding(tmp_path):
    findings = [str(f) for f in _water(tmp_path, "[ghost]").check()]
    assert (
        "kb:ghost: excluded from projection, but not a concept of the scheme"
        in findings
    )


@pytest.mark.parametrize("share", ["0", "1.5"])
def test_the_share_threshold_is_a_fraction(tmp_path, share):
    (tmp_path / ".skos.yaml").write_text(f"projection:\n  max_share: {share}\n")
    with pytest.raises(SkosError, match="max_share"):
        load_policy(tmp_path / ".skos.yaml")
