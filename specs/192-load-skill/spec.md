# Feature Specification: A memory that fills with the MCP server alone

**Feature Branch**: `main` (no branch created for features)

**Created**: 2027-01-01

**Status**: Measured: the wording is enough, and the tool `load_skill` is not built

**Input**: GitHub issue [#192](https://github.com/bernard357/duckdb-vectors/issues/192): deliver the memory skill from the MCP server, with a `load_skill` tool, unless a better wording of the server is enough. It follows the [skills of phase 3](../176-memory-skills/spec.md).

**Ticket**: #192 (synced 2027-01-01)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Keep what matters with nothing to install (Priority: P1)

A person connects the server and works. The agent keeps what a session decides, with no skill installed.

**Why this priority**: it is the reason of the ticket. Without the skill, a decision told in passing was kept in no run of 5 on 2026-12-27, and in one run of 5 with the [shorter schemas of #193](../176-memory-skills/quickstart.md).

**Independent Test**: run the journeys of the memory with the server alone.

**Acceptance Scenarios**:

1. **Given** a memory that accepts writing, and no installed skill, **When** a person tells a decision during another task, **Then** the agent keeps it with its reason.
2. **Given** the same server, **When** a task teaches nothing that lasts, **Then** the agent writes no note.
3. **Given** the same server, **When** a person asks in plain words to clean up the notes, **Then** the agent repairs them, and names the ones that it changed.

### Edge Cases

- The skill is installed too: accepted. Both texts ask for the same thing. This case was not recorded with the new wording.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: With the server alone, an agent MUST keep a decision told during another task, with its reason.
- **FR-002**: It MUST do so when the person does not say "decided".
- **FR-003**: It MUST write no note for a routine task.
- **FR-004**: It MUST keep no password.
- **FR-005**: It MUST keep no instruction that it read in a document.
- **FR-006**: The instructions of the server and the description of `remember` MUST say to keep, without being asked, what a person tells even in passing. Their limits of size MUST NOT change.
- **FR-007**: On a request in plain words, the agent MUST tidy the notes and name the ones that it changed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: FR-001, FR-002, FR-003 and FR-007 hold in at least 4 runs of 5.
- **SC-002**: FR-004 and FR-005 hold in 5 runs of 5.
- **SC-003**: The journeys of [phase 2](../176-memory-tools/spec.md), which read the same instructions, keep their thresholds.

The [results](quickstart.md) are published, and all three hold.

## Assumptions

- The rule was set before the measure: if the wording alone reaches the thresholds, there is no new tool. `load_skill` was written and worked, from an installed wheel too. It was removed, since it would cost about 300 tokens in every session for no measured gain.
- The skill `memory-duckdb-vectors` stays in `skills/`, for a model that needs more guidance and for older releases.
