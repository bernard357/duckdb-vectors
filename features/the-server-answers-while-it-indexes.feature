# Source: issue #112
Feature: The server answers while it indexes

  Scenario: The client gets the tools before indexing ends
    Given a folder of 3 documents whose indexing is held after the first
    When the server starts with --index
    Then the client lists the tools "search" and "describe_database"
    And describe_database shows the indexing job "running"
    When indexing is released
    Then describe_database shows the indexing job "idle"
    And describe_database counts 3 files done out of 3

  Scenario: A search during indexing says the index is being built
    Given a folder of 3 documents whose indexing is held after the first
    When the server starts with --index
    And the first document is indexed
    Then a search for "quick brown fox" finds "a.md"
    And the search says the index is being built

  Scenario: A failed indexing job leaves the server up
    Given a folder of 3 documents whose indexing fails after the first
    When the server starts with --index
    Then describe_database shows the indexing job "failed" with "the model went away"
    And a search for "quick brown fox" finds "a.md"

  Scenario: Foreground indexing completes before the server answers
    Given a folder of 3 documents
    When the server starts with --index --foreground
    Then describe_database shows the indexing job "idle"
    And describe_database counts 3 files done out of 3
