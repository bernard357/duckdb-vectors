# Source: specs/126-context-text-jobs/spec.md
Feature: An indexing job survives a restart

  @FR-014
  Scenario: A finished run is persisted
    Given a job folder of 2 documents
    When the server indexes the job folder in the foreground
    Then describe_database shows the last job "succeeded"

  @FR-015
  Scenario: A stale running record is interrupted
    Given a running job record left by a dead process
    When the job server starts
    Then describe_database shows the last job "interrupted"
    And describe_database shows the indexing state "idle"

  @FR-016
  Scenario: A running job can be cancelled
    Given a job folder of 2 documents whose indexing is held after the first
    When the job server starts with --index
    And the agent calls index with cancel
    And indexing is released
    Then describe_database shows the last job "cancelled"
    And a later index completes the folder

  @FR-017
  Scenario: An active job is not settled
    Given a job folder of 2 documents whose indexing is held after the first
    When the job server starts with --index
    And describe_database is called while indexing
    Then describe_database shows the last job "running"

  @FR-018
  Scenario: A corrupt record is reported
    Given a corrupt job record
    When the job server starts
    Then describe_database shows the last job "interrupted"
    And describe_database shows the last job error

  @FR-019
  Scenario: The indexing state stays compatible
    Given a job folder of 2 documents
    When the server indexes the job folder in the foreground
    Then describe_database shows the indexing state "idle"
    And describe_database shows the last job "succeeded"

  @FR-020
  Scenario: An unchanged re-index writes no chunk
    Given a job folder already indexed
    When the job folder is indexed again
    Then the report writes no chunk
