# Source: specs/117-questions-and-answers/spec.md
Feature: Existing judged questions become quotes

  @FR-063 @FR-068
  Scenario: A version 1 reference set is converted
    Given a copy of "fixtures/tagged"
    When the conversion script runs "--manifest {manifest} --from {reference}"
    Then it exits with status 0
    And ".questions-and-answers.yaml" holds every valid question with its answer, stratum, source, split and validity
    And ".questions-and-answers.yaml" holds one quote per golden passage

  @FR-068
  Scenario: A work folder converts like its exported reference set
    Given a copy of "fixtures/tagged"
    When duckdb-vectors runs "import-reference-set {reference}"
    And the conversion script runs "--manifest {manifest} --licence MIT --to {kb}/from-work.yaml"
    And the conversion script runs "--manifest {manifest} --from {reference} --to {kb}/from-file.yaml"
    Then the files "from-work.yaml" and "from-file.yaml" have the same questions and quotes

  @FR-069
  Scenario: A quote is the run of sentences closest to the answer
    Given a graded chunk and a reference answer
    When the chunk becomes a quote
    Then the quote is the run of at most two consecutive sentences that shares the most words with the answer
    And the quote is taken from the page text, not from projected tags or context

  @FR-069 @FR-070
  Scenario: A chunk with no word of the answer keeps its first sentences
    Given a graded chunk with no sentence sharing a word with the answer
    When the chunk becomes a quote
    Then the quote is the first sentences of the chunk
    And the conversion summary lists the quote for review

  @FR-071
  Scenario: The conversion is deterministic
    Given a copy of "fixtures/tagged"
    When the conversion script runs "--manifest {manifest} --from {reference} --to {kb}/first.yaml"
    And the conversion script runs "--manifest {manifest} --from {reference} --to {kb}/second.yaml"
    Then the files "first.yaml" and "second.yaml" are identical

  @FR-072
  Scenario: An existing file is not replaced without force
    Given a copy of "fixtures/tagged" with its questions and answers
    When the conversion script runs "--manifest {manifest} --from {reference}"
    Then it exits with status 1
    And the output says "--force"
    And the file ".questions-and-answers.yaml" is unchanged
