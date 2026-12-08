# Source: specs/110-annotations-federation/spec.md
Feature: A collection proposes its own vocabulary

  @FR-036
  Scenario: The topic proposal is read from the pages, the same on every run
    Given a copy of "fixtures/assessment"
    When duckdb-vectors runs "assess-topics"
    Then it exits with status 0
    And the file ".topics.yaml" equals "fixtures/assessment/expected.topics.yaml"
    When the file ".topics.yaml" is removed
    And duckdb-vectors runs "assess-topics"
    Then the file ".topics.yaml" equals "fixtures/assessment/expected.topics.yaml"

  @FR-036
  Scenario: The concept proposal is read from the pages
    Given a copy of "fixtures/assessment"
    When duckdb-vectors runs "assess-skos --name assessment"
    Then it exits with status 0
    And the file ".skos.ttl" equals "fixtures/assessment/expected.skos.ttl"

  @FR-037
  Scenario: The proposal stays within its bound
    Given a copy of "fixtures/assessment"
    When duckdb-vectors runs "assess-topics --max-topics 2"
    Then it exits with status 0
    And the file ".topics.yaml" holds 2 topics
    When duckdb-vectors runs "assess-topics --max-topics 51 --dry-run"
    Then it exits with status 2

  @FR-038
  Scenario: A curated vocabulary is never replaced by accident
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "assess-topics"
    Then the file "pages/.topics.yaml" is unchanged
    When duckdb-vectors runs "assess-topics --force --dry-run"
    Then the file "pages/.topics.yaml" is unchanged
    When duckdb-vectors runs "assess-topics --force"
    Then the file "pages/.topics.yaml" has changed

  @FR-039
  Scenario: The check reports a broken vocabulary
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "assess-topics --check"
    Then it exits with status 0
    When the label "Shipping" of "pages/.topics.yaml" becomes "Invoicing"
    And duckdb-vectors runs "assess-topics --check"
    Then it exits with status 1

  @FR-040
  Scenario: The vocabulary files are neither indexed nor pages
    Given a copy of "fixtures/topics"
    And the vocabulary files of the documentation in "pages"
    When the folder "pages" is indexed
    Then no chunk comes from a vocabulary file
    And the pages of the folder "pages" are "billing.md, shipping.md"
