# Source: specs/110-annotations-federation/spec.md
Feature: Sections carry the topics of the collection

  @FR-041
  Scenario: A section gets the label of the topic its alias names
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "annotate"
    Then the section "shipping-an-order/send-a-return-label" of "pages/shipping.md" has the topics "Shipping, Returns"

  @FR-042
  Scenario: A page that names its topics keeps them
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "annotate"
    Then no section of "pages/billing.md" has topics
    And every chunk of "pages/billing.md" has the topics "Invoicing"

  @FR-043
  Scenario: The projection puts the topics before each chunk
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "annotate"
    Then the chunks of "pages" projected with "topics: $.topics[*]" read as "fixtures/topics/expected.txt"

  @FR-044
  Scenario: A changed label makes the topics stale
    Given a copy of "fixtures/topics"
    When duckdb-vectors runs "annotate"
    And duckdb-vectors runs "annotate --check"
    Then it exits with status 0
    When the label "Shipping" of "pages/.topics.yaml" becomes "Freight"
    And duckdb-vectors runs "annotate --check"
    Then it exits with status 1
    And the output says "shipping.md"
