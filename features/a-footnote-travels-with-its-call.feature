# Source: specs/108-section-attributes/spec.md (supersedes the trailer of specs/103-footnote-chunking)
Feature: A footnote travels with its call

  @FR-003
  Scenario: A called note is written to the notes of its section
    Given the page "fixtures/markdown/footnotes.md"
    When annotate derives the section attributes
    Then the notes of the section "footnote-edge-cases/shared-and-repeated-notes" hold "notealpha"

  @FR-003
  Scenario: A note called from two sections is in the notes of both
    Given the page "fixtures/markdown/footnotes.md"
    When annotate derives the section attributes
    Then 2 sections have notes holding "notealpha"

  @FR-003
  Scenario: A note called twice in one section is listed once
    Given the page "fixtures/markdown/footnotes.md"
    When annotate derives the section attributes
    Then the notes of the section "footnote-edge-cases/shared-and-repeated-notes" hold "notebravo" once

  @FR-003
  Scenario: A note that calls another note brings it along
    Given the page "fixtures/markdown/footnotes.md"
    When annotate derives the section attributes
    Then the notes of the section "footnote-edge-cases/heading-with-a-notehead" hold "notefoxtrot" and "notegolf"

  @FR-003
  Scenario: A call in a heading comes first in the notes of the section
    Given the page "fixtures/markdown/footnotes.md"
    When annotate derives the section attributes
    Then the notes of the section "footnote-edge-cases/heading-with-a-notehead" start with "[^head]: notedelta"

  @FR-004
  Scenario: Missing, unused and code notes add nothing
    Given the page "fixtures/markdown/footnotes.md"
    When annotate derives the section attributes
    Then no notes hold "notecharlie"
    And no notes hold "notehotel"

  @FR-004 @FR-012
  Scenario: Definitions stay where they are written
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked
    Then a chunk still holds "[^shared]: notealpha"
    And a chunk still holds "[^orphan]: notecharlie"
    And no chunk ends with a Notes trailer

  @FR-002 @FR-008
  Scenario: Every window of a section embeds its notes as a suffix
    Given the page "fixtures/markdown/footnotes.md" in a knowledge base
    When annotate derives the section attributes
    And the knowledge base is indexed in windows of 40 words with the suffix "notes: $.notes"
    Then every embedded window of the section "footnote-edge-cases/heading-with-a-notehead" ends with notes holding "notedelta"
