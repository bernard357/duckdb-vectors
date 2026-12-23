# Source: specs/170-knowledge-loop/spec.md
Feature: The agent groups the knowledge base into named drafts

  @FR-001 @FR-003
  Scenario: Families of documents
    Given documents of several known families
    When the agent groups by "categories"
    Then each document is in one group at most
    And the families are in distinct groups

  @FR-001 @FR-003
  Scenario: A subject that recurs across documents
    Given a subject treated in one section of many documents
    When the agent groups by "facets"
    Then a group gathers these sections across the documents

  @FR-001
  Scenario: Versions of the same document
    Given several versions of the same document
    When the agent groups by "revisions"
    Then the versions are in one group
    And documents that only share a theme are not in it

  @FR-002 @FR-005
  Scenario: A part of the knowledge base
    Given documents of several known families
    And a draft saved under another name
    When the agent groups with a filter
    Then only the matching documents are grouped
    And the other draft is unchanged

  @FR-002
  Scenario: A number of groups
    Given documents of several known families
    When the agent asks for 2 groups
    Then it gets at most 2 groups
    And the answer says how many members are in no group

  @FR-021
  Scenario: A preview saves nothing
    Given documents of several known families
    When the agent previews a grouping
    Then it gets the groups of the same request
    And no draft is saved

  @FR-004
  Scenario: The same request gives the same groups
    Given documents of several known families
    When the agent groups twice with the same request
    Then the groups and their identifiers are the same

  # Edge case
  @FR-007
  Scenario: A scope above the limit
    Given documents of several known families
    And a limit below their number
    When the agent groups by "categories"
    Then the error gives the limit and the size found

  # Edge case
  @FR-005
  Scenario: A name used again
    Given documents of several known families
    When the agent groups twice under one name
    Then one draft has this name
    And the answer says that it replaced the previous one

  @FR-008
  Scenario: A draft is deleted by name
    Given documents of several known families
    And a draft saved under another name
    When the agent deletes this draft
    Then no draft has this name
