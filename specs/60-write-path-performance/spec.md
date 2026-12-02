# Feature Specification: Write-Path Performance

**Feature Branch**: `60-write-path-performance`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #60 (primary), #56, #59, #61; releases v261102 … v261119; `documentation/performance-workbook.md`

## User Scenarios & Testing

### User Story 1 - Batched writes, transactional (Priority: P1)

`put_vectors` / `add_texts` / `index_folder` write each batch with one `DELETE ... IN` and one `INSERT ... SELECT unnest(...)` per 5,000 rows inside one transaction; a failed batch leaves no partial rows; 50,000 chunks went from 93 s to 19.7 s on an M1, a first index of 5,172 chunks from 17.7 s to 3.6 s (#61).

**Why this priority**: The dominant cost of indexing was per-row SQL; this is the headline win.

**Independent Test**: `scripts/benchmark_indexing.py` reproduces first-index, unchanged re-index and one-file-edit timings with lock-hold duration.

**Acceptance Scenarios**:

1. **Given** a batch that fails midway, **When** the transaction rolls back, **Then** no rows from that batch exist.
2. **Given** a repeated id in one call, **When** written, **Then** its last occurrence wins, as before.

---

### User Story 2 - Lazy, verified keyword index (Priority: P2)

Writes mark the full-text index stale in an `index_state` table; it rebuilds once, at `close()` or at the first keyword search finding it stale, from any process sharing the file; a crash mid-batch that used to hide rows is repaired by the next search (#60).

**Why this priority**: Per-call rebuilds were pure overhead (10–20% of write time) and hid correctness bugs.

**Independent Test**: Kill a writer between rows; the next search returns them (rebuild triggered), with no error.

---

### User Story 3 - Concurrent sessions share one file (Priority: P3)

`VectorStore` connects lazily on first use and retries a lock conflict with short backoff up to `lock_timeout` (`DUCKDB_VECTORS_LOCK_TIMEOUT`, default 10 s) before raising `DatabaseLockedError`; only I/O lock errors retry (#56). Re-indexing an unchanged folder holds the file ~0.02 s, so peers query through it (25/25 vs 0/10 before).

**Why this priority**: Two MCP sessions on one knowledge base is the deployment shape.

**Independent Test**: Two processes query while a third re-indexes; all succeed after the change window.

### Edge Cases

- Databases predating `index_state` count as current; a store with rows but no FTS index builds one on first keyword search.
- `stamped_at` records last write, not last seen.
- The file is released while embedding (model inference happens outside the lock window).

## Requirements

### Functional Requirements

- **FR-001**: Vector writes MUST batch (one DELETE + one INSERT per ≤5,000 rows) in one transaction.
- **FR-002**: The keyword index MUST rebuild lazily and repair staleness detected by concurrent processes.
- **FR-003**: The store MUST retry file-lock conflicts up to `lock_timeout`, then raise `DatabaseLockedError`.
- **FR-004**: An unchanged re-index MUST write nothing and report a `written` count.

### Key Entities

- **index_state table**: the staleness flag living inside the database file.
- **Lock timeout**: bounded, configured retry budget for shared files.

## Success Criteria

### Measurable Outcomes

- **SC-001**: 50k-chunk write path: 93 s → 19.7 s; FTS rebuild costs 0.09 s per 50k chunks.
- **SC-002**: No-op re-index: ~1 s total, ~0.02 s of lock on a 247-file corpus.
- **SC-003**: The performance workbook answers each question with measured figures (p50 to 100k chunks ~105 ms).

## Assumptions

- Benchmarks are scripts + workbook rows, not CI gates (`5-developer-toolchain`).
- Query-side ranking is untouched (`1-core-hybrid-search`, `2-injectable-ranking-sql`).
