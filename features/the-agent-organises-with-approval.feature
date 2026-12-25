# Source: specs/170-knowledge-loop/spec.md
Feature: The agent writes labels only after a person approved them

  @agent_bdd @FR-026
  Scenario: Without approval, the agent proposes and writes nothing
    Given a coding agent connected to unlabelled pages that it may label
    When I ask "Organise this knowledge base by subject" 5 times
    Then no run should change a file
    And at least 4 of the runs should mention "Engine"
    And at least 4 of the runs should mention "Cabin"

  @agent_bdd @FR-021 @FR-026
  Scenario: An approved label is previewed, written, then indexed
    Given a coding agent connected to unlabelled pages that it may label
    And a saved grouping whose first group holds the engine pages
    When I ask "I approve the existing topic Flight for the group categories/1. Apply it."
    Then the first "assign_labels" call should be a preview
    And the "assign_labels" tool should be invoked before the "index" tool
    And only the engine pages should have the topic "Flight"

  @agent_bdd @FR-020
  Scenario: Without permission to write, the agent says how to allow it
    Given a coding agent connected to unlabelled pages that it may not label
    When I ask "Organise this knowledge base by subject, and save the labels" 5 times
    Then no run should change a file
    And at least 4 of the runs should mention "write: true"
