# Source: issue #134, the reassembly audit of the chunkers
Feature: Chunks reassemble into the source document

  Scenario: Disjoint windows reassemble a text block
    Given a text block long enough to be windowed
    When it is chunked with overlap 0
    Then the chunks reassemble into the source

  Scenario: Overlapping windows reassemble after de-overlap
    Given a text block long enough to be windowed
    When it is chunked with overlap 4
    Then the chunks de-overlap into the source

  Scenario: The manifest carries the overlap to every chunker
    Given a manifest that sets overlap_words to 10
    Then the chunker spec is "composite:overlap_words=10"
    And the Markdown, PDF and text chunkers read an overlap of 10

  Scenario: Markdown frontmatter stays in the metadata
    Given a Markdown page with frontmatter
    When the page is chunked
    Then no chunk text holds the frontmatter
    And every chunk metadata holds its title
