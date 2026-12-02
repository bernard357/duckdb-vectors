# Feature Specification: Knowledge-Base Setup Recipes

**Feature Branch**: `32-agent-kb-recipes`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #32 (primary), #45, #55, #58, #77; releases v261024 … v261130; `documentation/setup-kilo-code-knowledge-base-procedure.md`, `documentation/setup-kiro-knowledge-base-procedure.md`, `documentation/setup-opencode-knowledge-base-procedure.md`, `documentation/setup-rag-procedure.md`, `documentation/setup-llm-wiki-to-rag-procedure.md`

## User Scenarios & Testing

### User Story 1 - A local knowledge base in my editor, today (Priority: P1)

One procedure per tool: Kilo Code (VS Code) over stdio MCP (#32), Kiro with a user-level `mcp.json` entry plus a global skill shared by every workspace (#55), OpenCode through `mcp.servers` in the global config with one pooled server for all open directories (#77) — each launched as `uvx duckdb-vectors mcp --index …`, zero install, zero pre-built index.

**Why this priority**: The editor session is where retrieval pays back daily; these pages are the front door of adoption.

**Independent Test**: Replay any procedure in a clean environment; the tool's agent answers a question from the folder.

**Acceptance Scenarios**:

1. **Given** the Kiro procedure, **When** followed, **Then** every Kiro IDE and CLI workspace sees one shared index.
2. **Given** the OpenCode procedure, **When** two directories are open, **Then** one pooled MCP server answers both.

---

### User Story 2 - The surface says these exist (Priority: P2)

Each recipe is surfaced as a use case on the README and the docs home, kept in step as new ones land (#45 Kilo, #58 Kiro).

**Why this priority**: An undiscovered procedure is an unused one.

**Independent Test**: Every `setup-*-knowledge-base-procedure` page appears in the home "four ways in" and the sidebar group.

---

### User Story 3 - From raw corpus to answer, general path (Priority: P3)

The general `setup-rag` and `setup-llm-wiki-to-rag` procedures carry the same loop for tools without a dedicated page: transcode where needed, index, connect, ask.

**Why this priority**: Covers the long tail without a bespoke page per tool.

### Edge Cases

- Procedures use `uvx`, never assume a repo clone of duckdb-vectors itself.
- MCP stdio servers are per-config-entry; the pooled OpenCode server is documented as the exception.
- Windows/macOS config locations are named exactly per tool (paths drift faster than prose).

## Requirements

### Functional Requirements

- **FR-001**: The site MUST maintain one setup procedure per supported agent tool (#32, #55, #77).
- **FR-002**: Procedures MUST launch through `uvx duckdb-vectors mcp --index` (zero-setup contract, `17-mcp-server`).
- **FR-003**: Each procedure MUST state scope: per-project, per-user or global.
- **FR-004**: New recipes MUST appear on the home page's use-case list (#45, #58 pattern).

### Key Entities

- **Recipe**: task page `{tool}-knowledge-base-procedure.md`.
- **Pooled server**: one MCP process shared across OpenCode directories.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A named editor goes from no knowledge base to grounded answers in one documented page.

## Assumptions

- Framework code integration is `19-framework-guides`; the skill route is `51-agent-skill`.
- Retrieval tuning after setup follows the troubleshooting ladder (`64-tagged-retrieval`).
