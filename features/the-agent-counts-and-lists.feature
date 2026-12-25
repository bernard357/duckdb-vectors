# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent counts and lists instead of guessing from a search

  # Search returns the best passages, never all of them: an agent that counts
  # its results gives a wrong number with confidence.

  Background:
    Given a coding agent connected to our notes

  @agent_bdd @FR-007 @FR-018
  Scenario: A number comes from a filter on a subject that the agent looked up
    When I ask "How many of our notes have the concept database or a narrower one?" 5 times
    Then at least 4 of the runs should read the concepts before the first filter
    And at least 4 of the runs should state the total that the filter gave

  @agent_bdd @FR-007 @FR-018
  Scenario: A complete list comes from the list of documents
    When I ask "List every note that has the concept database or a narrower one" 5 times
    Then at least 4 of the runs should invoke the "list_documents" tool
    And at least 4 of the runs should mention "storage.md"
    And at least 4 of the runs should mention "owned.md"
