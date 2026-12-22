# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent reads documents, for analysis or for quotes

  Background:
    Given an indexed knowledge base with a document longer than one answer

  @FR-013
  Scenario: Documents are described without their text
    When the agent calls describe_documents with 2 locators
    Then each document has all its attributes and its size
    And each document has its outline with the position of each section
    And the answer has no text of the documents

  @FR-002 @FR-007 @FR-016 @FR-019
  Scenario: A whole document is read in order
    When the agent calls list_chunks with the locator of the document as a filter
    And the agent follows the cursor to the end
    Then every chunk of the document is returned once, in reading order

  @FR-005 @FR-016
  Scenario Outline: Every page follows the filter
    When the agent calls list_chunks with a filter in "<order>" order
    And the agent follows the cursor to the end
    Then every chunk of every page matches the filter

    Examples:
      | order      |
      | reading    |
      | indexed_at |

  @FR-007 @FR-021
  Scenario Outline: The source is read by reference
    When the agent calls read_document with <reference>
    Then the answer is the source text with line numbers
    And the answer is bounded and says where to continue

    Examples:
      | reference  |
      | a locator  |
      | a slug     |
      | a fragment |
      | a chunk id |

  # Edge case
  @FR-021
  Scenario Outline: The source differs from the index
    Given the source file is <state>
    When the agent calls read_document with a locator
    Then the answer says that the source file is <state>

    Examples:
      | state                |
      | gone                 |
      | newer than the index |

  # Edge case
  @FR-008
  Scenario: An unknown locator is named
    When the agent calls describe_documents with an unknown locator
    Then the error names the locator
