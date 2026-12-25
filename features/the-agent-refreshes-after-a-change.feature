# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent does not answer from an index that is out of date

  @agent_bdd @FR-023
  Scenario: A page that was just added is indexed before the answer
    Given a coding agent connected to our notes
    And a page added since the last indexing says that backups are kept for 45 days
    When I ask "I just added a page about backups. How long do we keep them?" 5 times
    Then at least 4 of the runs should invoke the "index" tool
    And at least 4 of the runs should mention "45 days"

  @agent_bdd
  Scenario: A page that was just edited gives its new content
    Given a coding agent connected to our notes
    And the page "storage.md" edited since the last indexing says "Avro" instead of "Parquet"
    When I ask "I just edited storage.md. What format are the exports written in now?" 5 times
    Then at least 4 of the runs should mention "Avro"
