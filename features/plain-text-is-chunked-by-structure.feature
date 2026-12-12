# Source: specs/126-context-text-jobs/spec.md
Feature: Plain text is chunked by structure

  @FR-006
  Scenario: The composite indexes text beside Markdown and PDF
    Given a mixed folder with a Markdown, a text and a PDF document
    When the mixed folder is indexed
    Then the collected sources are "a.md", "b.txt" and "c.pdf"

  @FR-007 @FR-008
  Scenario: Blocks keep their structure
    Given a text with a heading, a paragraph, a list and a fenced block
    When it is chunked with target 300 and overlap 40
    Then the first chunk merges the heading and the paragraph
    And the list is one chunk
    And the fenced block keeps its inner blank line

  @FR-009
  Scenario: A long block becomes overlapping windows
    Given one text block of 10 words
    When it is chunked with target 5 and overlap 2
    Then it yields 3 windows
    And consecutive windows share 2 words

  @FR-010
  Scenario: The variant carries the options
    When the chunker spec "text:target_words=7,overlap_words=3" is resolved
    Then the text chunker reads 7 words with 3 of overlap
    And the default text chunker reads 300 words with 40 of overlap

  @FR-011
  Scenario: Line endings and bad bytes are tolerated
    Given a CRLF text file and a file with an undecodable byte
    When both files are chunked
    Then the chunks carry no carriage return
    And the bad byte becomes a replacement character

  @FR-012
  Scenario: Empty text yields no chunk
    Given an empty text
    When it is chunked
    Then it yields no chunk

  @FR-013
  Scenario: JSON and HTML stay unclaimed
    When the composite chunker handles "a.json" and "a.html"
    Then it does not claim them
