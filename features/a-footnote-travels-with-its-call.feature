# Source: specs/103-footnote-chunking/spec.md
Feature: A footnote travels with its call

  @FR-001 @FR-002
  Scenario: A called note is appended to the chunk of its call
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach"
    Then the chunk that calls "[^shared]" ends with a "Notes:" trailer holding "notealpha"

  @FR-002
  Scenario: A note called from two sections is in both chunks
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach"
    Then 2 chunks hold "notealpha"

  @FR-002
  Scenario: A note called twice in one chunk is in the trailer once
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach"
    Then the chunk that calls "[^twice]" holds "notebravo" once

  @FR-003
  Scenario: A note that calls another note brings it along
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach"
    Then the chunk that calls "[^outer]" holds "notefoxtrot" and "notegolf"

  @FR-003
  Scenario: A call in a heading adds its note to every chunk of the section
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach" and 40 words per chunk
    Then every chunk of the section "Heading with a note[^head]" holds "notedelta"

  @FR-001
  Scenario: A section made only of definitions produces no chunk
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach"
    Then no chunk has the title "Notes"

  @FR-004
  Scenario: Missing, unused and code notes are left as written
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach"
    Then a chunk still holds "[^ghost]"
    And a chunk still holds "[^orphan]: notecharlie"
    And no chunk has a trailer holding "notehotel"

  @FR-005
  Scenario: A long note is cut to the word limit
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "attach" and notes of 5 words
    Then the trailer line of "[^long]" has 5 words of note

  @FR-006
  Scenario: Keep leaves the notes where they are written
    Given the page "fixtures/markdown/footnotes.md"
    When the page is chunked with footnotes "keep"
    Then every definition stays in the chunks and no chunk has a Notes trailer
