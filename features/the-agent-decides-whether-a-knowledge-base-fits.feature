# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent decides whether a knowledge base fits the question

  @FR-009 @FR-010
  Scenario: The server introduces the knowledge base before any call
    Given a manifest with the title "Engine handbook" and the description "Maintenance of the engines"
    When an agent connects to the server
    Then the server instructions mention "Engine handbook"
    And the server instructions mention "Maintenance of the engines"

  @FR-011
  Scenario: One call describes the knowledge base
    Given an indexed knowledge base with a title and a description
    When the agent calls describe_database
    Then the answer has the title and the description
    And the answer has the numbers of documents and chunks
    And the answer has the time of the last indexing and the state of the indexing job
    And the answer has the folders, the most frequent topics and sample document titles
    And the answer has the embedding model with its dimensions
    And the answer has the attributes placed before and after the text

  @FR-011
  Scenario Outline: The description stays bounded
    Given an indexed knowledge base of <documents> documents
    When the agent calls describe_database
    Then the answer takes less than 1000 tokens
    And the answer does not list every document

    Examples:
      | documents |
      | 20        |
      | 500       |

  @FR-009 @FR-011
  Scenario: A manifest without title falls back to the folder
    Given a manifest without title or description for the pages folder "handbook"
    When the agent calls describe_database
    Then the title is "handbook"
    And the description is empty

  # Edge case
  @FR-011
  Scenario: A knowledge base that was never indexed
    Given a knowledge base that was never indexed
    When the agent calls describe_database
    Then the answer counts 0 documents
    When the agent calls count_documents
    Then the tool says that there is no index yet

  # Edge case
  @FR-011 @FR-018
  Scenario: A database of an earlier release needs a new indexing for its concepts
    Given an indexed knowledge base with a scheme, written by an earlier release
    When the agent calls describe_database
    Then the answer has the numbers of documents and chunks
    When the agent calls list_concepts
    Then the answer says to index the knowledge base again
