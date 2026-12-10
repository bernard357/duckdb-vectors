# Source: specs/120-context-prompt/spec.md
Feature: Contexts sit at context
  # TODO edge case: a prompt with no blank line after {document} is sent as one
  # block; covered by the unit tests of blocks_for, not drafted here.

  @FR-106
  Scenario: Markdown sections get their context at context
    Given a copy of the tagged pages
    When annotate runs with the fake model
    Then every section of the sidematter holds a context
    And no section holds retrieval.context

  @FR-106
  Scenario: PDF pages get their context at context
    Given a copy of the tagged PDF files
    When annotate runs with the fake model
    Then every PDF page of the sidematter holds a context

  @FR-107 @FR-108
  Scenario: The check lists a page with a legacy context
    Given a copy of the tagged pages, annotated
    And the contexts of "deploy-runbook.md" sit under retrieval.context
    When annotate --check runs
    Then it exits with status 1
    And the output names "deploy-runbook.md"

  @FR-107
  Scenario: A legacy context moves with no model call
    Given a copy of the tagged pages, annotated
    And the contexts of "deploy-runbook.md" sit under retrieval.context
    And its first section also holds the tag product "x" under retrieval
    When annotate runs with a model that refuses every call
    Then every section of "deploy-runbook.md" holds its former context at context
    And only its first section keeps retrieval, with product "x"
