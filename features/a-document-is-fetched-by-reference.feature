# Source: issue #136
Feature: A document is fetched by reference

  @FR-136
  Scenario: A whole document is read by slug
    Given an indexed document on disk
    When the document is fetched by its slug
    Then the text carries every line, numbered
    And the result is not reassembled

  @FR-136
  Scenario: A fragment starts the text at its chunk
    Given an indexed document on disk
    When the document is fetched from its second fragment
    Then the text starts at the second chunk
    And the fragment is reported

  @FR-136
  Scenario: A long document is truncated honestly
    Given an indexed document on disk
    When the document is fetched with a two-line cap
    Then the text carries two lines
    And the result reports a truncation and the next line

  @FR-136
  Scenario: A missing source is reassembled from the index
    Given an indexed document on disk
    When its source file is removed and the document is fetched
    Then the result is marked reassembled
