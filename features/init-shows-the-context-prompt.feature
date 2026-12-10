# Source: specs/120-context-prompt/spec.md
Feature: init shows the context prompt

  @FR-113
  Scenario: A new manifest holds the full default prompt
    Given an empty folder
    When init runs
    Then the manifest has an active prompts section
    And its generate-section-context is the full default prompt
    And annotate would name the prompt "contextual-header.v1"

  @FR-113
  Scenario Outline: init proposes the context key for new and legacy sidematter
    Given a page whose sidematter holds a context under <key>
    When init runs
    Then the manifest proposes "context: $.context"

    Examples:
      | key               |
      | context           |
      | retrieval.context |
