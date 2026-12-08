# Source: specs/110-annotations-federation/spec.md
Feature: A benchmark repeats the campaign over a matrix

  @FR-061
  Scenario: One campaign per model, one table, nothing on a dry run
    Given a copy of "fixtures/tagged"
    When the annotation benchmark runs with "--methods title --placements prefix --bm25 on --models local:hashing --models hashing --dry-run"
    Then it exits with status 0
    And nothing was written in the results
    When the annotation benchmark runs with "--methods title --placements prefix --bm25 on --models local:hashing --models hashing"
    Then it exits with status 0
    And the output says "| local:hashing | title-prefix |"
    And the output says "| hashing | title-prefix |"
    And the results hold 2 campaigns
