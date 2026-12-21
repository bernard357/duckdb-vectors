# Feature Specification: MCP-over-stdio Server

**Feature Branch**: `17-mcp-server`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #17 (primary), #49, #50, #57; releases v261019 … v261103; `documentation/mcp-reference.md`

## User Scenarios & Testing

### User Story 1 - An agent retrieves through two tools (Priority: P1)

`duckdb-vectors mcp` serves retrieval as an MCP server over stdio, exposing exactly two query-only tools: `report` (what is in the index, its shape and state) and `search` (hybrid query returning `chunk_id`, `text`, `source`, `title`, `score` and `metadata`) (#50).

**Why this priority**: This is the agent-facing product; nothing else ships over the wire.

**Independent Test**: Launch the server, call `initialize`, then `search`; the result JSON matches the documented shape in `mcp-reference`.

**Acceptance Scenarios**:

1. **Given** an MCP client at `initialize`, **When** it reads the server framing, **Then** it gets a `description`, an `instructions` block (scope with `report`, ground with `search`; indexed documents never changed; JSON) and the installed package `version` (#50).
2. **Given** each tool's description, **When** an agent chooses between them, **Then** the docstrings state when to call and document every returned field and its origin (#50).

---

### User Story 2 - Zero-setup deployment (Priority: P2)

`duckdb-vectors mcp --index FOLDER` indexes the folder before serving, incrementally, so `uvx duckdb-vectors mcp --index …` needs neither a manual install step nor a pre-built index (#49); `--manifest` takes database, model and tags from the knowledge base's manifest.

**Why this priority**: The editor use case (Kilo/Kiro/OpenCode) launches one command and works.

**Independent Test**: Delete the database; launch with `--index`; first search answers; relaunch is near-instant (incremental).

**Acceptance Scenarios**:

1. **Given** `--index` runs, **When** it logs the index report, **Then** it writes to stderr, keeping stdout clean for the protocol (#49).
2. **Given** an unchanged folder, **When** the server restarts, **Then** startup indexing holds the file only briefly.

---

### User Story 3 - Fast repeated searches (Priority: P3)

One embedder is shared for the server's lifetime (also used by `--index`), loaded under a lock on first search so concurrent first calls load once; each call still opens and closes its own store so sessions share one index (#57).

**Why this priority**: Per-call model reload made every search ~1.25 s; this is the fix that made MCP interactive.

**Independent Test**: On the 5,172-chunk corpus, second-and-later searches measure ~45 ms median.

### Edge Cases

- Two servers on one file interleave safely within `lock_timeout` (`60-write-path-performance`).
- Tools never write to indexed documents; opening can create an empty database file — stated honestly in the instructions (v261102).
- `--index` covers sub-folders; `--no-recursive`, or `recursive: false` in the manifest, restricts it to the folder (#161).

## Requirements

### Functional Requirements

- **FR-001**: System MUST serve `search` and `report` as MCP tools over stdio (#17).
- **FR-002**: Server framing MUST carry description, instructions and package version (#50).
- **FR-003**: `search` MUST return chunk metadata alongside the scored text (#50).
- **FR-004**: `--index` MUST run an incremental index before first serving, report to stderr (#49).
- **FR-005**: The embedder MUST load once per server process, under a lock, and serve every call (#57).

### Key Entities

- **Search tool result**: list of chunk dicts with score; shape fixed in `mcp-reference`.
- **Report tool result**: index state, counts, model, dimension.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Later searches median ~45 ms on the reference index (from ~1.25 s).
- **SC-002**: `uvx` launch with `--index` gives an agent a working knowledge base with no other setup.

## Assumptions

- stdio only; HTTP transport is deliberately out (latency guidance, developer workbook).
- CLI parity: the same hybrid query as `1-core-hybrid-search`; `98-flat-cli-manifest` governs manifest resolution.
