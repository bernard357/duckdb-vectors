# Source: issue #135
Feature: A fragment addresses a chunk

  @FR-135
  Scenario: A source becomes a readable slug
    Given the source "guides/getting-started.md"
    When its slug is computed
    Then the slug is "guides-getting-started"

  @FR-135
  Scenario: Sources that normalize alike stay distinct
    Given the sources "a b.md" and "a-b.md"
    When their slugs are computed
    Then the two slugs differ
    And each slug starts with "a-b-"

  @FR-135
  Scenario: A fragment round-trips
    Given the fragment "faq-billing#4"
    When the fragment is parsed
    Then the parsed slug is "faq-billing" and the number is 4

