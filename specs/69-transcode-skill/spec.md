# Feature Specification: transcode-to-markdown Skill

**Feature Branch**: `69-transcode-skill`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #69 (primary); release v261119; `documentation/transcode-to-markdown-procedure.md`

## User Scenarios & Testing

### User Story 1 - Convert office documents for indexing (Priority: P1)

An agent skill converts `.docx`, `.odt`, `.pptx` and `.odp` files to Markdown with markitdown, run through `uvx`, producing output ready to index in the knowledge base.

**Why this priority**: It closes the ingestion gap: PDF indexes natively (`29-pdf-ingestion`), office formats enter through this skill.

**Independent Test**: Point the skill at a `.docx` fixture; the produced Markdown indexes with `duckdb-vectors index` unchanged.

**Acceptance Scenarios**:

1. **Given** a folder of office documents, **When** the skill runs, **Then** each converts to a Markdown sibling ready for indexing, with known limits stated.
2. **Given** a PDF, **When** the skill sees it, **Then** it declines — PDFs are indexed directly, not transcoded.

---

### User Story 2 - The procedure page teaches the boundaries (Priority: P2)

A procedure page lists the conversion limits (layout, images, complex tables) so the operator knows what the Markdown will and won't hold.

**Why this priority**: Silent lossy conversion poisons retrieval; expectations are the feature.

**Independent Test**: Every limit named in the skill appears in the procedure page.

### Edge Cases

- markitdown is invoked via `uvx` — no install in the package's dependency set.
- Files failing conversion are named and skipped, never half-written.
- Output encoding and image handling follow the procedure's stated limits.

## Requirements

### Functional Requirements

- **FR-001**: The repository MUST ship `skills/transcode-to-markdown/SKILL.md`.
- **FR-002**: The skill MUST cover `.docx`, `.odt`, `.pptx`, `.odp` and exclude PDF.
- **FR-003**: The skill MUST run conversions via `uvx` with no new package dependency.
- **FR-004**: Known limits MUST be listed in both skill and procedure page.

### Key Entities

- **Transcoded sibling**: Markdown file beside the source, input to the chunking pipeline.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A documented office folder reaches searchable chunks with one skill call + one index call.

## Assumptions

- The skill guides the agent; conversion quality is markitdown's, bounded by the procedure page.
- Chunking of the output Markdown is `11-chunking-pipeline`; no format-specific handling.
