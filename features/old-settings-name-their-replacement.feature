# Source: specs/108-section-attributes/spec.md
Feature: Old settings name their replacement

  @FR-011
  Scenario Outline: A removed manifest key fails with its replacement
    Given a manifest with "<yaml>"
    When the manifest is loaded
    Then loading fails and names "<key>"
    And the error names "<replacement>"

    Examples:
      | yaml                      | key                 | replacement   |
      | tags: {fields: []}        | tags                | prefix.fields |
      | chunking: {footnotes: keep} | chunking.footnotes  | suffix.fields |
      | chunking: {note_words: 9} | chunking.note_words | suffix.fields |

  @FR-011
  Scenario: A removed chunker option fails with its replacement
    When the chunker "markdown:footnotes=attach" is resolved
    Then resolving fails and names "suffix.fields"
