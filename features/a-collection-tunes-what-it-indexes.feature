# Source: specs/141-repository-as-corpus/spec.md
Feature: A collection tunes what it indexes

  @FR-014
  Scenario: Every indexing key is optional with a default
    Given an empty manifest
    When the indexing settings are resolved
    Then the text extensions claim ".py"
    And the ignore list skips "vendor"
    And the secret list skips ".env"
    And the size cap is 5242880 bytes
    And a maximum file size of 0 disables the cap

  @FR-012
  Scenario: The MCP index tool honors the manifest recursive value
    Given a documentation folder with three pages
    And a manifest that recurses
    When the agent refreshes the index
    Then the indexing job walks the folder recursively
