# Source: specs/108-section-attributes/spec.md
Feature: Attributes are placed before or after the chunk

  @FR-008
  Scenario: The prefix comes before the body and the suffix after it
    Given a chunk "body" with the metadata breadcrumbs "Setup\nRetries" and notes "[^n]: note"
    When it is projected with the prefix "breadcrumbs: $.breadcrumbs" and the suffix "notes: $.notes"
    Then the embedded text is "breadcrumbs: Setup\n  Retries\n\nbody\n\nnotes: [^n]: note"

  @FR-008
  Scenario: An empty block disappears with its blank line
    Given a chunk "body" with the metadata breadcrumbs "Setup\nRetries" and notes "[^n]: note"
    When it is projected with the prefix "missing: $.missing" and the suffix "notes: $.notes"
    Then the embedded text is "body\n\nnotes: [^n]: note"

  @FR-009
  Scenario: A flag wins over the environment and the manifest
    Given a manifest with the suffix "notes: $.notes"
    And the environment sets the suffix fields to "env: $.env"
    When the settings resolve with the suffix flag "flag: $.flag"
    Then the suffix fields are "flag: $.flag"

  @FR-010
  Scenario: The keyword index matches a note token only with bm25
    Given the page "fixtures/markdown/breadcrumbs-notes.md" in a knowledge base
    When annotate derives the section attributes
    And the knowledge base is indexed with the suffix "notes: $.notes" and bm25
    Then a keyword search for "notequasar" returns the section "breadcrumbs-and-notes/operate/retries"
    And the stored text of every chunk is raw
