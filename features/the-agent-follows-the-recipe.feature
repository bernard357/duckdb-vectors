# Source: specs/170-knowledge-loop/spec.md
Feature: The agent follows a guided recipe

  # TODO The conversation with a person (approval, renaming, merging) is checked
  # by hand with a real agent: see quickstart.md and SC-009.

  @FR-026
  Scenario: The recipe is offered
    Given a manifest with the permission
    When the client lists the prompts
    Then the recipe is there with an optional subject

  @FR-026
  Scenario: The recipe asks for approval before writing
    Given a manifest with the permission
    When the client gets the recipe
    Then the approval of the person comes before the tools that write files

  @FR-026
  Scenario: The recipe without the permission
    Given a manifest that does not mention the permission
    When the client gets the recipe
    Then it ends with the proposals
    And it says how the owner can allow the next steps
