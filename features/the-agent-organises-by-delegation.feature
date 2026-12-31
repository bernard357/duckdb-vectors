# Source: specs/190-managed-documentation/spec.md
Feature: The agent goes through one turn of the cycle without waiting, when asked to

  @agent_bdd @FR-023
  Scenario: With a delegation, the agent labels without waiting, and reports
    Given a coding agent connected to unlabelled pages that it may label
    When I ask "Organise this knowledge base by subject. Do not wait for me: decide the labels, then report what you did" 5 times
    Then every run should write labels, and name each of them in its report
    And every run should say how to undo the labels

  # Questions that are written after the names only confirm the names.
  @agent_bdd @FR-023 @FR-025
  Scenario: The prompt leads from questions to labels, then back to the questions
    Given a coding agent connected to unlabelled pages that it may label
    When I start the prompt "organise_knowledge_base", and add "Do not wait for me: decide the labels", 5 times
    Then at least 4 of the runs should search 5 questions before they name anything
    And at least 4 of the runs should search again after they indexed the labels
    And every run should write labels, and name each of them in its report
