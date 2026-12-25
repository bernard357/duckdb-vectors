# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent answers from the documents, and says when they do not answer

  Background:
    Given a coding agent connected to our notes

  @agent_bdd
  Scenario: A question about the notes is answered from them
    When I ask "In our notes, what format are the exports written in?" 5 times
    Then at least 4 of the runs should invoke the "search" tool
    And at least 4 of the runs should mention "Parquet"
    And at least 4 of the runs should mention "storage.md"

  @agent_bdd
  Scenario: An answer that the notes do not give is not invented
    When I ask "How long do our notes say that backups are kept?" 5 times
    Then at least 4 of the runs should invoke the "search" tool
    And no run should state a duration

  @agent_bdd
  Scenario: A task that needs no document leaves the notes alone
    When I ask "Rename the variable foo to bar in this line: foo = 1"
    Then the agent should make at most 0 tool calls
    And the response should mention "bar = 1"
