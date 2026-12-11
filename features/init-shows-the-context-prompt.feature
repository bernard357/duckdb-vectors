# Source: specs/120-context-prompt/spec.md
# Source: specs/124-prompts-section/spec.md
Feature: init shows the context prompt

  @FR-118
  Scenario: A new manifest names every prompt, commented out
    Given an empty folder
    When init runs
    Then the manifest names each prompt key with its reference file, commented out
    And annotate would name the prompt "contextual-header.v1"

  @FR-118
  Scenario: An uncommented prompt line runs the packaged prompt
    Given an empty folder
    When init runs
    And the generate-section-context line is uncommented
    Then annotate would name the prompt "contextual-header.v1"

  @FR-113
  Scenario Outline: init proposes the context key for new and legacy sidematter
    Given a page whose sidematter holds a context under <key>
    When init runs
    Then the manifest proposes "context: $.context"

    Examples:
      | key               |
      | context           |
      | retrieval.context |
