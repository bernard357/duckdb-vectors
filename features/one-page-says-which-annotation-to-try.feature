# Source: specs/110-annotations-federation/spec.md
Feature: One page says which annotation to try

  @FR-056
  Scenario: The annotation pages have their own sidebar group
    Given the sidebar of the documentation
    Then the group "Prepare retrieval annotations" lists "annotations-workbook, model-context-workbook, breadcrumbs-workbook, notes-workbook, skos-concepts-workbook, topics-workbook, evaluation-workbook"

  @FR-057
  Scenario: A method with no campaign says so
    Given the sidebar of the documentation
    Then the pages "skos-concepts-workbook, topics-workbook, notes-workbook" say "not measured"
