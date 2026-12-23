# Source: specs/170-knowledge-loop/spec.md
Feature: The agent understands a group well enough to name it

  Background:
    Given a saved draft of known families

  @FR-009
  Scenario: The evidence of a group
    When the agent describes the draft
    Then each group has its size, headings, central passages and distinctive terms
    And each group has the existing labels with their share of the members

  @FR-010
  Scenario: The description stays bounded
    Given a draft with more groups than a description holds
    When the agent describes the draft
    Then the answer says how many groups it leaves out
    And the agent can ask for the groups left out

  @FR-011
  Scenario Outline: The members of a group are a filter
    When the agent selects a group with "<tool>"
    Then it gets exactly the members of the group

    Examples:
      | tool            |
      | list_documents  |
      | count_documents |
      | search          |

  @FR-006
  Scenario: A draft made before a change
    When a document changes and the index is refreshed
    And the agent describes the draft
    Then the draft is marked as outdated
    And its groups can still be read

  @FR-008
  Scenario: The list of the drafts
    Given a second draft of another kind
    When the agent asks which drafts exist
    Then it gets their names, kinds, dates and states
