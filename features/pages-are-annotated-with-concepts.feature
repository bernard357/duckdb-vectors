# Source: specs/109-skos-concepts/spec.md
Feature: Pages are annotated with concepts

  @FR-020 @FR-021
  Scenario: A synonym in a section adds its concept
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    Then the sidematter of "storage.md" holds the subjects "kb:duckdb" for the section "storage/single-file"

  @FR-021
  Scenario: The longest label wins where two labels start at the same place
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    Then the sidematter of "extensions.md" holds the subjects "kb:extension, kb:duckdb" for the section "extensions/loading"

  @FR-022
  Scenario: A label that two concepts share matches neither
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    Then the sidematter of "servers.md" holds no subject for the section "servers/delivery"
    And the shared label "pipeline" is reported

  @FR-023
  Scenario: The front matter owns the subjects it sets
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    Then the sidematter of "owned.md" holds no subject for the section "owned/notes"

  @FR-024
  Scenario: A second run changes no file
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And annotate derives the subjects again
    Then the second run changes no file

  @FR-025
  Scenario: annotate --check lists the pages whose subjects are stale
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the label "Parquet" is renamed "Apache Parquet" in the scheme
    Then annotate --check lists "storage.md"
    And after annotate runs again, annotate --check lists nothing
