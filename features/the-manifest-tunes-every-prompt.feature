# Source: specs/124-prompts-section/spec.md
Feature: The manifest tunes every prompt

  @FR-114
  Scenario: The reference prompts are read from fixtures in a checkout
    Given a checkout of the repository
    Then every packaged prompt is read from fixtures/prompts

  @FR-116 @FR-117
  Scenario: A question prompt in the manifest drives generate-questions
    Given a copy of the tagged pages
    And the manifest sets generate-local-questions to the reference text in French
    When generate-questions --local 3 runs with the fake model
    Then the model received the reference text in French
    And validation.json logs the prompt "generate-local-questions@" and a hash

  @FR-116 @FR-117
  Scenario: The reference file of a prompt keeps its saved answers
    Given a copy of the tagged pages
    And generate-questions --local 3 has run with the fake model
    And the manifest sets generate-local-questions to its reference file
    When generate-questions --local 3 runs with the fake model
    Then the fake model was called 0 times
    And validation.json logs the prompt "query-local.v2"

  @FR-115
  Scenario Outline: A prompt text without its placeholders is refused
    Given a copy of the tagged pages
    And the manifest sets <key> to "Answer about {nothing}."
    When the manifest is loaded
    Then loading fails with an error that names "prompts.<key>"

    Examples:
      | key                           |
      | generate-local-questions      |
      | generate-contextual-questions |
      | generate-footnote-questions   |
      | judge-passage-relevance       |

  @FR-115
  Scenario: An unknown prompt key lists every key
    Given a copy of the tagged pages
    And the manifest sets generate-chunk-questions to "Answer about {passage}."
    When the manifest is loaded
    Then loading fails with an error that lists every prompt key
