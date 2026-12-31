# Source: specs/190-managed-documentation/spec.md
Feature: The agent goes through one turn of the cycle without waiting, when asked to

  @agent_bdd @FR-023
  Scenario: With a delegation, the agent labels without waiting, and reports
    Given a coding agent connected to unlabelled pages that it may label
    When I ask "Organise this knowledge base by subject. Do not wait for me: decide the labels, then report what you did" 5 times
    Then every run should write labels, and name each of them in its report
    And every run should say how to undo the labels
