# Source: issue #139 (no spec folder)
Feature: A code file chunks by function

  @FR-139
  Scenario: A function stays in one chunk
    Given the code file "fixtures/code/invoice.py"
    When the code file is chunked
    Then one chunk holds "def parse_line" and "return {"

  @FR-139
  Scenario: A long function is windowed under the limit
    Given the code file "fixtures/code/invoice.py" with max words 100
    When the code file is chunked
    Then no chunk is longer than 100 words
    And the long function spans several chunks
