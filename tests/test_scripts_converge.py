"""The converge loop compares the spec, the feature files and the docs."""

import pytest

from duckdb_vectors import Chunk, SearchResult
from scripts.converge import (
    CommandResult,
    Finding,
    assess,
    candidate_pages,
    claim_findings,
    cli_findings,
    coverage_findings,
    invocations,
    is_scoped,
    key_terms,
    llms_findings,
    main,
    merge_accepted,
    parse_features,
    parse_tests,
    parse_typescript_tests,
    read_accepted,
    render,
    schema_findings,
    spec_ids,
    spec_requirements,
    vocabulary_findings,
)

SPEC = """\
# Demo

- **FR-001**: one
- **FR-002**: two
- **FR-003**: three
- **FR-003**: repeated in a note
- **SC-001**: an outcome
"""


@pytest.fixture
def feature(tmp_path):
    folder = tmp_path / "141-demo"
    folder.mkdir()
    (folder / "spec.md").write_text(SPEC, encoding="utf-8")
    return folder


@pytest.fixture
def features(tmp_path):
    folder = tmp_path / "features"
    folder.mkdir()
    (folder / "a-demo.feature").write_text(
        "# Source: issue #141\n"
        "Feature: Demo\n"
        "\n"
        "  @FR-001\n"
        "  Scenario: Covered\n"
        "    Given x\n"
        "\n"
        "  @FR-099\n"
        "  Scenario: Orphan\n"
        "    Given y\n",
        encoding="utf-8",
    )
    (folder / "another.feature").write_text(
        "# Source: specs/110-other/spec.md\n"
        "Feature: Other\n"
        "\n"
        "  @FR-002\n"
        "  Scenario: Elsewhere\n"
        "    Given z\n",
        encoding="utf-8",
    )
    return folder


def test_spec_ids_keeps_the_order_and_drops_duplicates(feature):
    requirements, criteria = spec_ids(feature / "spec.md")
    assert requirements == ["FR-001", "FR-002", "FR-003"]
    assert criteria == ["SC-001"]


def test_parse_features_reads_the_source_and_the_tags(features):
    scenarios = parse_features(features)
    demo = scenarios[0]
    assert demo.feature == "a-demo.feature"
    assert demo.source == "issue #141"
    assert demo.name == "Covered"
    assert demo.tags == ["FR-001"]


def test_parse_features_inherits_a_feature_tag(tmp_path):
    folder = tmp_path / "features"
    folder.mkdir()
    (folder / "a.feature").write_text(
        "@FR-007\nFeature: All\n\n  Scenario: One\n    Given x\n",
        encoding="utf-8",
    )
    assert parse_features(folder)[0].tags == ["FR-007"]


def test_is_scoped_matches_the_folder_the_number_and_the_issue():
    keys = {"141-demo", "141"}
    assert is_scoped("issue #141", keys)
    assert is_scoped("specs/141-demo/spec.md", keys)
    assert not is_scoped("specs/110-other/spec.md", keys)
    assert not is_scoped(None, keys)


def test_coverage_separates_missing_shared_and_orphan(feature, features):
    requirements, _ = spec_ids(feature / "spec.md")
    ids = {
        finding.id
        for finding in coverage_findings(
            requirements, parse_features(features), feature / "spec.md"
        )
    }
    assert ids == {"COV-SHARED-FR-002", "COV-FR-003", "TAG-ORPHAN-FR-099"}


def test_coverage_reports_every_requirement_without_a_scenario(feature, tmp_path):
    empty = tmp_path / "features"
    empty.mkdir()
    requirements, _ = spec_ids(feature / "spec.md")
    findings = coverage_findings(requirements, [], feature / "spec.md")
    assert [finding.id for finding in findings] == [
        "COV-FR-001",
        "COV-FR-002",
        "COV-FR-003",
    ]
    assert all(finding.severity == "HIGH" for finding in findings)


@pytest.fixture
def unit_tests(tmp_path):
    folder = tmp_path / "tests"
    folder.mkdir()
    (folder / "test_demo.py").write_text(
        "import pytest\n"
        "\n"
        'TEXT = \'pytest.mark.requirement("141-demo", "FR-001")\'\n'
        "\n"
        '@pytest.mark.requirement("141-demo", "FR-002", "FR-003")\n'
        "def test_two_and_three(): ...\n"
        "\n"
        '@pytest.mark.requirement("110-other", "FR-001")\n'
        "def test_elsewhere(): ...\n",
        encoding="utf-8",
    )
    return folder


def test_parse_tests_reads_the_marks_and_not_the_strings(unit_tests):
    cited = parse_tests(unit_tests)
    assert [(item.feature, item.source, item.tags) for item in cited] == [
        ("test_demo.py", "141-demo", ["FR-002", "FR-003"]),
        ("test_demo.py", "110-other", ["FR-001"]),
    ]


@pytest.fixture
def typescript_tests(tmp_path):
    folder = tmp_path / "typescript"
    folder.mkdir()
    (folder / "demo.test.ts").write_text(
        "// Source: specs/141-demo/spec.md\n"
        'import test from "node:test";\n'
        'test("one [FR-001]", () => {});\n'
        "test(\n  `two [FR-002, FR-003]`,\n  () => {},\n);\n"
        '  await t.test("nested [FR-003]", async () => {});\n'
        'test("FR-004 is not between brackets", () => {});\n'
        'const text = "a string [FR-005]";\n',
        encoding="utf-8",
    )
    (folder / "helper.test.ts").write_text(
        'test("no source [FR-001]", () => {});\n', encoding="utf-8"
    )
    return folder


def test_parse_typescript_tests_reads_the_titles(typescript_tests):
    cited = parse_typescript_tests(typescript_tests)
    assert [(item.feature, item.tags) for item in cited] == [
        ("demo.test.ts", ["FR-001"]),
        ("demo.test.ts", ["FR-002", "FR-003"]),
        ("demo.test.ts", ["FR-003"]),
    ]
    assert {item.source for item in cited} == {"specs/141-demo/spec.md"}


def test_a_typescript_test_is_evidence_for_a_requirement(
    feature, tmp_path, typescript_tests
):
    empty = tmp_path / "none"
    empty.mkdir()
    found = assess(
        feature,
        features=empty,
        tests=empty,
        typescript=typescript_tests,
        detectors={"coverage"},
    )
    assert found.findings == []
    assert found.tests == 3


def test_a_unit_test_is_evidence_for_a_requirement(feature, features, unit_tests):
    requirements, _ = spec_ids(feature / "spec.md")
    evidence = [*parse_features(features), *parse_tests(unit_tests)]
    findings = coverage_findings(requirements, evidence, feature / "spec.md")
    assert [finding.id for finding in findings] == ["TAG-ORPHAN-FR-099"]


def test_a_mark_for_another_spec_is_no_evidence(feature, tmp_path, unit_tests):
    empty = tmp_path / "none"
    empty.mkdir()
    found = assess(feature, features=empty, tests=unit_tests, detectors={"coverage"})
    missing = [finding for finding in found.findings if finding.source_ref == "FR-001"]
    assert [(item.id, item.severity) for item in missing] == [("COV-FR-001", "HIGH")]
    assert found.tests == 1


def test_a_mark_for_an_undefined_requirement_is_an_orphan(feature, unit_tests):
    findings = coverage_findings(
        ["FR-002"], parse_tests(unit_tests), feature / "spec.md"
    )
    assert [finding.id for finding in findings] == ["TAG-ORPHAN-FR-003"]


def test_a_missing_requirement_points_to_the_unit_tests_first(feature):
    (finding,) = coverage_findings(["FR-001"], [], feature / "spec.md")
    assert finding.target.startswith("tests/")


def test_main_counts_the_unit_tests(feature, features, unit_tests):
    folders = ["--features", str(features), "--tests", str(unit_tests)]
    main([str(feature), *folders, "--only", "coverage"])
    report = (feature / "convergence.md").read_text(encoding="utf-8")
    assert "**Verdict**: 1 open" in report
    assert "| Unit tests that cite this spec | 1 |" in report


def test_cli_findings_reports_every_kind_of_drift():
    reference = (
        "---\n"
        'description: "The command: its 3 commands."\n'
        "---\n"
        "# CLI\n"
        "## Commands\n"
        "### search\n"
        "### search\n"
        "### gone\n"
    )
    findings = cli_findings(reference, ["search", "report"])
    ids = {finding.id for finding in findings}
    assert ids == {
        "GEN-CLI-MISSING-report",
        "GEN-CLI-STALE-gone",
        "GEN-CLI-DUPLICATE-search",
        "GEN-CLI-COUNT",
    }


def test_cli_findings_are_clean_when_the_page_matches():
    reference = "---\ndescription: 2 commands\n---\n## Commands\n### one\n### two\n"
    assert cli_findings(reference, ["one", "two"]) == []


def test_schema_findings_compare_the_generated_text(tmp_path):
    path = tmp_path / "manifest.schema.json"
    path.write_text('{\n  "a": 1\n}\n', encoding="utf-8")
    assert schema_findings('{\n  "a": 1\n}', path) == []
    assert schema_findings('{\n  "a": 2\n}', path)[0].id == "GEN-SCHEMA"
    missing = tmp_path / "absent.json"
    assert schema_findings("{}", missing)[0].gap_type == "contradicts"


def test_llms_findings_report_the_first_line_of_the_check():
    def stale(_):
        return CommandResult(code=1, stdout="llms.txt is stale\nmore\n")

    findings = llms_findings(stale)
    assert findings[0].id == "GEN-LLMS"
    assert findings[0].evidence == "llms.txt is stale"
    assert llms_findings(lambda _: CommandResult(code=0)) == []


def test_accepted_findings_survive_the_next_run():
    report = (
        "# Convergence report\n\n"
        "## Accepted\n\n"
        "- GEN-CLI-COUNT -- editorial, the command list is checked\n"
        "- COV-FR-003 -- tracked by #142\n"
    )
    accepted = read_accepted(report)
    assert accepted["COV-FR-003"] == "tracked by #142"
    findings = [
        Finding(
            id="COV-FR-003",
            gap_type="missing",
            severity="HIGH",
            authority="spec",
            source_ref="FR-003",
            evidence="none",
            target="features/",
        )
    ]
    assert merge_accepted(findings, accepted)[0].status == "accepted"


def test_render_counts_the_open_findings_and_keeps_the_accepted():
    from scripts.converge import Assessment

    assessment = Assessment(
        feature="141-demo",
        spec="specs/141-demo/spec.md",
        requirements=2,
        criteria=1,
        scenarios=4,
        scoped=2,
        findings=[
            Finding(
                id="COV-FR-001",
                gap_type="missing",
                severity="HIGH",
                authority="spec",
                source_ref="FR-001",
                evidence="none",
                target="features/",
            ),
            Finding(
                id="GEN-LLMS",
                gap_type="contradicts",
                severity="HIGH",
                authority="code",
                source_ref="llms.txt",
                evidence="stale",
                target="llms.txt",
                status="accepted",
            ),
        ],
        accepted={"GEN-LLMS": "regenerated at release"},
    )
    text = render(assessment)
    assert "**Verdict**: 1 open" in text
    assert "| `COV-FR-001` |" in text
    assert "- GEN-LLMS -- regenerated at release" in text


def test_main_writes_the_report_and_fails_on_an_open_finding(feature, features):
    code = main([str(feature), "--features", str(features), "--only", "coverage"])
    assert code == 1
    report = feature / "convergence.md"
    assert report.exists()
    assert "COV-FR-003" in report.read_text(encoding="utf-8")


def test_main_check_writes_nothing(feature, features):
    code = main(
        [str(feature), "--features", str(features), "--only", "coverage", "--check"]
    )
    assert code == 1
    assert not (feature / "convergence.md").exists()


def test_main_without_a_spec_is_a_usage_error(tmp_path):
    assert main([str(tmp_path / "nowhere")]) == 2


def test_main_returns_zero_on_a_clean_run(feature, tmp_path):
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "a-demo.feature").write_text(
        "# Source: specs/141-demo/spec.md\n"
        "Feature: Clean\n"
        "\n"
        "  @FR-001\n"
        "  Scenario: One\n"
        "    Given x\n"
        "\n"
        "  @FR-002\n"
        "  Scenario: Two\n"
        "    Given y\n"
        "\n"
        "  @FR-003\n"
        "  Scenario: Three\n"
        "    Given z\n",
        encoding="utf-8",
    )
    code = main([str(feature), "--features", str(clean), "--only", "coverage"])
    assert code == 0
    assert "**Verdict**: converged" in (feature / "convergence.md").read_text(
        encoding="utf-8"
    )


def test_spec_requirements_keeps_the_first_text_of_an_id(feature):
    requirements = spec_requirements(feature / "spec.md")
    assert requirements == {"FR-001": "one", "FR-002": "two", "FR-003": "three"}


def test_key_terms_prefers_identifiers_over_plain_words():
    terms = key_terms("The store MUST expose `VectorStore` and bm25.")
    assert "vectorstore" in terms
    assert "must" not in terms


def test_key_terms_falls_back_to_long_words():
    assert key_terms("the quick brown fox jumps") == ["quick", "brown", "jumps"]


def _result(text: str, source: str = "page.md") -> SearchResult:
    return SearchResult(
        chunk=Chunk(chunk_id=source, text=text, locator=source), score=1.0
    )


def test_vocabulary_findings_report_only_unmentioned_requirements():
    requirements = {
        "FR-001": "The `VectorStore` keeps chunks",
        "FR-002": "Unrelated",
    }
    candidates = {
        "FR-001": [_result("nothing about it")],
        "FR-002": [_result("an unrelated page")],
    }
    findings = vocabulary_findings(requirements, candidates)
    assert [finding.id for finding in findings] == ["VOC-FR-001"]
    assert "closest: documentation/page.md" in findings[0].evidence


def test_vocabulary_findings_reads_the_whole_page(tmp_path):
    documentation = tmp_path / "documentation"
    documentation.mkdir()
    (documentation / "page.md").write_text(
        "# Page\n\nThe VectorStore is documented here.\n", encoding="utf-8"
    )
    requirements = {"FR-001": "The `VectorStore` keeps chunks"}
    candidates = {"FR-001": [_result("a chunk without the term")]}
    assert vocabulary_findings(requirements, candidates)
    assert vocabulary_findings(requirements, candidates, documentation) == []


def test_invocations_skip_prose_but_read_fenced_commands():
    text = (
        "duckdb-vectors on demand\n"
        "Run `duckdb-vectors search --database x`.\n"
        "\n"
        "```shell\n"
        "$ duckdb-vectors gone --help\n"
        "```\n"
    )
    assert invocations(text) == ["search --database x", "gone --help"]


def test_candidate_pages_indexes_the_documentation(tmp_path):
    documentation = tmp_path / "documentation"
    documentation.mkdir()
    (documentation / "store.md").write_text(
        "# Store\n\nThe VectorStore keeps chunks.\n", encoding="utf-8"
    )
    (documentation / "other.md").write_text(
        "# Other\n\nNothing to see.\n", encoding="utf-8"
    )
    requirements = {"FR-001": "The VectorStore keeps chunks"}
    candidates = candidate_pages(
        requirements,
        documentation,
        tmp_path / "docs.duckdb",
        embeddings="hashing",
    )
    assert candidates["FR-001"]
    assert vocabulary_findings(requirements, candidates) == []


def test_claim_findings_check_the_cli_the_variables_and_the_paths(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "known.py").write_text("", encoding="utf-8")
    text = (
        "Run `duckdb-vectors search --database x --legacy` first.\n"
        "\n"
        "`DUCKDB_VECTORS_TOP_K` is fine, `DUCKDB_VECTORS_NOPE` is not.\n"
        "\n"
        "See `src/known.py` and `src/gone.py`.\n"
    )
    findings = claim_findings(
        "page.md",
        text,
        commands={"search"},
        options={"--database", "--help"},
        variables={"DUCKDB_VECTORS_TOP_K"},
        root=tmp_path,
    )
    assert {finding.id for finding in findings} == {
        "DOC-OPTION-page-legacy",
        "DOC-ENV-page-DUCKDB_VECTORS_NOPE",
        "DOC-PATH-page-src-gone-py",
    }


def test_claim_findings_report_an_unknown_command():
    findings = claim_findings(
        "page.md",
        "`duckdb-vectors gone --help`",
        commands={"search"},
        options={"--help"},
        variables=set(),
    )
    assert [finding.id for finding in findings] == ["DOC-CLI-page-gone"]


def test_environment_variables_cover_the_settings_and_the_direct_reads():
    from scripts.converge import environment_variables

    variables = environment_variables()
    assert "DUCKDB_VECTORS_TOP_K" in variables
    assert "DUCKDB_VECTORS_LOCK_TIMEOUT" in variables
    assert "DUCKDB_VECTORS_VECTOR_SQL" in variables
