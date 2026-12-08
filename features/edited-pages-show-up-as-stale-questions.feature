# Source: specs/117-questions-and-answers/spec.md
Feature: Edited pages show up as stale questions

  @FR-073
  Scenario: A question whose quotes are all found is scored
    Given a copy of "fixtures/tagged" with its questions and answers
    When duckdb-vectors runs "evaluate-retrieval --split all"
    Then it exits with status 0
    And no question is excluded as stale

  @FR-073 @FR-074
  Scenario: A question whose quote left its page is stale
    Given a copy of "fixtures/tagged" with its questions and answers
    And a sentence quoted by a question is edited in its page
    When duckdb-vectors runs "evaluate-retrieval --split all"
    Then it exits with status 0
    And the result lists that question as stale, with the missing quote
    And the result records 1 stale question
    And that question is not scored

  @FR-073 @FR-074
  Scenario: A question whose page is gone is stale
    Given a copy of "fixtures/tagged" with its questions and answers
    And the page quoted by a question is removed
    When duckdb-vectors runs "evaluate-retrieval --split all"
    Then the result lists that question as stale

  @FR-075
  Scenario: The check lists stale questions without scoring
    Given a copy of "fixtures/tagged" with its questions and answers
    When duckdb-vectors runs "check-questions-and-answers"
    Then it exits with status 0
    When a sentence quoted by a question is edited in its page
    And duckdb-vectors runs "check-questions-and-answers"
    Then it exits with status 1
    And the output names that question
    And nothing was indexed

  @FR-076
  Scenario: A question no chunk can match is unreachable
    Given a copy of "fixtures/tagged" with its questions and answers
    And a chunking whose boundary cuts through a quote
    When duckdb-vectors runs "evaluate-retrieval --split all"
    Then the result lists that question as unreachable, with the quote
    And the result records 1 unreachable question
    And that question is not scored

  @FR-074
  Scenario: A split where every question is stale is refused
    Given a copy of "fixtures/tagged" with its questions and answers
    And every page quoted by a dev question is removed
    When duckdb-vectors runs "evaluate-retrieval --split dev"
    Then it exits with an error
    And the output says "stale"
