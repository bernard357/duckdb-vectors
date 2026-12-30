"""The whole life of a knowledge base through the flat command line, offline.

A manifest with ``embeddings: local:hashing`` and ``annotation.model: fake`` is
the only configuration: no command below takes a flag for the folder, the
database, the work folder, the model or the embeddings.
"""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.annotation.documents import (
    read_front_matter,
    read_target,
    write_sidematter,
)
from duckdb_vectors.cli import app

runner = CliRunner()
SKOS = Path(__file__).resolve().parent.parent / "fixtures" / "skos"
MANIFEST = """\
version: 1
embeddings: local:hashing
annotation:
  model: fake
prefix:
  fields: ["breadcrumbs: $.breadcrumbs", "context: $.context"]
suffix:
  fields: ["notes: $.notes"]
bm25: true
"""


@pytest.fixture
def base(kb):
    """The folder of the knowledge base, with its manifest."""
    (kb / ".duckdb-vectors.yaml").write_text(MANIFEST)
    return kb


def run(base, *args, ok=True):
    result = runner.invoke(app, ["--manifest", str(base), *args])
    if ok:
        assert result.exit_code == 0, (args, result.output)
    return result


def test_generate_questions_appends_to_the_file_without_duplicates(base, tmp_path):
    from duckdb_vectors.evaluation.quotes import normalize
    from duckdb_vectors.evaluation.reference import load_reference_set

    target = tmp_path / ".questions-and-answers.yaml"
    run(
        base,
        "generate-questions",
        "--local",
        "5",
        "--min-words",
        "10",
        "--file",
        str(target),
    )
    first = load_reference_set(target).questions
    assert first and all(question.evidence for question in first)
    run(
        base,
        "generate-questions",
        "--local",
        "5",
        "--min-words",
        "10",
        "--file",
        str(target),
    )
    second = load_reference_set(target).questions
    texts = [normalize(question.question) for question in second]
    assert len(texts) == len(set(texts))
    assert {normalize(question.question) for question in first} <= set(texts)


def test_the_whole_workflow_runs_offline_from_the_manifest(base):
    assert run(base, "annotate", "--check", ok=False).exit_code == 1
    run(base, "annotate")
    assert run(base, "annotate", "--check").exit_code == 0
    page = base / "deploy-runbook.md"
    page.write_text(page.read_text("utf-8") + "\nEdited.\n", "utf-8")
    assert run(base, "annotate", "--check", ok=False).exit_code == 1
    run(base, "annotate")
    indexed = json.loads(run(base, "index").stdout)
    assert indexed["files"] == 8 and indexed["chunks"] > 0
    run(base, "generate-questions", "--local", "20", "--min-words", "10")
    run(base, "generate-questions", "--contextual", "10", "--min-words", "10")
    run(base, "split-questions")
    run(base, "pool-passages")
    run(base, "judge-passages")
    run(base, "audit-judge", "--size", "6")
    evaluated = json.loads(
        run(
            base,
            "evaluate-retrieval",
            "--split",
            "all",
            "--suffix-field",
            "title: $.document.title",
        ).stdout
    )
    assert evaluated["queries"] > 0
    assert evaluated["scenario"] == "duckdb-vectors+flags"
    work = base / ".duckdb-vectors"
    validation = json.loads((work / "validation.json").read_text())
    assert {item["stratum"] for item in validation["items"]} == {
        "local",
        "contextual",
    }
    assert (work / "audit.yaml").exists()
    (result,) = (work / "results").glob("*-duckdb-vectors+flags-*-all.json")
    scenario = json.loads(result.read_text())["scenario"]
    assert scenario["suffix_fields"] == ["title: $.document.title"]
    assert scenario["prefix_fields"][0] == "breadcrumbs: $.breadcrumbs"
    status = json.loads(run(base, "status").stdout)
    assert status["pages"]["stale_annotations"] == []
    assert status["pages"]["not_indexed"] == []
    assert status["database"]["chunks"] > 0
    assert status["questions"]["judged"] > 0
    assert status["next"] == "duckdb-vectors evaluate-retrieval"
    assert read_target(base / "refund-policy.md", "sidematter")["sections"]


def _sections(page):
    return read_target(page, "sidematter").get("sections", {})


def test_annotate_without_a_model_writes_the_free_annotations_only(base):
    (base / ".duckdb-vectors.yaml").write_text("version: 1\n")
    (base / ".topics.yaml").write_text(
        "version: 1\ntopics:\n  - id: refunds\n    label: Refund\n"
        "    description: Money back.\n"
    )
    assert run(base, "annotate", "--check", ok=False).exit_code == 1
    result = run(base, "annotate")
    assert "contexts skipped" in result.output
    assert "annotation.model" in result.output
    sections = _sections(base / "refund-policy.md")
    assert any("breadcrumbs" in entry for entry in sections.values())
    assert any("topics" in entry for entry in sections.values())
    assert not any("retrieval" in entry for entry in sections.values())
    assert run(base, "annotate", "--check").exit_code == 0


def test_no_context_skips_the_model_that_is_configured(base):
    result = run(base, "annotate", "--no-context")
    assert "contexts skipped" in result.output
    sections = _sections(base / "refund-policy.md")
    assert sections and not any("retrieval" in e for e in sections.values())
    assert run(base, "annotate", "--check", "--no-context").exit_code == 0
    assert run(base, "annotate", "--check", ok=False).exit_code == 1


def test_a_dry_run_without_a_model_writes_nothing(base):
    (base / ".duckdb-vectors.yaml").write_text("version: 1\n")
    run(base, "annotate", "--dry-run")
    assert _sections(base / "refund-policy.md") == {}


@pytest.mark.parametrize(
    "args",
    [
        ("--no-context", "--model", "fake"),
        ("--no-context", "--from-pack", "contexts.json"),
    ],
)
def test_no_context_refuses_a_model_or_a_pack(base, args):
    result = run(base, "annotate", *args, ok=False)
    assert result.exit_code == 2
    assert "--no-context" in result.output


def test_a_command_without_its_input_names_the_command_that_produces_it(base):
    (base / ".questions-and-answers.yaml").unlink()
    result = run(base, "split-questions", ok=False)
    assert result.exit_code == 2 and "generate-questions" in result.output
    result = run(base, "evaluate-retrieval", ok=False)
    assert result.exit_code == 2 and "generate-questions" in result.output


def test_move_tags_round_trip_and_collision(base):
    run(base, "annotate", "--write-to", "frontmatter")
    page = base / "deploy-runbook.md"
    assert "sections" in read_front_matter(page.read_text("utf-8"))
    run(base, "move-tags-to-sidematter")
    assert "sections" not in read_front_matter(page.read_text("utf-8"))
    assert read_target(page, "sidematter")["sections"]
    run(base, "move-tags-to-frontmatter")
    assert "sections" in read_front_matter(page.read_text("utf-8"))
    assert not (base / "deploy-runbook.md.sidematter.yaml").exists()
    write_sidematter(page, {"crc": "00000000"})
    before = page.read_bytes()
    result = run(base, "move-tags-to-sidematter", ok=False)
    assert result.exit_code == 1
    assert page.read_bytes() == before


def test_the_manifest_the_work_folder_and_the_database_are_not_indexed(base):
    (base / ".duckdb-vectors").mkdir()
    (base / ".duckdb-vectors" / "notes.md").write_text("# Work\n\nNever indexed.\n")
    run(base, "index")
    sources = json.loads(run(base, "status", "--sources").stdout)["database"][
        "documents"
    ]
    assert not any(name.startswith(".duckdb-vectors") for name in sources)
    assert "notes.md" not in sources


def test_a_concept_scheme_runs_from_init_to_graph(skos_kb):
    (skos_kb / ".skos.ttl").unlink()
    (skos_kb / ".skos.yaml").unlink()
    manifest = skos_kb / ".duckdb-vectors.yaml"
    manifest.write_text("version: 1\nembeddings: hashing\n")
    run(skos_kb, "assess-skos", "--template", "--name", "fixture")
    assert "scheme: .skos.ttl" in manifest.read_text()
    shutil.copy(SKOS / ".skos.ttl", skos_kb / ".skos.ttl")
    assert run(skos_kb, "assess-skos", "--check").exit_code == 0
    run(skos_kb, "annotate", "--model", "fake")
    assert run(skos_kb, "annotate", "--check").exit_code == 0
    hierarchy = str(skos_kb / "skos-hierarchy.yaml")
    runner.invoke(app, ["--manifest", hierarchy, "index"])
    result = runner.invoke(app, ["--manifest", hierarchy, "search", "database"])
    sources = [hit["chunk"]["locator"] for hit in json.loads(result.stdout)]
    assert "file://extensions.md" in sources
    under = '{"skos.subject": {"under": "kb:database"}}'
    args = ["--manifest", hierarchy, "search", "database", "--filter", under]
    narrowed = runner.invoke(app, args)
    assert narrowed.exit_code == 0, narrowed.output
    kept = {hit["chunk"]["locator"] for hit in json.loads(narrowed.stdout)}
    assert kept and kept < set(sources)
    graph = runner.invoke(app, ["--manifest", hierarchy, "graph"])
    assert graph.exit_code == 0 and graph.stdout.startswith("flowchart TD")


def test_graph_exports_the_concepts_and_the_subjects_as_turtle(skos_kb):
    import rdflib

    run(skos_kb, "annotate", "--no-context")
    run(skos_kb, "index")
    result = run(skos_kb, "graph", "--format", "turtle")
    graph = rdflib.Graph().parse(data=result.stdout, format="turtle")
    concept = rdflib.URIRef("http://www.w3.org/2004/02/skos/core#Concept")
    assert len(set(graph.subjects(rdflib.RDF.type, concept))) == 10
    base = "urn:local:fixture:"
    assert (
        rdflib.URIRef(f"{base}page/extensions.md"),
        rdflib.URIRef("http://purl.org/dc/terms/subject"),
        rdflib.URIRef(f"{base}extension"),
    ) in graph


def test_graph_needs_an_index_built_with_a_scheme(base):
    (base / ".skos.ttl").unlink()
    run(base, "index")
    result = run(base, "graph", ok=False)
    assert result.exit_code == 2 and "skos.scheme" in result.output


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
def test_the_questions_never_use_an_ignored_page(base):
    """A copy in archive/ competes with its page, unless its folder is ignored."""
    (base / "archive").mkdir()
    shutil.copy(base / "refund-policy.md", base / "archive" / "old.md")
    (base / ".github").mkdir()
    (base / ".github" / "release.md").write_text(
        "# Release\n\nThe workflow publishes a release each time that a person "
        "pushes a tag, after the tests pass on the three systems.\n"
    )
    (base / ".duckdb-vectors.yaml").write_text(
        MANIFEST + "indexing: {ignore: [archive/], include: [.github/]}\n"
    )
    work = base / ".duckdb-vectors"
    run(base, "generate-questions", "--local", "60", "--min-words", "5")
    for command in ("split-questions", "pool-passages", "judge-passages"):
        run(base, command)
    run(base, "audit-judge", "--size", "50")
    assert ".github/release.md" in (work / "validation.json").read_text()
    for name in ("validation.json", "audit.yaml", "audit-judge.yaml"):
        assert "archive/" not in (work / name).read_text(), name
    questions = base / "questions.yaml"
    questions.write_text(
        "question: How long is the refund window?\nanswer: Thirty days.\n"
        "---\nquestion: When does the workflow publish a release?\n"
        "answer: When a person pushes a tag.\n"
    )
    run(base, "review-questions", "--file", str(questions))
    reviewed = questions.read_text()
    assert "refund-policy.md" in reviewed and ".github/release.md" in reviewed
    assert "archive/" not in reviewed
