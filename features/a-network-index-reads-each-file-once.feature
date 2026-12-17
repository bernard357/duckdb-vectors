# Source: specs/151-network-ingestion-speedup/spec.md
Feature: A network index reads each file once

  @FR-001
  Scenario: The folder is listed once per run
    Given a folder of 6 text pages
    When the folder is indexed
    Then the folder was listed once

  @FR-002
  Scenario: Each directory is scanned once
    Given a folder of six text pages in three directories
    When the folder listing is collected
    Then each directory was scanned once

  @FR-003
  Scenario: Each candidate is sniffed once
    Given a folder of 6 text pages
    When the folder is indexed
    Then each candidate was sniffed once

  @FR-004
  Scenario: The files in flight stay bounded
    Given a folder of 8 text pages
    When the folder is chunked with 3 workers
    Then at most 3 files were in flight
    And several files were in flight

  @FR-006
  Scenario: Hooks run on the main thread
    Given a folder of 3 text pages
    When the folder is chunked with 4 workers
    Then every hook ran on the main thread

  @FR-008
  Scenario: An unsafe chunker runs serially
    Given a folder of 5 text pages
    When the folder is chunked with 4 workers by an unsafe chunker
    Then only one file was in flight

  @FR-009
  Scenario: The worker count does not change the chunks
    Given a folder of 5 text pages
    When the folder is chunked with 1 worker and with 4 workers
    Then both runs produced the same chunks
