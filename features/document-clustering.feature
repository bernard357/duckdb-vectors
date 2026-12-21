# Source: specs/159-mcp-cluster-verbs/spec.md (FR-001 to FR-013)
# The scenarios carry the issue marker; each comment names the spec requirements.
Feature: Document clustering from an agent

  @FR-159
  # FR-001, FR-013
  Scenario: The cluster tools are registered without a folder
    Given an MCP server on a knowledge base
    Then the tool "cluster" is registered
    And the tool "clusters" is registered
    And the tool "index" is not registered

  @FR-159
  # FR-003, FR-004, FR-005
  Scenario: An index invalidates the derived groups and keeps the pinned one
    Given an MCP server on a knowledge base indexed from "fixtures/clusters/pages"
    When the agent clusters with a minimum size of 2
    Then clusters reports state "current"
    And the parameters record a minimum size of 2
    When the agent indexes the served folder
    Then clusters reports state "invalidated"
    And the parameters record a minimum size of 2
    And the group "manual" is pinned
    And no other group is listed

  @FR-159
  # FR-006, FR-007
  Scenario: One group is read by id
    Given an MCP server on a knowledge base indexed from "fixtures/clusters/pages"
    When the agent clusters with a minimum size of 2
    And the agent reads the first group
    Then the group carries its medoid
    And the group carries its sorted members

  @FR-159
  # FR-009
  Scenario: A second run replaces the parameters
    Given an MCP server on a knowledge base indexed from "fixtures/clusters/pages"
    When the agent clusters with a minimum size of 2
    And the agent clusters with a threshold of 0.2 and a minimum size of 1
    Then the parameters record a threshold of 0.2
    And the parameters record a minimum size of 1
