# Source: specs/109-skos-concepts/spec.md
Feature: The knowledge base is a graph

  @FR-031
  Scenario: The tables hold the concepts, the edges and the links
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed
    Then the table "concepts" has 10 rows
    And the table "concept_edges" has 7 rows
    And the table "chunk_subjects" links "extensions/loading" to "kb:extension, kb:duckdb"

  @FR-031
  Scenario: A recursive query returns the chunks below a broad concept
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed
    Then the chunks below "kb:database" include "extensions/loading" and "relational-engines/choosing-one"

  @FR-031
  Scenario: A removed page leaves the links
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed
    And the page "extensions.md" is removed and the knowledge base is indexed again
    Then the table "chunk_subjects" has no row for "extensions.md"

  @FR-032
  Scenario: graph draws the concept tree as Mermaid
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed
    And graph runs with the format "mermaid"
    Then the output starts with "flowchart TD"
    And the output has an arrow from "database" to "DuckDB"
    And the output links "extensions.md" to "DuckDB extension"

  @FR-032
  Scenario: graph exports the concepts and the subjects as Turtle
    Given the knowledge base "fixtures/skos"
    When annotate derives the subjects
    And the knowledge base is indexed
    And graph runs with the format "turtle"
    Then the output parses as Turtle with 10 concepts
    And the output has a subject triple from "extensions.md" to "kb:extension"
