# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent counts and lists documents

  Background:
    Given an indexed knowledge base with these sections:
      | document | section | topics |
      | a.md     | One     | x      |
      | a.md     | Two     | y      |
      | b.md     | One     | x      |
      | b.md     | Two     |        |
      | c.md     | One     |        |

  @FR-001 @FR-003 @FR-014
  Scenario: The agent counts the documents that match
    When the agent counts the documents that have the topic "x"
    Then the answer is 2 documents and 4 chunks

  @FR-003 @FR-015
  Scenario: Different sections of one document match together
    When the agent lists the documents that have the topics "x" and "y"
    Then the documents are "a.md"

  @FR-004
  Scenario: A document with one tagged section is not without topic
    When the agent lists the documents without any topic
    Then the documents are "c.md"

  # From FR-004: the spec has no acceptance item for "ne" and "nin".
  @FR-004
  Scenario: Excluding a value needs the attribute and no section with the value
    When the agent lists the documents whose topic is not "y"
    Then the documents are "b.md"

  @FR-015 @FR-019
  Scenario: Every matching document is returned once
    When the agent lists the documents that have the topic "x", 1 per page
    And the agent follows the cursor to the end
    Then the documents are "a.md" and "b.md", each returned once
    And the total is 2 on each page

  @FR-015
  Scenario: Documents carry the requested attributes
    When the agent lists the documents with the attribute "topics"
    Then "a.md" has the topics "x" and "y"

  # Edge case
  @FR-008
  Scenario: An unknown attribute names the valid ones
    When the agent counts the documents that have the topik "x"
    Then the error names "topik"
    And the error gives the valid attribute "topics"

  # Edge case
  @FR-008
  Scenario: An empty filter is refused
    When the agent counts the documents with an empty filter
    Then the error says to omit the filter

  # Edge case
  @FR-019
  Scenario: A filter that matches nothing is not an error
    When the agent lists the documents that have both the title "One" and the topic "z"
    Then the list is empty and the total is 0

  # Edge case
  @FR-020
  Scenario Outline: A cursor is refused after a change
    Given the agent has the first page of documents and its cursor
    When <change>
    And the agent follows the cursor
    Then the error says to start again

    Examples:
      | change                       |
      | the index changes            |
      | the agent changes the filter |
      | the agent changes the order  |

  # Edge case
  @FR-003
  Scenario: A range must hold inside one section
    Given a document whose sections have the effort 1 and the effort 9
    And a document with one section that has the effort 5
    When the agent lists the documents with an effort greater than 3 and less than 7
    Then only the document with the effort 5 is listed
