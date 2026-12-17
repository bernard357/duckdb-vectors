# Feature Specification: Fast network ingestion

**Feature Branch**: `151-network-ingestion-speedup` (trunk-based, no branch is created)

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "Ticket #151: indexing a folder on a network file share is slow; reduce network round trips and overlap reads without changing results."

**Ticket**: #151 (synced 2026-12-17)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One pass over the share per index run (Priority: P1)

An operator indexes a documentation folder that lives on an SMB or NFS share. One run currently walks the tree several times and stats each entry repeatedly; a run should query each directory once and read each candidate's first bytes once.

**Why this priority**: Fewer round trips is strictly less network, with no tuning and no risk to results. It is the core of the request.

**Independent Test**: Index a folder while counting directory reads and content opens; each directory is read once and each candidate is sniffed once.

**Acceptance Scenarios**:

1. **Given** a folder on a share, **When** it is indexed, **Then** each directory is listed once and the handled-file list is computed once for the run.
2. **Given** a candidate text file, **When** the walk keeps or rejects it, **Then** its size and first bytes are read at most once.
3. **Given** the same folder, **When** it is indexed, **Then** the report holds the same files, chunks and skips as today for the same content.

---

### User Story 2 - Reads overlap with processing (Priority: P1)

The operator waits while files are fetched one at a time. Reads should overlap with chunking and embedding, within a bounded number of files in flight.

**Why this priority**: Network latency dominates the run, and overlapping is what hides it. The bound keeps it safe on a big tree.

**Independent Test**: Index with one worker and with several; the index is identical and the in-flight count never exceeds the bound.

**Acceptance Scenarios**:

1. **Given** a folder, **When** it is indexed with N workers, **Then** the index is identical to the one-worker run.
2. **Given** a slow read, **When** another file is chunked, **Then** the number of files in flight never exceeds the configured bound.
3. **Given** an unreadable file, **When** the run continues, **Then** it is counted and skipped as today.

---

### User Story 3 - Same results and hooks (Priority: P2)

The operator relies on the existing sources, chunk ids and lifecycle hooks, such as a PDF chunker that loads an engine once. Concurrency must not change them.

**Why this priority**: It is the safety condition of User Story 2; without it the speedup is not acceptable.

**Independent Test**: A test chunker records hook calls and thread names; hooks fire on the main thread, in order.

**Acceptance Scenarios**:

1. **Given** a chunker that is not safe for concurrent use, **When** it is indexed, **Then** its files are processed serially.
2. **Given** any chunker, **When** it is indexed, **Then** the folder and file lifecycle hooks fire once each, in the documented order, on the main thread.
3. **Given** a one-worker run, **When** compared with the current behavior, **Then** the chunk stream is identical.

---

### Edge Cases

- A chunker that shares a run-scoped resource (an OCR engine) falls back to serial unless it declares itself safe.
- A worker raises: the file is logged and counted unreadable, and the run continues.
- A huge file: memory stays bounded by the worker count times the per-file cap.
- `workers=1` reproduces today's sequence.
- A file disappears between listing and reading.
- Windows path semantics and case-insensitive shares.
- A symlinked share root.
- A run where every file is skipped still reports the same skips.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Compute the handled-file list once per run and reuse it for the progress total and the chunking pass.
- **FR-002**: List each directory with one directory read per run, using the attributes it returns.
- **FR-003**: Read a candidate's size and first bytes at most once per run.
- **FR-004**: Overlap metadata and content reads with processing using at most a configured number of files in flight, default 16.
- **FR-005**: Consume file results in listing order, so sources, chunk ids, batch boundaries and folder hooks are unchanged.
- **FR-006**: Fire lifecycle hooks on the main thread.
- **FR-007**: Keep memory bounded by the worker count and the per-file size cap.
- **FR-008**: Fall back to serial processing for a chunker that does not declare itself safe for concurrent use.
- **FR-009**: Produce an index identical to a one-worker run.
- **FR-010**: Keep the report and MCP contract additive; no existing field changes meaning.
- **FR-011**: Add no mandatory runtime dependency.
- **FR-012**: Keep local-disk indexing behavior unchanged.
- **FR-013**: Expose the worker count as a CLI and MCP option.
- **FR-014**: Do not add a file cache or a network performance benchmark in this issue; acceptance is correctness and boundedness, not measured speed.

### Key Entities *(include if feature involves data)*

- **Handled-file list**: the ordered paths one run indexes, computed once.
- **In-flight window**: at most N files being read or chunked ahead of the consumer.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A test counts one directory read per directory and one content open per kept file per purpose on a sample tree.
- **SC-002**: A test shows the handled-file list is computed once per run.
- **SC-003**: Indexes produced with 1, 4 and 16 workers are row-identical.
- **SC-004**: A test shows the in-flight files never exceed the configured worker count.
- **SC-005**: Hooks fire on the main thread, in order, once per folder and file.
- **SC-006**: An unsafe chunker runs serially.
- **SC-007**: The existing suite passes and the local-disk report is unchanged.
- **SC-008**: No cache file is created and no benchmark script is added by this issue.

## Assumptions

- The share has a per-operation latency well above local disk.
- Chunkers can declare whether concurrent `chunk_file` calls are safe; the ones that cannot stay serial.
- The embedder and DuckDB writes remain on the main thread.
- No new dependency: stdlib threads and directory scanning are enough.
- The worker count is a tuning knob, not a guarantee; no performance claim is made in this issue.
- Out of scope: a persistent file cache, network benchmarking, changing chunking or embedding, optimizing local-disk indexing.
