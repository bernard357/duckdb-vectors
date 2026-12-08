# Source: specs/116-pdf-repeated-lines/spec.md
Feature: Repeated page lines are left out

  @FR-080
  Scenario: A footer with a page number is dropped from every page
    Given 6 pages that end with "Acme notice - page N"
    When the pages are read
    Then no page holds "Acme notice"

  @FR-080
  Scenario: Odd and even headers are both dropped
    Given 8 pages headed "Chapter one" on odd pages and "The book title" on even pages
    When the pages are read
    Then no page holds "Chapter one"
    And no page holds "The book title"

  @FR-081
  Scenario: A short document is left as it is
    Given 3 pages headed "Same header"
    When the pages are read
    Then the pages are unchanged

  @FR-081
  Scenario: A title on one page is kept
    Given 6 pages that end with "Acme notice - page N"
    And the first page is headed "The real title"
    When the pages are read
    Then the first page holds "The real title"

  @FR-080 @FR-082
  Scenario: The footer of a real document is not indexed
    Given the PDF "fixtures/pdf/20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
    When it is indexed with no option
    Then 0 chunks hold "v1.0 - www.itrevolution.com"
    And annotate reads the pages that index reads

  @FR-083
  Scenario Outline: A flag wins over the environment, which wins over the manifest
    Given the PDF "fixtures/pdf/20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
    And the manifest sets drop_repeated_lines to "<manifest>"
    And the environment sets DUCKDB_VECTORS_DROP_REPEATED_LINES to "<variable>"
    When it is indexed with "<flag>"
    Then <chunks> chunks hold "v1.0 - www.itrevolution.com"

    Examples:
      | manifest | variable | flag                    | chunks |
      | true     |          |                         | 0      |
      | false    |          |                         | 22     |
      | true     | false    |                         | 22     |
      | false    | true     |                         | 0      |
      | true     | false    | --drop-repeated-lines   | 0      |
      | true     |          | --keep-repeated-lines   | 22     |

  @FR-083
  Scenario: A wrong variable fails with its name
    Given the environment sets DUCKDB_VECTORS_DROP_REPEATED_LINES to "sometimes"
    When the setting is resolved
    Then it fails and names "DUCKDB_VECTORS_DROP_REPEATED_LINES"

  @FR-084
  Scenario: The composite gives each option to its chunker
    When the chunker spec "composite:max_depth=5,drop_repeated_lines=false" is resolved
    Then the pdf chunker keeps the repeated lines
    And the markdown chunker opens sections down to level 5
