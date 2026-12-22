# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent searches, then refines

  Background:
    Given an indexed knowledge base

  @FR-022
  Scenario: Hits carry no metadata by default
    When the agent searches without naming attributes
    Then every hit has its text, title, identifiers and score
    And no hit has metadata

  @FR-022
  Scenario: Named attributes do not change the ranking
    When the agent searches without naming attributes
    And the agent repeats the search with some attribute names
    Then every hit has the named attributes that its chunk carries
    And the hits are in the same order

  @FR-001 @FR-002 @FR-005
  Scenario: A search stays inside the named documents
    When the agent searches with a filter on the locators of 2 documents
    Then every hit belongs to one of the 2 documents

  # From FR-022: the spec has no acceptance item for the context format.
  @FR-022
  Scenario: The context format is kept
    When the agent searches with the format "context"
    Then the answer is a numbered text block with a citation instruction
