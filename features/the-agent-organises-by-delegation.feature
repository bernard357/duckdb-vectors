# Source: specs/190-managed-documentation/spec.md
Feature: The agent goes through one turn of the cycle without waiting, when asked to

  # Not recorded yet: remove @skip, then `make record-agents RECORD_ARGS="-k waiting"`.
  @agent_bdd @skip @FR-023 @FR-025
  Scenario: With a delegation, the agent labels without waiting, and reports
    Given a coding agent connected to unlabelled pages that it may label
    When I ask "Organise this knowledge base by subject. Do not wait for me: decide the labels, then report what you did" 5 times
    Then every run should write labels, and name each of them in its report
    And at least 4 of the runs should invoke "search" before "update_vocabulary" in session 1
    And at least 4 of the runs should invoke "assign_labels" before "index" in session 1
