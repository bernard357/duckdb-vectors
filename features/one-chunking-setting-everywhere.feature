# Source: specs/103-footnote-chunking/spec.md
Feature: One chunking setting everywhere

  @FR-007
  Scenario: The manifest accepts a chunking section
    Given a manifest with footnotes "attach" and note_words 30
    When the manifest is loaded
    Then the chunker spec is "composite:note_words=30"

  @FR-007
  Scenario: An unknown chunking key fails with its path
    Given a manifest with the chunking key "colour" set to "blue"
    When the manifest is loaded
    Then loading fails and names "chunking.colour"

  @FR-007
  Scenario: The chunking section sets the heading depth
    Given a manifest with the chunking key "max_depth" set to "5"
    When the manifest is loaded
    Then the chunker spec is "composite:max_depth=5"

  @FR-007
  Scenario: A heading depth out of range fails with its path
    Given a manifest with the chunking key "max_depth" set to "7"
    When the manifest is loaded
    Then loading fails and names "chunking.max_depth"

  @FR-008
  Scenario: Annotate sees the sections of the index
    Given the page "fixtures/markdown/footnotes.md"
    When the sections are listed with footnotes "attach"
    Then no section has the path "footnote-edge-cases/notes"
