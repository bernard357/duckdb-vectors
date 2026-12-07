# Source: specs/108-section-attributes/spec.md
Feature: Breadcrumbs follow the section boundary

  @FR-001 @FR-002
  Scenario Outline: Breadcrumbs stop at the heading that opens the section
    Given the page "fixtures/markdown/breadcrumbs-notes.md"
    When annotate derives the section attributes at depth <depth>
    Then the deepest breadcrumbs have <lines> lines

    Examples:
      | depth | lines |
      | 2     | 2     |
      | 4     | 4     |
      | 5     | 5     |

  @FR-002
  Scenario: A heading with a note call reads as a title
    Given the page "fixtures/markdown/breadcrumbs-notes.md"
    When annotate derives the section attributes at depth 3
    Then a breadcrumb line is "Install the zephyrine agent"

  @FR-005
  Scenario: The front matter owns the breadcrumbs it sets
    Given the page "tests/fixtures/sidematter/breadcrumbs-notes.md" and its sidematter in a knowledge base
    When annotate writes the section attributes
    Then the sidematter holds no breadcrumbs for "owned-breadcrumbs/setup"
    And the chunks of "owned-breadcrumbs/setup" carry the breadcrumbs "Installation guide"

  @FR-006 @FR-007
  Scenario: A second run changes nothing until the depth changes
    Given the page "fixtures/markdown/breadcrumbs-notes.md" in a knowledge base
    When annotate writes the section attributes
    Then a second run changes no file
    And the check reports the page at depth 5
