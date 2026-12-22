# Source: issue #113
Feature: The agent refreshes the index

  Scenario: Documents added to the folder are found after a refresh
    Given a folder of 2 documents
    When the server starts with --index
    And indexing has ended
    And a document about "zebra crossing" is added to the folder as "c.md"
    And the agent calls index
    Then index returns the indexing job "running"
    And report shows the indexing job "idle"
    And report counts 3 files done out of 3
    And a search for "zebra crossing" finds "c.md"

  Scenario: A call while a job runs returns the running job
    Given a folder of 2 documents whose indexing is held after the first
    When the server starts with --index
    And the agent calls index
    Then index returns the job that report shows
    When indexing is released
    Then report shows the indexing job "idle"
    And the folder was indexed once

  Scenario: A search-only server has no index tool
    When the server starts with no folder
    Then the client lists only the tools "search", "describe_database", "count_documents", "list_documents", "describe_attributes", "list_values", "describe_documents", "list_chunks", "read_document", "list_concepts", "report", "schema", "stat", "find", "get", "count", "documents", "clusters", "vocabulary" and "cluster"

  Scenario: The pages of a manifest give the tool without indexing at start-up
    Given a folder of 2 documents
    When the server starts with the folder as its pages
    Then the client lists only the tools "search", "describe_database", "count_documents", "list_documents", "describe_attributes", "list_values", "describe_documents", "list_chunks", "read_document", "list_concepts", "report", "schema", "stat", "find", "get", "count", "documents", "clusters", "vocabulary", "cluster" and "index"
    And report shows no indexing job
    When the agent calls index
    Then report shows the indexing job "idle"
    And report counts 2 files done out of 2

  Scenario: The index tool takes no path
    Given a folder of 2 documents
    When the server starts with --index
    Then the index tool accepts no path argument
