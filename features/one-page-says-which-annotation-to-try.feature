# Source: specs/110-annotations-federation/spec.md
Feature: One page says which annotation to try

  @FR-056
  Scenario: The pages that improve retrieval have their own sidebar group
    Given the sidebar of the documentation
    Then the group "Find the right passages" lists "troubleshoot-retrieval-procedure, improve-retrieval-workbook, project-tags-in-embeddings-procedure, generate-contextual-tags-procedure, evaluate-retrieval-procedure, evaluation-workbook"

  @FR-057
  Scenario: A method that shows no gain says so
    Given the sidebar of the documentation
    Then the pages "improve-retrieval-workbook, project-tags-in-embeddings-procedure" say "no gain shown"
    And the pages "improve-retrieval-workbook, organize-concepts-with-skos-procedure" say "loss"
