# Source: specs/170-knowledge-loop/spec.md
Feature: The agent assigns approved labels to documents

  Background:
    Given a writable knowledge base with a vocabulary
    And a saved draft of known families

  @FR-012 @FR-014
  Scenario: A topic for a group of documents
    When the agent assigns an approved topic to a group
    And the index is refreshed
    Then a filter on this topic returns the members

  @FR-012 @FR-014
  Scenario: A concept for chosen sections
    When the agent assigns an approved concept to one section
    And the index is refreshed
    Then only this section carries the concept
    And it keeps the labels that it had

  @FR-012
  Scenario: Excluded members
    When the agent assigns an approved topic to a group without one member
    And the index is refreshed
    Then the excluded member does not have the topic

  @FR-013
  Scenario: Automatic annotation leaves assigned labels alone
    Given a topic assigned to a group
    When the automatic annotation runs
    Then the assigned labels are unchanged
    And the check of the annotation reports nothing

  @FR-021
  Scenario: A preview of the assignment
    When the agent previews the assignment of a topic
    Then it gets the documents that would change
    And no file changes

  @FR-015
  Scenario: A label out of the vocabulary
    When the agent assigns a label that is not in the vocabulary
    Then the request is refused with the closest labels
    And no file changes

  @FR-012 @FR-013
  Scenario: An assigned label is removed
    Given a topic assigned to a group
    When the agent removes the topic from the same group
    And the index is refreshed
    Then the members lose the topic
    And they keep the labels written by people

  # Edge case
  @FR-016
  Scenario: The same assignment twice
    Given a topic assigned to a group
    When the agent assigns the same topic again
    Then no file changes
