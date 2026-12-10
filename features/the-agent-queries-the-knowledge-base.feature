# Source: issue #122
Feature: The agent queries the knowledge base

  Background:
    Given the pages of fixtures/topics are indexed

  Scenario: The agent learns what it can query
    When the agent calls schema
    Then schema lists the view "kb_topics" with the columns "chunk_id" and "topic"
    And schema lists the statement "topics" from the "reference" statements

  Scenario: The agent runs a statement by name
    When the agent calls sql with "topics"
    Then sql returns the statement "topics"
    And sql returns a row whose "topic" is "Invoicing"

  Scenario: The agent runs its own SELECT over the views
    When the agent calls sql with "SELECT DISTINCT topic FROM kb_topics"
    Then sql returns the columns "topic"
    And sql returns a row whose "topic" is "Invoicing"

  Scenario: A large answer is cut and says so
    When the agent calls sql with "SELECT chunk_id FROM kb_chunks" and at most 1 row
    Then sql returns 1 row
    And sql says the answer is truncated

  Scenario: A statement cannot write a file
    When the agent calls sql with "COPY (SELECT 1) TO 'leak.csv'"
    Then the tool call fails with "Permission Error"
    And no file "leak.csv" was written

  Scenario: Report counts what the views see
    When the agent calls report
    Then report counts 2 documents and 1 topic
