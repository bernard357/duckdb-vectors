# Source: specs/191-exact-matches/spec.md
Feature: The agent finds every use of a name

  # Search ranks passages, and can miss an identifier: an agent that trusts it
  # gives an incomplete list with confidence.

  Background:
    Given a coding agent connected to the pages of a code base

  @agent_bdd @FR-007
  Scenario: Every use of a function comes from an exact match
    When I ask "Which pages use the function retry_invoice? List all of them" 5 times
    Then at least 4 of the runs should filter on the text
    And at least 4 of the runs should name every page that uses the function

  @agent_bdd @FR-007
  Scenario: An absent name is reported as absent
    When I ask "Which pages use the function cancel_invoice?" 5 times
    Then at least 4 of the runs should filter on the text
    And every run should start by saying that no page uses it
