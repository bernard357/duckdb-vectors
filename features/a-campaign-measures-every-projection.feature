# Source: specs/110-annotations-federation/spec.md
Feature: A campaign measures every projection at once

  @FR-052 @FR-054
  Scenario: Every scenario is scored against one baseline, with one correction
    Given a copy of "fixtures/tagged"
    And the scenarios "title, path, breadcrumbs"
    When the campaign runs
    Then it exits with status 0
    And the campaign counts 3 tests corrected with "holm"
    And the campaign records the digests of the reference set, the manifests and the git state
    And compare-results reads the result files of "title" and "breadcrumbs"

  @FR-053
  Scenario: A scenario that changes the embedder is refused
    Given a copy of "fixtures/tagged"
    And the scenarios "title"
    And a scenario "other" that sets the embeddings to "local:other"
    When the campaign runs
    Then it exits with status 2
    And the output says "embeddings"
    And nothing was indexed

  @FR-054
  Scenario: The vocabulary in use is recorded by digest
    Given a copy of "fixtures/tagged"
    And the vocabulary files of the documentation in "."
    And the scenarios "topics"
    When the campaign runs
    Then it exits with status 0
    And the campaign records the digests of ".skos.ttl, .skos.yaml, .topics.yaml"

  @FR-055
  Scenario: A scenario with no effect is listed like the others
    Given a copy of "fixtures/tagged"
    And the scenarios "title, path"
    When the campaign runs
    Then it exits with status 0
    And the campaign lists "path, title"
