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

  @FR-001
  Scenario: The repository folder is the only indexed folder
    Given a repository folder with a manifest at its root
    When the manifest is loaded
    Then the folder of pages is the repository folder
    And the MCP index tool takes no folder argument

  @FR-002
  Scenario: The repository keeps one database beside its manifest
    Given a repository folder with a manifest at its root
    When the manifest is loaded
    Then the database sits in the repository folder

  @FR-005
  Scenario: A nested gitignore is applied first and silently
    Given a repository folder whose nested .gitignore excludes "generated.txt"
    And the file "sub/generated.txt" exists
    When the repository is indexed
    Then the indexed sources do not include "sub/generated.txt"
    And the skip counts report 1 "gitignored" file

  @FR-011
  Scenario: The report counts every skipped file by reason
    Given a repository folder with one file skipped for each reason
    When the repository is indexed
    Then the skip counts report 1 "gitignored" file
    And the skip counts report 1 "ignored" file
    And the skip counts report 1 "secret" file
    And the skip counts report 1 "too_large" file
    And the skip counts report 1 "binary" file

  @FR-011
  Scenario: The report names every skipped file with its size and reason
    Given a repository folder with one file skipped for each reason
    When the repository is indexed
    Then the skipped files are named with their size and reason
    And the skipped file "big.txt" has reason "too_large"
    And the skipped file "image.txt" has reason "binary"

  @FR-015
  Scenario: A folder of pages still indexes as before
    Given a documentation folder with a Markdown page and a PDF page
    When the repository is indexed
    Then the indexed sources include "page.md"
    And the indexed sources include "page.pdf"
