# Source: specs/108-section-attributes/spec.md
Feature: A scenario is a manifest

  @FR-013 @FR-014
  Scenario: Two scenario manifests share their questions and write two result files
    Given a knowledge base with judged questions
    And a scenario manifest "breadcrumbs" with the prefix "title: $.document.title"
    And a scenario manifest "paths" with the suffix "path: $.document.path"
    When evaluate-retrieval runs with each manifest
    Then each result holds the conditions "baseline" and "scenario"
    And the result files are named after "breadcrumbs" and "paths"
    And compare-results pairs the two files

  @FR-015
  Scenario Outline: The options of tag sets are gone
    When evaluate-retrieval runs with "<option>"
    Then the option is unknown

    Examples:
      | option      |
      | --tags      |
      | --free-tags |
      | --placements |
