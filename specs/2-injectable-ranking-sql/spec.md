# Feature Specification: Injectable Ranking SQL

**Feature Branch**: `2-injectable-ranking-sql`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #2 (primary); release v261019; `documentation/ranking-sql-reference.md`, `documentation/duckdb-workbook.md`

## User Scenarios & Testing

### User Story 1 - Rank by metadata, not only by similarity (Priority: P1)

A knowledge base whose chunks carry dates, tags or document types wants "newest first, then relevance" — expressed as plain SQL over the chunk table, injected into the search, replacing the default fusion without touching the package.

**Why this priority**: It is the feature's whole contract: DuckDB is the engine, so ranking is the user's SQL, not a hard-coded scorer.

**Independent Test**: Pass a ranking SQL that orders by a metadata field; results follow that order while remaining the candidate set of the hybrid search.

**Acceptance Scenarios**:

1. **Given** chunks with `metadata.doc_type`, **When** a search injects SQL weighting `doc_type = 'runbook'` first, **Then** runbook chunks rank above equally-similar others.
2. **Given** the default (no injection), **When** searching, **Then** the standard RRF fusion applies unchanged.

---

### User Story 2 - Compose with the documented reference (Priority: P2)

The reference page gives the default SQL and the columns available (`chunk_id`, `text`, `source`, `title`, `metadata`, embeddings, FTS rank), so a contributor can start from the default and adapt one clause.

**Why this priority**: Without a documented default, injection is guesswork.

**Independent Test**: Copy the default SQL from `ranking-sql-reference`, change one expression, and get the expected re-order.

**Acceptance Scenarios**:

1. **Given** the documented default SQL, **When** used verbatim as the injected ranking, **Then** results equal the built-in ranking.

### Edge Cases

- Malformed SQL surfaces the DuckDB error; the search fails loudly, no silent fallback.
- Ranking SQL references only candidate rows; it cannot widen the result set beyond the hybrid candidates.
- A metadata key absent from a row reads as null, not an error.

## Requirements

### Functional Requirements

- **FR-001**: System MUST accept a caller-supplied SQL expression that ranks the candidate chunks of a search.
- **FR-002**: System MUST expose chunk columns and `metadata` (DuckDB JSON) to the injected SQL.
- **FR-003**: System MUST keep the default fused ranking when no SQL is injected.
- **FR-004**: Documentation MUST publish the default ranking SQL and its columns exactly.

### Key Entities

- **Ranking SQL**: a SELECT over search candidates returning chunk ids in final order.
- **Chunk metadata**: JSON column queryable with DuckDB JSON operators (`$.path`).

## Success Criteria

### Measurable Outcomes

- **SC-001**: A metadata-aware re-ranking needs zero changes to the package, only SQL.
- **SC-002**: The reference page's default SQL replays the shipped ranking byte-for-byte.

## Assumptions

- Candidates come from the hybrid search in `1-core-hybrid-search`; injection changes order, not recall.
- JSONPath tag projection over metadata is specified in `64-tagged-retrieval`.
