# Source: specs/117-questions-and-answers/spec.md
Feature: One file of questions and answers scores any chunking

  @FR-062 @FR-067
  Scenario: The file at the root of the pages is used without a work folder
    Given a copy of "fixtures/tagged" with its questions and answers
    And the work folder is empty
    When duckdb-vectors runs "evaluate-retrieval --split dev"
    Then it exits with status 0
    And the result scores the dev questions of ".questions-and-answers.yaml"
    And the result names the file ".questions-and-answers.yaml"

  @FR-065 @FR-067 @FR-076
  Scenario: Two chunkings are scored on the same questions
    Given a copy of "fixtures/tagged" with its questions and answers
    When evaluate-retrieval runs under two manifests with different chunkings
    Then both results carry the same file digest
    And both results list the same question ids, apart from the unreachable ones each reports

  @FR-065
  Scenario: A chunk that contains a quote counts with its grade
    Given a quote graded 2 on a page
    And a retrieved chunk of that page that contains the quote in other case and spacing
    When the chunk is scored
    Then it counts with grade 2

  @FR-065
  Scenario: A chunk shorter than a quote and inside it counts with its grade
    Given a quote graded 1 on a page
    And a retrieved chunk of that page that is shorter than the quote and lies wholly inside it
    When the chunk is scored
    Then it counts with grade 1

  @FR-065 @FR-066
  Scenario Outline: A chunk that does not hold the quote does not count
    Given a quote graded 2 on a page
    And a retrieved chunk of that page that <relation>
    When the chunk is scored
    Then it does not count

    Examples:
      | relation                                              |
      | overlaps the quote only in part                       |
      | carries the quote only in its projected tags          |
      | carries the quote only in its projected context       |

  @FR-067
  Scenario: A campaign uses the file unless another is given
    Given a copy of "fixtures/tagged" with its questions and answers
    When duckdb-vectors runs "evaluate-campaign --scenarios {scenarios} --split all"
    Then it exits with status 0
    And the campaign records the digest of ".questions-and-answers.yaml"
    When duckdb-vectors runs "evaluate-campaign --scenarios {scenarios} --split all --reference-set {reference}"
    Then it exits with status 0
    And the campaign records the digest of the given reference set

  @FR-079
  Scenario: A version 1 file is still scored by chunk id
    Given a copy of "fixtures/tagged"
    When duckdb-vectors runs "evaluate-retrieval --split all --reference-set {reference}"
    Then it exits with status 0
    And the result names a file of version 1

  @FR-078
  Scenario: The file is never indexed
    Given a copy of "fixtures/tagged" with its questions and answers
    When the folder "{kb}" is indexed
    Then no chunk comes from ".questions-and-answers.yaml"
