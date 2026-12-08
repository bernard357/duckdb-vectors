# Source: specs/110-annotations-federation/spec.md
Feature: Free annotations need no model

  @FR-045
  Scenario: Without a model, annotate writes what needs none
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "annotate"
    Then it exits with status 0
    And the output says "section contexts skipped"
    And the section "shipping-an-order/choose-a-carrier" of "pages/shipping.md" has breadcrumbs
    And no section of "pages/shipping.md" has a context

  @FR-046
  Scenario: No context skips the model that is configured
    Given a copy of "fixtures/topics"
    And the manifest sets the model "fake"
    When duckdb-vectors runs "annotate --no-context"
    Then it exits with status 0
    And no section of "pages/shipping.md" has a context
    When duckdb-vectors runs "annotate --no-context --model fake"
    Then it exits with status 2
    And the output says "--no-context"

  @FR-047
  Scenario: The check expects a crc only when contexts are in use
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "annotate"
    And duckdb-vectors runs "annotate --check"
    Then it exits with status 0
    When the manifest sets the model "fake"
    And duckdb-vectors runs "annotate --check"
    Then it exits with status 1
