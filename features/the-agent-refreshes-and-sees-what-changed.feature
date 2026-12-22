# Source: specs/170-mcp-data-surface/spec.md
Feature: The agent refreshes the index and sees what changed

  @FR-011 @FR-023
  Scenario: The job is followed in the description
    Given a folder of 2 documents
    When the server starts with the folder as its pages
    And the agent calls index
    Then index returns the indexing job "running"
    And describe_database shows the progress of the job
    When indexing has ended
    Then describe_database shows the result of the job

  @FR-002 @FR-024
  Scenario: Only the changed document was indexed again
    Given a folder of 2 documents that is indexed
    When one document is changed
    And the agent calls index
    And indexing has ended
    And the agent lists the documents indexed since the start of the job
    Then only the changed document is listed

  @FR-025
  Scenario Outline: An answer during a job may be incomplete
    Given a folder of 2 documents whose indexing is held after the first
    When the server starts with --index
    And the first document is indexed
    And the agent calls <tool>
    Then the answer says that it may be incomplete

    Examples:
      | tool                |
      | describe_database   |
      | describe_attributes |
      | describe_documents  |
      | count_documents     |
      | list_documents      |
      | list_chunks         |
      | list_values         |
      | list_concepts       |
      | search              |
      | read_document       |
