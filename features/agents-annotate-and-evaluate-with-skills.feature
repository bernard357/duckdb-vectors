# Source: specs/110-annotations-federation/spec.md
Feature: Agents annotate and evaluate with skills

  @FR-058
  Scenario: The scripts depend on the package only
    Given the scripts of the skills "annotate-duckdb-vectors, evaluate-duckdb-vectors"
    Then each script imports only the standard library, yaml and duckdb_vectors

  @FR-059
  Scenario: The scripts never replace a curated file
    Given a copy of "fixtures/topics"
    When the skill script "annotate-duckdb-vectors/assess_collection.py" runs with "{kb}/pages --topics --out {kb}/pages"
    Then the file "pages/.topics.yaml" is unchanged
    When the skill script "annotate-duckdb-vectors/write_scenarios.py" runs with "--method topics --out {kb}/scenarios"
    Then it exits with status 0
    When the skill script "annotate-duckdb-vectors/write_scenarios.py" runs with "--method topics --out {kb}/scenarios"
    Then it exits with an error

  @FR-060
  Scenario: The summary prints every scenario and its reference set
    Given a copy of "fixtures/tagged"
    And the scenarios "title, path"
    When the campaign runs
    And the skill script "evaluate-duckdb-vectors/summarize_campaign.py" runs with "{results}"
    Then it exits with status 0
    And the output says "title"
    And the output says "path"
    And the output names the digest of the reference set
