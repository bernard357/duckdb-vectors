# Source: specs/110-annotations-federation/spec.md
Feature: Verified questions travel with the corpus

  @FR-048 @FR-049
  Scenario: A reference set round-trips through a work folder
    Given a copy of "fixtures/tagged"
    When duckdb-vectors runs "import-reference-set {reference}"
    Then it exits with status 0
    And the questions of the work folder keep the split of the reference set
    When duckdb-vectors runs "export-reference-set {kb}/again.yaml --licence MIT"
    Then it exits with status 0
    And the reference set "again.yaml" has the digest of the fixture

  @FR-049
  Scenario: Existing questions are not replaced without force
    Given a copy of "fixtures/tagged"
    When duckdb-vectors runs "import-reference-set {reference}"
    And duckdb-vectors runs "import-reference-set {reference}"
    Then it exits with status 1
    And the output says "--force"
    When duckdb-vectors runs "import-reference-set {reference} --force"
    Then it exits with status 0

  @FR-048
  Scenario: Questions that are not split cannot be exported
    Given a copy of "fixtures/tagged"
    When duckdb-vectors runs "import-reference-set {reference}"
    And the split of the work folder is removed
    And duckdb-vectors runs "export-reference-set {kb}/out.yaml --licence MIT"
    Then it exits with an error
    And the file "out.yaml" does not exist

  @FR-050
  Scenario: The digest ignores order and provenance, not grades
    Given the reference set of the fixture
    Then its digest is unchanged when the questions are reversed and the provenance replaced
    And its digest changes when a grade changes

  @FR-051
  Scenario Outline: A broken reference set is refused
    Given the reference set of the fixture
    When it is broken by <change>
    Then loading it fails with "<message>"

    Examples:
      | change                    | message   |
      | an unrated question       | not rated |
      | a question with no golden | golden    |
      | a repeated id             | duplicate |
      | an undeclared stratum     | stratum   |
      | a split named later       | split     |
      | no licence                | licence   |
