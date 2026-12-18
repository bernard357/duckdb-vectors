# Source: issue #156 (no spec folder)
Feature: An HTML page chunks by heading

  @FR-156
  Scenario: Headings open sections
    Given the HTML file "fixtures/html/guide.html"
    When the HTML page is chunked
    Then a chunk has the section path "field-guide/installation/optional-backends"
    And a chunk holds "quartz"

  @FR-156
  Scenario: Boilerplate is dropped
    Given the HTML file "fixtures/html/guide.html"
    When the HTML page is chunked
    Then no chunk holds "buy the t-shirt"
    And no chunk holds "Copyright 2026"

  @FR-156
  Scenario: Malformed HTML is recovered
    Given the HTML file "fixtures/html/malformed.html"
    When the HTML page is chunked
    Then a chunk has the section path "broken-page/still-readable"
    And a chunk holds "unclosed tags"

  @FR-156
  Scenario: XHTML is handled
    Given the HTML file "fixtures/html/page.xhtml"
    When the HTML page is chunked
    Then a chunk has the section path "xhtml-sample/well-formed"
    And no chunk holds "xml version"
