# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent understands the attributes and their values

  Background:
    Given an indexed knowledge base with text, number, boolean, date and list attributes, some of them at section level

  @FR-012
  Scenario: Every attribute has one short entry
    When the agent calls describe_attributes without names
    Then each attribute has one entry

  @FR-012
  Scenario: A named attribute is described in detail
    When the agent calls describe_attributes for some names
    Then each has its type and whether it applies to documents or to sections
    And each has the numbers of documents with and without it
    And each has its shape and its most frequent values
    And each has the operators allowed

  @FR-007 @FR-012
  Scenario: The example filter works as given
    When the agent calls describe_attributes for some names
    And the agent counts the documents with each example filter
    Then every count is positive

  @FR-001 @FR-012 @FR-017
  Scenario Outline: Figures follow the filter
    When the agent calls <tool> with a filter
    Then the figures cover the matching documents only

    Examples:
      | tool                |
      | describe_attributes |
      | list_values         |

  @FR-017 @FR-019
  Scenario: Every value is returned once
    Given an attribute with more values than one page holds
    When the agent calls list_values and follows the cursor to the end
    Then each value is returned once
    And each value has its number of documents and of chunks

  # Edge case
  @FR-002
  Scenario: A built-in field wins over an attribute of the same name
    Given a document with the front matter title "Alpha" and a section titled "Beta"
    When the agent filters on "title" equal to "Beta"
    Then the document is found
    When the agent filters on "title" equal to "Alpha"
    Then the document is not found
    When the agent filters on "$.title" equal to "Alpha"
    Then the document is found
