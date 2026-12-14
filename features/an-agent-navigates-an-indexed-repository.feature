# Source: specs/141-repository-as-corpus/spec.md
Feature: An agent navigates an indexed repository

  @FR-013
  Scenario: The agent lists the files and filters a search by path
    Given an indexed repository with files under "src" and "docs"
    When the agent lists the files
    Then each indexed path is listed with its chunk count
    When the agent searches with a path filter on "src"
    Then every hit is under "src"
