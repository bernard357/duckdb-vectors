"""assess-skos and assess-topics: write the dot files once, never overwrite."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.annotation import assessment
from duckdb_vectors.cli import app

runner = CliRunner()
FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "assessment"


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "assessment"
    shutil.copytree(FIXTURE, folder, ignore=shutil.ignore_patterns("expected.*"))
    return folder


def run(*args):
    return runner.invoke(app, [*args])


@pytest.mark.parametrize(
    "command, names, expected",
    [
        ("assess-topics", [".topics.yaml"], "expected.topics.yaml"),
        ("assess-skos", [".skos.ttl", ".skos.yaml"], "expected.skos.ttl"),
    ],
)
def test_assess_writes_the_dot_files_once(pages, command, names, expected):
    first = run(command, str(pages))
    assert first.exit_code == 0, first.output
    for name in names:
        assert (pages / name).is_file()
    assert (pages / names[0]).read_text() == (FIXTURE / expected).read_text()

    (pages / names[0]).write_text((pages / names[0]).read_text() + "# curated\n")
    second = run(command, str(pages))
    assert second.exit_code == 1
    assert "nothing written" in second.output
    assert (pages / names[0]).read_text().endswith("# curated\n")

    forced = run(command, str(pages), "--force")
    assert forced.exit_code == 0, forced.output
    assert not (pages / names[0]).read_text().endswith("# curated\n")


def test_a_proposed_scheme_is_annotated_and_indexed(pages):
    manifest = pages / ".duckdb-vectors.yaml"
    manifest.write_text("version: 1\npages: .\nembeddings: local:hashing\n")
    base = ("--manifest", str(manifest))
    for command in (("assess-skos", str(pages)), ("index",), ("annotate",)):
        result = run(*base, *command)
        assert result.exit_code == 0, result.output
    result = run(*base, "status")
    assert result.exit_code == 0, result.output
    # `status` exits with 0 even when the scheme cannot be read.
    skos = json.loads(result.stdout)["skos"]
    assert "error" not in skos
    assert skos["concepts"] > 0


@pytest.mark.parametrize("command", ["assess-topics", "assess-skos"])
def test_dry_run_writes_nothing(pages, command):
    before = sorted(path.name for path in pages.iterdir())
    result = run(command, str(pages), "--dry-run")
    assert result.exit_code == 0, result.output
    assert sorted(path.name for path in pages.iterdir()) == before


def test_check_topics_passes_on_a_clean_file_and_fails_on_a_finding(pages):
    assert run("assess-topics", str(pages), "--check").exit_code == 1
    assert run("assess-topics", str(pages)).exit_code == 0
    assert run("assess-topics", str(pages), "--check").exit_code == 0
    page = pages / "glossary.md"
    page.write_text("---\ntopics: [Unknown]\n---\n" + page.read_text())
    result = run("assess-topics", str(pages), "--check")
    assert result.exit_code == 1 and "Unknown" in result.output


def test_check_skos_passes_on_a_proposal(pages):
    assert run("assess-skos", str(pages)).exit_code == 0
    result = run("assess-skos", str(pages), "--check")
    assert result.exit_code == 0, result.output


def test_the_cap_is_an_option(pages):
    result = run("assess-topics", str(pages), "--max-topics", "2", "--dry-run")
    assert result.exit_code == 0
    assert result.output.count("- id:") == 2


def test_a_manifest_gets_the_scheme_key(pages):
    manifest = pages / ".duckdb-vectors.yaml"
    manifest.write_text("version: 1\nembeddings: local:hashing\n")
    result = run("--manifest", str(manifest), "assess-topics", str(pages))
    assert result.exit_code == 0, result.output
    assert "topics:" in manifest.read_text()
    assert ".topics.yaml" in manifest.read_text()


def test_init_skos_still_works_and_warns(pages):
    result = run("init-skos", str(pages))
    assert result.exit_code == 0, result.output
    assert "deprecated" in result.output
    assert (pages / ".skos.ttl").is_file()


def _french(folder: Path) -> Path:
    folder.mkdir()
    for name in ("semis", "arrosage", "récolte"):
        (folder / f"{name}.md").write_text(
            f"---\ntitle: {name.capitalize()}\n---\n\n## {name.capitalize()}\n\n"
            "Le semis des graines se fait dans une terre fine et humide, et la "
            "levée dépend de la température du sol.\n",
            encoding="utf-8",
        )
    return folder


def test_assess_skos_writes_the_language_of_the_pages(tmp_path):
    folder = _french(tmp_path / "book")
    result = run("assess-skos", str(folder))
    assert result.exit_code == 0, result.output
    assert "language: fr" in (folder / ".skos.yaml").read_text()
    assert '"Semis"@fr' in (folder / ".skos.ttl").read_text()
    assert run("assess-skos", str(folder), "--check").exit_code == 0


def test_the_language_is_an_option(tmp_path):
    folder = _french(tmp_path / "book")
    result = run("assess-skos", str(folder), "--language", "en", "--dry-run")
    assert result.exit_code == 0, result.output
    assert '"Semis"@en' in result.output


def test_a_malformed_language_is_refused(tmp_path):
    folder = _french(tmp_path / "book")
    result = run("assess-skos", str(folder), "--language", "fr fr", "--dry-run")
    assert result.exit_code != 0
    assert not (folder / ".skos.ttl").exists()


def test_assess_skos_seeds_from_the_topics_file(pages):
    (pages / ".topics.yaml").write_text(
        "version: 1\ntopics:\n"
        "  - id: hybrid\n    label: Hybrid retrieval\n"
        "    aliases: [hybrid search]\n"
        "    description: Vector and keyword search together.\n",
        encoding="utf-8",
    )
    result = run("assess-skos", str(pages))
    assert result.exit_code == 0, result.output
    assert ".topics.yaml" in result.output
    turtle = (pages / ".skos.ttl").read_text()
    assert "kb:hybrid a skos:Concept" in turtle
    assert turtle.count("a skos:Concept ;") == 1
    assert run("assess-skos", str(pages), "--check").exit_code == 0


def _frequent(folder: Path, exclude: str = "[]") -> Path:
    folder.mkdir()
    (folder / ".skos.ttl").write_text(
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n"
        "@prefix kb: <urn:local:garden:> .\n"
        "kb:eau a skos:Concept ; skos:inScheme kb:s ; skos:prefLabel 'Eau'@fr .\n"
        "kb:sol a skos:Concept ; skos:inScheme kb:s ; skos:prefLabel 'Sol'@fr .\n",
        encoding="utf-8",
    )
    (folder / ".skos.yaml").write_text(
        f"language: fr\nprojection:\n  exclude: {exclude}\n  max_share: 0.5\n",
        encoding="utf-8",
    )
    (folder / "page.md").write_text(
        "## Arroser\n\nDe l'eau.\n\n## Pluie\n\nDe l'eau.\n\n"
        "## Bêcher\n\nLe sol.\n\n## Semer\n\nDe l'eau.\n",
        encoding="utf-8",
    )
    return folder


def test_check_warns_on_a_frequent_concept_without_failing(tmp_path):
    folder = _frequent(tmp_path / "garden")
    result = run("assess-skos", str(folder), "--check")
    assert result.exit_code == 0, result.output
    assert "kb:eau: tags 75% of 4 sections" in result.output
    assert "kb:sol" not in result.output.split("findings")[0]


def test_check_is_quiet_on_an_excluded_frequent_concept(tmp_path):
    folder = _frequent(tmp_path / "garden", "[eau]")
    result = run("assess-skos", str(folder), "--check")
    assert result.exit_code == 0, result.output
    assert "tags 75%" not in result.output


def test_check_reports_an_assigned_label_that_left_the_vocabulary(pages):
    """A person renamed or removed an entry after an agent assigned it."""
    side = pages / "assigned.md.sidematter.yaml"
    side.write_text(
        "assigned:\n  topics: [Gone]\n  sections:\n"
        "    a: {skos: {subject: ['kb:gone']}}\n"
    )
    assert run("assess-topics", str(pages)).exit_code == 0
    assert run("assess-skos", str(pages)).exit_code == 0
    for command, label in (("assess-topics", "Gone"), ("assess-skos", "kb:gone")):
        result = run(command, str(pages), "--check")
        assert result.exit_code == 1
        assert f"is assigned '{label}'" in result.output


def test_a_manifest_that_has_the_section_is_left_unchanged(pages):
    manifest = pages / ".duckdb-vectors.yaml"
    text = "version: 1\nembeddings: local:hashing\ntopics:\n  scheme: .topics.yaml\n"
    manifest.write_text(text)
    result = run("--manifest", str(manifest), "assess-topics", str(pages))
    assert result.exit_code == 0, result.output
    assert "already has a topics section" in result.output
    assert manifest.read_text() == text


def test_check_topics_reports_a_vocabulary_that_does_not_parse(pages):
    (pages / ".topics.yaml").write_text("topics: [\n")
    result = run("assess-topics", str(pages), "--check")
    assert result.exit_code == 1
    assert ".topics.yaml" in result.output
    assert "Traceback" not in result.output


def test_check_skos_of_a_folder_without_pages(pages, tmp_path):
    assert run("assess-skos", str(pages)).exit_code == 0
    empty = tmp_path / "empty"
    empty.mkdir()
    scheme = str(pages / ".skos.ttl")
    result = run("assess-skos", str(empty), "--check", "--skos-scheme", scheme)
    assert result.exit_code == 0, result.output


@pytest.fixture
def cycle(tmp_path):
    """The corpus with known defects, indexed, with no vocabulary."""
    base = tmp_path / "cycle"
    shutil.copytree(FIXTURE.parent / "cycle", base)
    (base / "pages" / ".topics.yaml").unlink()
    manifest = base / ".duckdb-vectors.yaml"
    manifest.write_text(manifest.read_text().split("topics:")[0])
    assert run("--manifest", str(base), "index").exit_code == 0
    return base


@pytest.mark.requirement("190-managed-documentation", "FR-018")
@pytest.mark.requirement("190-managed-documentation", "FR-019")
@pytest.mark.parametrize(
    ("command", "kind"), [("assess-topics", "topics"), ("assess-skos", "concepts")]
)
def test_the_clusters_are_shown_as_evidence_and_change_no_proposal(
    cycle, command, kind
):
    def assess():
        result = run("--manifest", str(cycle), command, "--dry-run")
        assert result.exit_code == 0, result.output
        draft, _, report = result.stdout.partition("\n{")
        return draft, json.loads("{" + report), result.stderr

    draft, without, hint = assess()
    assert "run duckdb-vectors explore" in hint
    assert "uncovered_clusters" not in without
    assert run("--manifest", str(cycle), "explore").exit_code == 0
    again, report, _ = assess()
    assert again == draft
    clusters = [name for item in report[kind] for name in item.pop("clusters")]
    uncovered = [item["id"] for item in report.pop("uncovered_clusters")]
    assert report == without
    assert clusters and not set(clusters) & set(uncovered)
    listed = run("--manifest", str(cycle), "explore", "--output", "json")
    every = {item["id"] for item in json.loads(listed.stdout)["groups"]}
    assert set(clusters) | set(uncovered) == every


def test_a_cluster_with_no_name_is_listed_with_its_terms():
    proposal = assessment.Proposal(
        candidates=[assessment.Candidate(label="Leave", aliases=["day off"])]
    )
    groups = [
        assessment.Cluster(id="c/1", terms=["x"], passages=["A Day Off", "", "", ""]),
        assessment.Cluster(id="c/2", terms=["oil"], passages=["turbine"] * 4),
        assessment.Cluster(id="c/3", passages=["leave", "", "", "", ""]),
    ]
    assessment.weigh_clusters(proposal, groups)
    assert proposal.candidates[0].clusters == ["c/1"]
    assert [(item.id, item.terms) for item in proposal.uncovered] == [
        ("c/2", ["oil"]),
        ("c/3", []),
    ]


@pytest.mark.requirement("190-managed-documentation", "FR-020")
def test_a_curated_vocabulary_is_never_replaced(cycle):
    topics = cycle / "pages" / ".topics.yaml"
    topics.write_text("version: 1\ntopics: []\n")
    run("--manifest", str(cycle), "explore")
    assert run("--manifest", str(cycle), "assess-topics").exit_code == 1
    assert topics.read_text() == "version: 1\ntopics: []\n"


def test_the_anchor_of_a_heading_is_not_in_a_label():
    assert assessment.heading_text("2.1 Room plan {#room-plan}") == "Room plan"
