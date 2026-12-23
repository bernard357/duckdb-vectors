# Source: specs/170-knowledge-loop/spec.md
Feature: The owner controls what agents write

  @FR-020
  Scenario: Writing is off by default
    Given a manifest that does not mention the permission
    When an agent connects
    Then the tools that write files are absent
    And grouping still works

  @FR-020 @FR-024
  Scenario: Writing is allowed by the owner
    Given a manifest with the permission
    When an agent connects
    Then the tools that write files are present
    And they declare that they write

  @FR-022
  Scenario Outline: A target out of reach
    Given a manifest with the permission
    When the agent assigns a label to <target>
    Then the target is refused
    And no file changes

    Examples:
      | target                      |
      | a path outside the folder   |
      | a document that is no file  |

  @FR-021 @FR-023
  Scenario: A failure in the middle of an assignment
    Given a manifest with the permission
    And a document whose sidematter cannot be read
    When the agent assigns a label to this document and to another
    Then the answer says which one changed and which one did not
    And the file that cannot be read is unchanged

  @FR-023
  Scenario: An edit made since the preview
    Given a manifest with the permission
    And a preview of an assignment
    When a person edits a sidematter file
    And the agent assigns the label
    Then the edit is kept
