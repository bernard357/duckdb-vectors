# Feature Specification: Agent-Framework Integration Guides

**Feature Branch**: `19-framework-guides`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #19 (primary); releases v261019 … v261130; `documentation/connect-guide.md`, `documentation/langchain-guide.md`, `documentation/langgraph-guide.md`, `documentation/pydantic-ai-guide.md`, `documentation/strands-agent-guide.md`, `documentation/n8n-guide.md`, `documentation/hermes-guide.md`

## User Scenarios & Testing

### User Story 1 - Wire the store into my framework (Priority: P1)

A developer building on LangChain, LangGraph, Pydantic AI, Strands, n8n or Hermes follows a per-framework guide that connects retrieval (SDK or MCP) in the framework's own idiom.

**Why this priority**: Adoption happens where the agent already lives; a generic page converts nobody.

**Independent Test**: Replay any one guide's code blocks top to bottom against a fresh index; retrieval answers inside the framework.

**Acceptance Scenarios**:

1. **Given** the connect guide's SDK-vs-MCP comparison, **When** a reader picks a path, **Then** each framework page continues that path consistently.
2. **Given** a guide at level/time/path metadata, **When** opened from the sidebar, **Then** its difficulty and route are stated under the title (v261130).

---

### User Story 2 - Choose SDK or MCP first (Priority: P2)

The `connect-guide` overview compares the two integration paths (in-process SDK vs MCP server) up front, so a reader selects once, correctly, for every framework page after it.

**Why this priority**: The path choice dominates the wiring; discovered late, it forces a rewrite.

**Independent Test**: Both paths in one page name their latency and deployment trade-offs (developer workbook guidance, #25).

### Edge Cases

- Guides use only public API surface (`98-flat-cli-manifest`, `17-mcp-server`, SDK) — no private imports.
- n8n/Hermes (non-Python) integrate through MCP stdio, documented as such.
- Stale guide code fails the doc link/build checks (`4-documentation-system` guards).

## Requirements

### Functional Requirements

- **FR-001**: The site MUST carry one guide per supported framework (#19).
- **FR-002**: Every guide MUST state SDK or MCP path and match the connect overview's framing.
- **FR-003**: Guides MUST replay against the current release (guard-tested code blocks where procedural).

### Key Entities

- **Framework guide**: task-shaped page (`{framework}-guide.md`).
- **Connect guide**: the shared decision page between SDK and MCP.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A reader with any named framework reaches grounded answers from a local index following one page.

## Assumptions

- Deployable full agents (Docker, Lambda, AgentCore) are examples, not guides (`7-deployable-examples`).
- Tool-specific wiring (OpenCode pooled server, Kiro global skill) is `32-agent-kb-recipes`.
