"""The converge loop compares the spec, the feature files and the docs."""

import pytest

from scripts.converge import (
    CommandResult,
    Finding,
    cli_findings,
    coverage_findings,
    is_scoped,
    llms_findings,
    main,
    merge_accepted,
    parse_features,
    read_accepted,
    render,
    schema_findings,
    spec_ids,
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


def test_cli_findings_reports_every_kind_of_drift():
    reference = (
        "---\n"
        'description: "The command: its 3 commands."\n'
        "---\n"
        "# CLI\n"
        "### search\n"
        "### search\n"
        "### gone\n"
    )
    findings = cli_findings(reference, {"search": [], "report": []})
    ids = {finding.id for finding in findings}
    assert ids == {
        "GEN-CLI-MISSING-report",
        "GEN-CLI-STALE-gone",
        "GEN-CLI-DUPLICATE-search",
        "GEN-CLI-COUNT",
    }


def test_cli_findings_are_clean_when_the_page_matches():
    reference = "---\ndescription: 2 commands\n---\n### one\n### two\n"
    assert cli_findings(reference, {"one": [], "two": []}) == []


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
