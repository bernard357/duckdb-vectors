# Source: specs/109-skos-concepts/spec.md
Feature: Concepts are projected into the embedded text

  @FR-026
  Scenario: Page and section subjects are unioned
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the pages are chunked
    Then the chunk of "storage/single-file" carries the subjects "kb:database, kb:duckdb"
    And the chunk of "storage/columnar-exports" carries the subjects "kb:database, kb:parquet"

  @FR-027
  Scenario: The resolved mapping holds labels one hop away, never a hidden one
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed
    Then the chunk of "extensions/loading" resolves the labels "DuckDB extension, DuckDB, Duck DB"
    And the chunk of "extensions/loading" resolves the broader "DuckDB, database"
    And the chunk of "servers/client-and-server" resolves the related "Parquet"
    And no chunk resolves the label "DuckBD"

  @FR-028
  Scenario: The labels reach the embedded text as a prefix and a suffix
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed with the manifest "skos-hierarchy.yaml"
    Then the embedded text of "extensions/loading" starts with "concepts: DuckDB extension, DuckDB, Duck DB"
    And the embedded text of "extensions/loading" holds the line "broader: DuckDB, database" after the body
    And the embedded text of "extensions/loading" ends with "narrower: DuckDB extension"

  @FR-029
  Scenario: A label edit embeds again only the chunks that carry it
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed with the manifest "skos-hierarchy.yaml"
    And the label "Parquet" is renamed "Apache Parquet" in the scheme
    And the knowledge base is indexed with the manifest "skos-hierarchy.yaml"
    Then 1 chunk is embedded again

  @FR-030
  Scenario: Without a scheme nothing is resolved
    Given the knowledge base "fixtures/skos" without a scheme
    When annotate derives the subjects
    And the knowledge base is indexed
    Then no chunk resolves a label

  @FR-027
  Scenario: An unknown subject is kept and reported
    Given the knowledge base "fixtures/skos"
    And the front matter of "relational.md" sets the subject "kb:unknown"
    When the knowledge base is indexed
    Then the chunk of "relational-engines/choosing-one" carries the subjects "kb:unknown"
    And the unknown subject "kb:unknown" is reported
