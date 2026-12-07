# Source: specs/109-skos-concepts/spec.md
Feature: A broken scheme does not reach the embeddings

  @FR-033
  Scenario Outline: assess-skos --check lists each finding
    Given the scheme "fixtures/skos/invalid/<file>"
    When assess-skos --check runs
    Then it exits with status 1
    And the output mentions "<finding>"

    Examples:
      | file           | finding                   |
      | cycle.ttl      | cycle                     |
      | no-label.ttl   | no preferred label        |
      | two-labels.ttl | two preferred labels      |

  @FR-033
  Scenario: A clean scheme passes the check
    Given the scheme "fixtures/skos/.skos.ttl"
    When assess-skos --check runs
    Then it exits with status 0

  @FR-034
  Scenario: A scheme that does not parse stops indexing
    Given the knowledge base "fixtures/skos" with the scheme "invalid/syntax.ttl"
    When the knowledge base is indexed
    Then it fails with a message naming "syntax.ttl"

  @FR-033
  Scenario: status reports the scheme
    Given the knowledge base "fixtures/skos"
    When status runs
    Then the status reports 10 concepts and no finding

  @FR-035
  Scenario: A missing extra is named
    Given the Turtle parser is not installed
    When a scheme is loaded
    Then it fails with a message naming the "skos" extra
