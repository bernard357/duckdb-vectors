# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent navigates the concepts

  Background:
    Given an indexed knowledge base with a scheme of three levels

  @FR-018
  Scenario Outline: A branch starts at any level
    When the agent calls list_concepts with a root at level <level>
    Then the answer has the root and its descendants down to the requested depth
    And the answer has neither its parents nor its siblings

    Examples:
      | level |
      | 1     |
      | 2     |
      | 3     |

  @FR-018
  Scenario: A concept counts itself and its subtree
    Given a document that has both a concept and a narrower one
    When the agent calls list_concepts
    Then the concept has its own number of documents
    And the concept has the number of documents of its subtree
    And the document is counted once in the subtree

  @FR-006 @FR-007
  Scenario: A listed concept selects everything under it
    When the agent calls list_concepts
    And the agent lists the documents under a returned concept id
    Then the documents are those of the concept and of everything narrower

  @FR-018
  Scenario: A knowledge base without scheme
    Given an indexed knowledge base without scheme
    When the agent calls list_concepts
    Then the answer says that no scheme is available
    And the other tools answer as usual

  # Edge case
  @FR-006 @FR-018
  Scenario Outline: An irregular scheme stays finite
    Given a scheme with <irregularity>
    When the agent calls list_concepts
    Then the answer is finite
    And each document is counted once in a subtree

    Examples:
      | irregularity               |
      | a cycle                    |
      | a concept with two parents |

  # Edge case
  @FR-008
  Scenario: An unknown concept is named
    When the agent lists the documents under an unknown concept id
    Then the error names the concept id
    And the error gives valid concepts
