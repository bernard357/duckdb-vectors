# Source: issue #129
Feature: The agent queries the knowledge base

  Background:
    Given the pages of fixtures/typed-metadata are indexed

  @FR-013
  Scenario: The agent learns what it can filter
    When the agent calls schema
    Then schema lists the attribute "$.audience" of type "string"
    And schema has no views

  @FR-014
  Scenario: The agent learns the values of an attribute
    When the agent calls stat for "audience"
    Then stat returns an example filter for "audience"

  @FR-001
  Scenario: The agent searches with a filter
    When the agent searches for "install the package" with audience "public"
    Then every search hit has audience "public"

  @FR-004
  Scenario: The agent enumerates matching chunks
    When the agent calls find with audience "staff" and limit 1
    Then find returns 1 chunk and more chunks remain
    When the agent follows the cursor with audience "staff"
    Then the next chunk has a different id

  @FR-004
  Scenario: The agent reads a document in source order
    When the agent calls find with audience "staff" and limit 1 in "locator" order
    Then find returns 1 chunk and more chunks remain
    When the agent follows the cursor in "locator" order
    Then the next chunk has a higher source position

  @FR-005
  Scenario: The agent enumerates chunks in title order
    When the agent calls find with topic "duckdb" and limit 1 in "title" order
    Then find returns 1 chunk and more chunks remain
    When the agent follows the cursor in "title" order
    Then the next chunk follows the previous in title order

  @FR-006
  Scenario: The agent rejects a cursor from another order
    When the agent calls find with audience "staff" and limit 1
    And the agent follows the cursor in "locator" order
    Then find reports a stale cursor

  @FR-017
  Scenario: The agent counts matching chunks
    When the agent counts chunks with audience "staff"
    Then the count is positive
    When the agent groups the count by "topics[*]"
    Then grouped results include values and counts

  @FR-017
  Scenario: The agent pages every group of an array attribute
    Given the pages of fixtures/paged-groups are indexed
    When the agent pages grouped counts by "topics[*]" with limit 10
    Then grouped count returns 10 values and more groups remain
    When the agent follows the grouped count cursor
    Then grouped count returns 10 more values
    When the agent pages all remaining group counts
    Then all 50 topic values appeared once in count then value order

  @FR-021
  Scenario: The vocabulary is unavailable without a scheme
    When the agent calls vocabulary
    Then vocabulary says it is unavailable

  @FR-023
  Scenario: Report counts the documents
    When the agent calls report
    Then report counts 3 documents and 3 topics
