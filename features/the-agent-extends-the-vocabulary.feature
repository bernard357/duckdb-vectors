# Source: specs/170-knowledge-loop/spec.md
Feature: The agent extends the vocabulary

  Background:
    Given a writable knowledge base with a vocabulary

  @FR-017
  Scenario: A concept under its parent
    When the agent adds a concept with a parent
    And the index is refreshed
    Then list_concepts shows it under its parent

  @FR-018
  Scenario: Existing lines are kept
    Given a vocabulary with comments and an order of its own
    When the agent adds a topic and a concept
    Then every line that existed is unchanged

  @FR-019
  Scenario Outline: A change that breaks a rule
    When the agent submits <change> with a valid one
    Then the whole request is refused with the reason
    And no file changes

    Examples:
      | change              |
      | a name already used |
      | an unknown parent   |
      | too many topics     |

  # TODO "a cycle" is named by the spec, but additions cannot make one: a new
  # concept has no narrower concept. The check of the scheme covers it.

  @FR-017
  Scenario Outline: A first entry creates the vocabulary
    Given a writable knowledge base without a vocabulary
    When the agent adds a first <entry>
    Then the vocabulary exists with this entry

    Examples:
      | entry   |
      | topic   |
      | concept |

  @FR-021
  Scenario: A preview of the additions
    When the agent previews the addition of a topic
    Then it gets the text to be added
    And no file changes
