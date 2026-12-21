# Feature Specification: Core Hybrid Search

**Feature Branch**: `1-core-hybrid-search`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #1 (primary), #10, #48; releases v261019 … v261102; `documentation/duckdb-vectors-guide.md`, `documentation/duckdb-vectors-primitive.md`, `documentation/python-api-reference.md`, `documentation/concepts-workbook.md`, `documentation/duckdb-workbook.md`

## User Scenarios & Testing

### User Story 1 - Search a folder semantically, offline (Priority: P1)

An agent developer points the package at a folder of Markdown, and asks a natural-language question; the answer's evidence comes back ranked, from one local file, with no server and no external vector database.

**Why this priority**: This is the whole product claim — a frugal, embeddable semantic-search building block.

**Independent Test**: `duckdb-vectors index FOLDER && duckdb-vectors search "question"` returns the right pages; or via the SDK, `VectorStore.add_texts(...)` then `query(...)`.

**Acceptance Scenarios**:

1. **Given** an empty database path, **When** a folder is indexed and then queried, **Then** hybrid results come back ranked by fused vector + keyword scores, each with `chunk_id`, `text`, `source`, `title`, `score` and `metadata`.
2. **Given** two chunks where one matches only lexically and the other only semantically, **When** a query mixes both signals, **Then** reciprocal-rank fusion places both ahead of unrelated chunks.

---

### User Story 2 - Re-index cheaply (Priority: P2)

The knowledge base changes one file at a time; re-running the index embeds only the changed chunks and leaves everything else untouched.

**Why this priority**: Reuse by content fingerprint is what makes the loop (index → search → improve tags) fast enough to run constantly.

**Independent Test**: Index twice with no edit; the second run writes nothing. Edit one page; only its chunks are re-embedded.

**Acceptance Scenarios**:

1. **Given** an up-to-date index, **When** the same folder is indexed again, **Then** no rows are written and the report counts zero changes.
2. **Given** a page whose text changed, **When** the folder is re-indexed, **Then** only that page's chunks are re-embedded, matched by etag.

---

### User Story 3 - Configure by environment (Priority: P3)

A deployer sets database path, embedding model and top-k through `DUCKDB_VECTORS_*` environment variables, with no code change.

**Why this priority**: Container and MCP deployments configure through env; the SDK caller uses defaults.

**Independent Test**: Set `DUCKDB_VECTORS_TOP_K=5`; a query returns 5 results.

**Acceptance Scenarios**:

1. **Given** no configuration at all, **When** a store is opened, **Then** defaults apply: `local:minishlab/potion-multilingual-128M` (256-dim), `top_k=20`.

### Edge Cases

- Opening a database that does not exist creates the file. There is no read-only setting (#48); a file that the process may not write is opened read-only, where searches work and a write is refused by name (#161).
- A search or an addition with another embedding model than the one that built the database is refused; indexing with another model of the same width embeds every document again (#161).
- Two processes on one file: the second waits, then raises `DatabaseLockedError` after `lock_timeout` (see `60-write-path-performance`).
- Front matter values that are not JSON (a bare date) are normalized to their JSON form, never a crash (#63, `11-chunking-pipeline`).
- Metadata keys become strings; exotic values fall back to `str()`.

## Requirements

### Functional Requirements

- **FR-001**: System MUST store chunks and vectors in one local DuckDB file (≥2.0), schema ensured on open.
- **FR-002**: System MUST rank results by fusing vector similarity and BM25 keyword scores (RRF), with no approximate index.
- **FR-003**: System MUST fingerprint chunk content (etag) and reuse vectors for unchanged chunks across runs.
- **FR-004**: Users MUST be able to set database, embeddings model, top-k and lock timeout via `DUCKDB_VECTORS_*`.
- **FR-005**: Front matter of Markdown pages MUST be parsed into chunk metadata (#10).
- **FR-006**: System MUST return the same result shape from SDK, CLI and MCP paths.

### Key Entities

- **Chunk**: id (source-derived), text, source path, title, position, metadata (pydantic `Chunk`).
- **SearchResult**: chunk fields plus fused score.
- **Settings**: resolved configuration; precedence flag → environment → manifest → default.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A cold folder indexes and answers a query with no service other than the process itself.
- **SC-002**: An unchanged re-index writes zero rows (~1 s for a 5,172-chunk corpus).
- **SC-003**: Query p50 ~27 ms at the 256-dim default on the reference machine (measured, performance workbook).

## Assumptions

- Corpora are Markdown and PDF files on a local filesystem; other formats enter by transcoding (`69-transcode-skill`).
- Tag-aware retrieval lives in `64-tagged-retrieval`; ranking customization in `2-injectable-ranking-sql`.
- DuckDB 2.x is the tested baseline; files written by 2.x are not readable by 1.x.
