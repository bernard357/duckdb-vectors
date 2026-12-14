# Source: issue #141
Feature: A repository indexes its code

  @FR-003
  Scenario: A MATLAB file is indexed with the defaults
    Given a repository folder with a MATLAB file
    When the repository is indexed
    Then the indexed sources include "matlab/analysis.m"

  @FR-004
  Scenario: A JSON file is indexed only when configured
    Given a repository folder with a JSON file
    When the repository is indexed
    Then the indexed sources do not include "data/records.json"
    When the manifest adds ".json" to the text extensions
    And the repository is indexed again
    Then the indexed sources include "data/records.json"

  @FR-007
  Scenario: A gitignored path is never re-included
    Given a repository folder whose .gitignore excludes "generated/"
    And the file "generated/out.py" exists
    And a manifest that includes "generated/out.py"
    When the repository is indexed
    Then the indexed sources do not include "generated/out.py"
