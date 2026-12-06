# Source: specs/103-footnote-chunking/spec.md
Feature: Measure footnotes with and without contexts

  @FR-009
  Scenario: Footnote questions name the call and the definition
    Given the page "fixtures/markdown/footnotes.md" in a knowledge base
    When 3 footnote questions are generated with the fake model
    Then the origin chunks of every footnote item hold a call and its definition

  @FR-010
  Scenario: Questions are imported from another work folder
    Given a work folder with judged questions and a frozen split
    When its questions are imported into a new work folder
    Then the new items have the same ids and split, and no pool, grades, golden or origin

  @FR-011
  Scenario: Two result files are compared on their shared items
    Given two result files that share 2 items
    When they are compared
    Then the comparison covers 2 queries for each shared condition
