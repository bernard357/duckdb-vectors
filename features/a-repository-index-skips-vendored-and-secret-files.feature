# Source: issue #141
Feature: A repository index skips vendored and secret files

  @FR-006
  Scenario: Vendored files are skipped by the default ignore list
    Given a repository folder with a vendored file
    When the repository is indexed
    Then the indexed sources do not include "vendor/lib/foo.js"
    And the skip counts report 1 "ignored" file

  @FR-008
  Scenario: A secret is never indexed
    Given a repository folder with a secret file
    And a manifest that includes the secret file
    When the repository is indexed
    Then the indexed sources do not include "credentials.txt"
    And the skip counts report 1 "secret" file

  @FR-009 @FR-010
  Scenario: An oversized file and a binary file are skipped
    Given a repository folder with an oversized file and a binary file
    When the repository is indexed
    Then the skip counts report 1 "too_large" file
    And the skip counts report 1 "binary" file
