# Source: specs/120-context-prompt/spec.md
Feature: The manifest tunes the context prompt

  @FR-109 @FR-112
  Scenario: Prompt text in the manifest drives the contexts
    Given a copy of the tagged pages
    And the manifest sets generate-section-context to the short prompt text
    When annotate runs with the fake model
    Then the model answered the short prompt
    And the report names the prompt "generate-section-context@" and a hash

  @FR-109
  Scenario: A prompt file beside the manifest is used
    Given a copy of the tagged pages
    And the short prompt is in the file "short.txt" beside the manifest
    And the manifest sets generate-section-context to "short.txt"
    When annotate runs with the fake model
    Then the model answered the short prompt

  @FR-111
  Scenario: An unchanged custom prompt calls no model on the next run
    Given a copy of the tagged pages
    And the manifest sets generate-section-context to the short prompt text
    And annotate has run with the fake model
    When annotate --force runs again with the fake model
    Then the model was called 0 times

  @FR-111 @FR-112
  Scenario: The default prompt pasted in is the default prompt
    Given a copy of the tagged pages, annotated
    And the manifest sets generate-section-context to the default prompt text
    When annotate --force runs again with the fake model
    Then the model was called 0 times
    And the report names the prompt "contextual-header.v1"

  @FR-110
  Scenario Outline: A wrong prompt fails when the manifest loads
    Given a manifest whose prompts section is <section>
    When the manifest is loaded
    Then it fails and names "<key>"
    And the error says "<message>"

    Examples:
      | section                                               | key                              | message                            |
      | generate-section-context: missing.txt                 | prompts.generate-section-context | not found                          |
      | generate-section-context: "Say {chunk}"               | prompts.generate-section-context | {document}                         |
      | generate-section-context: "{chunk} {document}"        | prompts.generate-section-context | before                             |
      | generate-section-context: "{document} {chunk} {page}" | prompts.generate-section-context | unknown placeholders               |
      | generate-page-title: "{document} {chunk}"             | prompts                          | unknown prompt generate-page-title |
