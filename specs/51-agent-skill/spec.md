# Feature Specification: Agent Skill and Output Contract

**Feature Branch**: `51-agent-skill`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #51 (primary); release v261102; `documentation/agents-reference.md`, `documentation/setup-skills-search-procedure.md`

## User Scenarios & Testing

### User Story 1 - An agent self-serves retrieval from a skill (Priority: P1)

`skills/search-duckdb-vectors/SKILL.md` teaches an agent to drive the package directly: index a folder and run hybrid search over `uvx`, or launch `duckdb-vectors mcp` in the agent's process space — with a self-selecting description so the agent recognizes when the skill applies.

**Why this priority**: It turns the package into an agent capability without any server deployment.

**Independent Test**: In a skills-capable agent, ask "index docs/ and find X"; the agent loads the skill and runs the CLI to completion.

**Acceptance Scenarios**:

1. **Given** a fresh agent session with the skill installed, **When** a semantic-search task matches, **Then** the agent calls the documented `uvx` one-liners without human help.
2. **Given** the same task over many sessions, **When** results are returned, **Then** they are parseable JSON per the output contract below.

---

### User Story 2 - One machine-readable output contract (Priority: P2)

The human-readable text branches and `--json` are gone: every verb takes `--output {json,yaml}`, JSON by default; scripts passing `--json` drop it, YAML needs `--output yaml` (v261102, breaking).

**Why this priority**: Structured output is the interface agents and scripts parse; two dialects was the bug.

**Independent Test**: `duckdb-vectors search q --output yaml` parses as YAML; the bare command parses as JSON.

**Acceptance Scenarios**:

1. **Given** `index`, `status`, `search` (the reporting verbs), **When** run with either value, **Then** output matches the documented schema in both dialects.
2. **Given** a legacy script using `--json`, **When** run against this release, **Then** it fails with an invalid-usage exit (2) that names the flag.

### Edge Cases

- Invalid `--output` values are usage errors with exit 2.
- Progress and index reports on stderr (MCP path) never corrupt stdout JSON.
- The skill documents `uvx` cold-start cost so an agent caches its index between questions.

## Requirements

### Functional Requirements

- **FR-001**: System MUST ship `search-duckdb-vectors` as a `SKILL.md` under `skills/` (#51).
- **FR-002**: The skill description MUST be self-selecting for agent routers (#51).
- **FR-003**: All CLI verbs MUST accept `--output json|yaml` with `json` the default.
- **FR-004**: The package MUST offer no non-structured default output.

### Key Entities

- **Skill**: the agent-readable instruction file with trigger description and command recipes.
- **Output contract**: the per-verb JSON/YAML schemas (CLI reference).

## Success Criteria

### Measurable Outcomes

- **SC-001**: A cold agent session completes index + search with zero human steps (procedure page replays it).
- **SC-002**: One output grammar serves scripts, agents and diffs across every verb.

## Assumptions

- Skills stay documentation-shaped (no executable code); MCP serving is `17-mcp-server`.
- The transcode skill (`69-transcode-skill`) follows the same file convention.
