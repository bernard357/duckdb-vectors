"""The six stages of managed documentation, from facts alone (issue #190)."""

from pathlib import Path

import pytest
import typer

from duckdb_vectors.cli import app
from duckdb_vectors.cycle import Facts, Questions, next_of, quoted, ready_of, stages_of
from duckdb_vectors.freshness import Changes

ORDER = ["file", "index", "evaluate", "explore", "structure", "annotate"]


def facts(**more):
    """A knowledge base where every stage is done, changed by ``more``."""
    done = {
        "manifest": True,
        "folder": "pages",
        "documents": 4,
        "indexed": True,
        "changes": Changes(),
        "questions": Questions(count=3, dev=2),
        "evaluated": True,
        "clusters": [("corpus", "current")],
        "labels": 2,
        "annotated": Changes(),
    }
    return Facts(**{**done, **more})


def stage(name, **more):
    return next(item for item in stages_of(facts(**more)) if item.stage == name)


@pytest.mark.requirement("190-managed-documentation", "FR-001")
def test_the_stages_are_in_the_order_of_the_cycle():
    stages = stages_of(facts())
    assert [item.stage for item in stages] == ORDER
    assert {item.state for item in stages} == {"done"}
    assert all(item.reason and item.command for item in stages)
    assert next_of(stages) == "duckdb-vectors search QUERY"


@pytest.mark.requirement("190-managed-documentation", "FR-004")
@pytest.mark.parametrize(
    ("more", "name", "state", "command"),
    [
        ({"documents": 0}, "file", "to do", "add documents to pages"),
        ({"indexed": False}, "index", "to do", "duckdb-vectors index"),
        (
            {"changes": Changes(modified=["a.md"])},
            "index",
            "to do again",
            "duckdb-vectors index",
        ),
        (
            {"questions": None},
            "evaluate",
            "to do",
            "duckdb-vectors import-questions FILE",
        ),
        (
            {"questions": Questions(count=1, split=False)},
            "evaluate",
            "to do",
            "duckdb-vectors split-questions",
        ),
        (
            {"evaluated": False},
            "evaluate",
            "to do",
            "duckdb-vectors evaluate-retrieval --split dev",
        ),
        (
            {"evaluation_outdated": "the index changed"},
            "evaluate",
            "to do again",
            "duckdb-vectors evaluate-retrieval --split dev",
        ),
        ({"clusters": []}, "explore", "to do", "duckdb-vectors explore"),
        (
            {"clusters": [("corpus", "outdated")]},
            "explore",
            "to do again",
            "duckdb-vectors explore",
        ),
        ({"labels": 0}, "structure", "to do", "duckdb-vectors assess-topics"),
        ({"annotated": None}, "annotate", "to do", "duckdb-vectors annotate"),
        (
            {"annotated": Changes(modified=["a.md"])},
            "annotate",
            "to do again",
            "duckdb-vectors annotate",
        ),
    ],
)
def test_the_first_stage_to_do_gives_the_next_command(more, name, state, command):
    stages = stages_of(facts(**more))
    assert next(item for item in stages if item.stage == name).state == state
    assert next_of(stages) == command


@pytest.mark.requirement("190-managed-documentation", "FR-004")
def test_an_earlier_stage_comes_first():
    stages = stages_of(facts(labels=0, clusters=[], changes=Changes(added=["b.md"])))
    assert next_of(stages) == "duckdb-vectors index"


@pytest.mark.requirement("190-managed-documentation", "FR-005")
def test_search_is_ready_after_an_indexing_and_the_rest_is_optional():
    stages = stages_of(facts(questions=None, clusters=[], labels=0, annotated=None))
    assert "Search is ready" in ready_of(stages)
    assert [item.optional for item in stages] == [False, False, *[True] * 4]
    assert ready_of(stages_of(facts(indexed=False))) is None
    assert "late" in ready_of(stages_of(facts(changes=Changes(added=["b.md"]))))


@pytest.mark.requirement("190-managed-documentation", "FR-007")
def test_a_command_that_can_cost_is_marked_with_a_free_one():
    paid = {"language_model": True, "language_model_paid": True}
    questions = stage("evaluate", questions=None, **paid)
    assert not questions.paid
    assert "generate-questions (calls a paid model)" in questions.alternative
    judged = stage("evaluate", questions=Questions(count=1, judged=False), **paid)
    assert judged.paid and judged.alternative
    annotated = stage("annotate", **paid)
    assert annotated.paid
    assert annotated.alternative == "duckdb-vectors annotate --no-context"
    assert not stage("annotate").paid
    assert stage("index", index_model_paid=True).paid


def test_what_cannot_be_compared_is_not_said_to_be_fine():
    gone = Changes(checked=False, reason="the folder x is not here")
    stages = stages_of(facts(documents=None, changes=gone))
    assert [item.state for item in stages[:2]] == ["not checked"] * 2
    old = Changes(checked=False, reason="no record")
    assert stage("index", changes=old).state == "to do again"


def test_without_a_manifest_the_folder_is_in_the_command():
    more = {"manifest": False, "folder": "my pages", "changes": Changes(added=["a"])}
    stages = stages_of(facts(**more))
    assert next_of(stages) == f"duckdb-vectors index {quoted('my pages')}"
    assert stages[2].command == f"duckdb-vectors init --pages {quoted('my pages')}"
    assert stages[3].command == "duckdb-vectors explore"


def test_a_long_list_is_cut():
    names = [f"{number}.md" for number in range(9)]
    assert (
        "0.md, 1.md, 2.md and 6 more"
        in stage("index", changes=Changes(added=names)).reason
    )


@pytest.mark.requirement("190-managed-documentation", "FR-024")
def test_the_procedure_has_the_quick_path_then_the_stages_in_order():
    root = Path(__file__).parent.parent / "documentation"
    page = (root / "build-knowledge-base-procedure.md").read_text("utf-8")
    parts = ["managed-documentation-cycle", "## Get quick answers", "## Go through"]
    parts += [f"## Stage {n}: {name}\n" for n, name in enumerate(ORDER, 1)]
    places = [page.index(part) for part in parts]
    assert places == sorted(places)


@pytest.mark.requirement("190-managed-documentation", "FR-026")
def test_every_command_of_the_release_before_is_still_there():
    before = """
        annotate assess-skos assess-topics audit-judge compare-results config doctor
        evaluate-campaign evaluate-retrieval explore fetch-models generate-questions
        get graph hash-questions import-questions index init init-skos judge-passages
        lint-questions mcp move-tags-to-frontmatter move-tags-to-sidematter
        pool-passages report review-questions score-audit search split-questions sql
        status tags
    """.split()
    assert len(before) == 33
    assert set(before) <= set(typer.main.get_command(app).commands)


@pytest.mark.requirement("190-managed-documentation", "FR-004")
def test_a_path_can_be_pasted_in_the_shell_of_the_system():
    assert quoted("my pages", windows=False) == "'my pages'"
    assert quoted("C:\\my pages", windows=True) == '"C:\\my pages"'
    assert quoted("C:\\pages", windows=True) == "C:\\pages"
