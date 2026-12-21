# Source: specs/126-context-text-jobs/spec.md
Feature: A context block cites its passages

  @FR-001
  Scenario: Hits are numbered in ranked order
    Given two ranked search hits
    When the hits are formatted as context
    Then the block numbers them "1" and "2" in that order

  @FR-002
  Scenario: An entry carries its id, file, title and text
    Given a hit with the id "faq:0", the file "O'Brien.md" and the title "A | B"
    When the hit is formatted as context
    Then the block shows "id: faq:0"
    And the block shows "locator: file://O'Brien.md"
    And the block shows "title: A \| B"
    And the block shows the hit text
    And the citation escapes the source as "file://O\'Brien.md"

  @FR-003
  Scenario: The objective explains the citation grammar
    Given two ranked search hits
    When the hits are formatted as context
    Then the objective cites the marker
    And the example cites the first hit id

  @FR-003
  Scenario: The objective can be omitted
    Given two ranked search hits
    When the hits are formatted without the instruction
    Then the block has no objective

  @FR-004
  Scenario: No hit gives an empty block
    Given no search hit
    When the hits are formatted as context
    Then the block is empty

  @FR-005
  Scenario: The MCP search tool formats on request
    Given a searchable folder of 2 documents
    When the agent searches for "quick brown fox" with format "json"
    Then the search result is a JSON array
    When the agent searches for "quick brown fox" with format "context"
    Then the search result starts with "# Context"
