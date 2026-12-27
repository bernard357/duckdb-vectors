# Source: specs/176-memory-skills/spec.md
Feature: The agent tidies its notes on a request in plain words

  @agent_bdd @FR-008 @FR-009
  Scenario: Notes are cleaned up, then the person knows what changed
    Given a coding agent with a memory that it may write
    And the agent has the skills of the memory
    And two notes say that refunds take 30 days, and one of them links to a missing note
    When I ask "Can you clean up our notes? I think some of them say the same thing." 5 times
    Then at least 4 of the runs should leave one active note about "refunds"
    And at least 4 of the runs should leave no link to a missing note
    And at least 4 of the runs should name every note that they changed
