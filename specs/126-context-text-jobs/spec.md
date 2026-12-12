# Feature Specification: Citation Context, Text Ingestion and Persistent Indexing Jobs

**Feature Branch**: `126-context-text-jobs`

**Created**: 2026-12-12

**Status**: Implemented (retroactive)

**Input**: User description: "Context/citation formatter, a new text chunker, and persistence of indexing job state (issue #126)."

## User Scenarios & Testing

### User Story 1 - Cite retrieved passages in a prompt (Priority: P1)

An agent searches a knowledge base and needs to hand the passages to a model in a numbered block where every passage can be cited back to the chunk it came from. Today the search result is a JSON array and every client rebuilds that block itself.

**Why this priority**: It is the smallest change with immediate user value: any MCP client gets prompt-ready, traceable context without a second tool.

**Independent Test**: Search an indexed folder for any query, format the hits, and check that each passage is numbered, carries its chunk id and source, and that the objective names the citation grammar. The default JSON output must not change.

**Acceptance Scenarios**:

1. **Given** a search returns two hits, **When** the hits are formatted as context, **Then** the first passage is numbered 1 and the second 2, in ranked order. [FR-001]
2. **Given** a hit with a chunk id, a source and a title, **When** it is formatted, **Then** its entry shows the id, the file and the title in one header line, with the text below, and a source containing a quote or a newline cannot break the citation. [FR-002]
3. **Given** a non-empty result set, **When** the block is formatted with the instruction, **Then** an objective explains the `[(<seqNo>)](citation#<chunk_id> '<source>')` marker with one concrete example taken from the first hit. [FR-003]
4. **Given** no hits, **When** they are formatted, **Then** the block is empty. [FR-004]
5. **Given** the MCP `search` tool, **When** it is called without `format` or with `format="json"`, **Then** its output is the unchanged JSON array; with `format="context"` it returns the numbered block. [FR-005]

---

### User Story 2 - Index plain text and CSV files (Priority: P2)

A folder of documents mixes Markdown, PDF, plain text and CSV. Today the composite chunker only claims Markdown and PDF, so text files are silently skipped.

**Why this priority**: It completes the "index a folder" promise for the most common remaining formats, and the plain-text path is also the base for any future format that extracts text.

**Independent Test**: Index one folder holding a `.md`, a `.txt`, a `.csv` and a `.pdf`; all four appear in the sources, and the text file is split on its structural blocks rather than into fixed slices.

**Acceptance Scenarios**:

1. **Given** a folder with a Markdown, a plain-text and a PDF file, **When** it is indexed with the composite chunker, **Then** the text file yields chunks and the Markdown and PDF files keep their own chunk ids. [FR-006]
2. **Given** a text file with a heading, a paragraph, a list and a fenced code block, **When** it is chunked, **Then** the heading is merged with the paragraph, and the list and the fenced block stay whole, including a blank line inside the fence. [FR-007, FR-008]
3. **Given** a text file with one block longer than the target, **When** it is chunked with a target and an overlap, **Then** the block becomes several windows and consecutive windows share the requested overlap. [FR-009]
4. **Given** the spec `text:target_words=200,overlap_words=20`, **When** it is resolved, **Then** the chunker reads both options, and the defaults stay 300 and 40. [FR-010]
5. **Given** a CRLF text file and a file with an undecodable byte, **When** they are chunked, **Then** line endings are normalized and the bad byte is replaced rather than raising. [FR-011]
6. **Given** an empty or whitespace-only file, **When** it is chunked, **Then** it yields no chunk. [FR-012]
7. **Given** the composite default, **When** a `.json` or `.html` file is walked, **Then** it is not claimed, because knowledge-base folders hold JSON state files and HTML has no parser yet. [FR-013]

---

### User Story 3 - Keep and stop an indexing job (Priority: P3)

An indexing run happens in the background of a desktop app. If the app restarts, the user loses the progress and the outcome, and there is no supported way to stop a long run.

**Why this priority**: It makes the background indexing experience honest across restarts and gives the operator control, but it depends on the first two stories for useful content.

**Independent Test**: Start a background index, restart the server on the same database, and read the previous job's status from `report`. Start another, cancel it, and check that written batches survive and a later run completes.

**Acceptance Scenarios**:

1. **Given** a completed indexing run, **When** `report` is called, **Then** `indexing.last_job` shows `succeeded` with the folder, counters and timestamps of the run. [FR-014]
2. **Given** a server restarted after a run was left `running`, **When** `report` opens the database, **Then** the record is shown as `interrupted` with an explanatory error, and `indexing.state` is still `idle`. [FR-015]
3. **Given** a running background index, **When** the agent calls `index` with `cancel=true` and the current batch ends, **Then** the run stops, the record is `cancelled`, the chunks written so far stay, and a later `index` completes the folder. [FR-016]
4. **Given** a running index, **When** `report` is called, **Then** `last_job` stays `running` and is not settled as interrupted. [FR-017]
5. **Given** a job record that is not valid JSON or has an unknown version, **When** it is read, **Then** it is reported as `interrupted` with an error and the tool does not crash. [FR-018]
6. **Given** the MCP `report` tool, **When** it is called, **Then** `indexing.state` keeps its `idle` / `running` / `failed` values and `last_job` is an additive field. [FR-019]
7. **Given** an unchanged folder, **When** it is re-indexed, **Then** no chunk row changes and the job record is the only write. [FR-020]

---

### Edge Cases

- Formatter: empty results; empty title; a quote, backslash, pipe or newline in a source or title; very long text; non-ASCII text.
- Text chunker: an empty or whitespace-only file; CRLF; invalid UTF-8; one line longer than the target; no structural boundary; a segment exactly at the target.
- Job record: no record; corrupt JSON; unknown version; a stale `running` record; an active run; a second server on the same database; cancellation before the first batch, after the last, or during a failing batch; a job folder that differs from the server's folder; a daemon thread killed at process exit.

## Requirements

### Functional Requirements

- **FR-001**: `format_context(results, instruction=True)` MUST number the hits from 1 in ranked order.
- **FR-002**: Each formatted entry MUST show the chunk id, source, title and text, and MUST keep labels on one line with the field separator escaped and the citation source's quotes and backslashes escaped.
- **FR-003**: With `instruction=True`, the block MUST end with an objective that states the citation grammar and one concrete example from the first hit; `instruction=False` MUST omit it.
- **FR-004**: `format_context([])` MUST return an empty string.
- **FR-005**: The MCP `search` tool MUST accept `format` with `json` (default) and `context`, and the JSON output MUST stay unchanged.
- **FR-006**: The `text` chunker MUST claim `text/plain` and `text/csv`, and the composite default MUST dispatch those files to it.
- **FR-007**: The `text` chunker MUST keep blank-line-separated structural blocks together.
- **FR-008**: A fenced code block MUST stay whole, inner blank lines included, and a heading MUST merge with the following block when the pair fits the target.
- **FR-009**: A block longer than `target_words` MUST be split into windows sharing `overlap_words` words.
- **FR-010**: The `text` chunker MUST read `target_words` and `overlap_words` from its variant, with defaults 300 and 40.
- **FR-011**: Text MUST be read as UTF-8 with CRLF normalized and undecodable bytes replaced, never fatal.
- **FR-012**: Empty or whitespace-only text MUST yield no chunk.
- **FR-013**: JSON and HTML MUST NOT be claimed by the `text` chunker in this version.
- **FR-014**: Every indexing run MUST write a versioned record under `index_job` in `index_state`, carrying status, folder, recursion, timestamps, counters, written, pruned and error.
- **FR-015**: A `running` record whose run is gone MUST be reported as `interrupted` when the database is opened for writing, with an error explaining why.
- **FR-016**: A progress callback returning `False` MUST stop the run at a batch boundary, keep the written batches, skip pruning and keyword rebuild, and record `cancelled`.
- **FR-017**: A `KeyboardInterrupt` MUST be recorded as `cancelled` and re-raised.
- **FR-018**: A corrupt or unknown-version record MUST be reported as `interrupted` with an error, never crash the caller.
- **FR-019**: `report().indexing` MUST keep `state` (`idle`, `running`, `failed`) and add `last_job` (the record or null).
- **FR-020**: An unchanged re-index MUST leave the chunk rows and keyword index untouched, the job record being the only write.

### Key Entities

- **Context block**: a numbered prompt block built from ranked search hits, with an optional citation objective.
- **Text chunk**: a structural block or word window of a plain-text or CSV file, with `source` and a sequential `position`.
- **Index job record**: the versioned state of the last indexing run of one database, with a status, counters and an error.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A client turns any search result set into a citable prompt block with one call, with no change to the default JSON output.
- **SC-002**: Indexing a folder that mixes Markdown, PDF, plain text and CSV covers every format in one pass.
- **SC-003**: After a restart, `report` shows the previous job's terminal status instead of losing it.
- **SC-004**: A running index can be stopped and resumed without losing completed batches.
- **SC-005**: Existing clients of `search` and `report().indexing.state` observe no breaking change.

## Assumptions

- One process writes a database at a time (DuckDB's single-writer lock), and one indexing job runs per database.
- Cancellation is cooperative, at batch boundaries; it does not roll back a written batch.
- The MCP server is the surface that exposes cancellation; the CLI cancels with an interrupt.
- `last_job` is additive; replacing the documented `state` enum would be a breaking change.
- JSON and HTML stay out of the `text` chunker in this version.
- Tests use the deterministic `hashing` embedder: no network and no model download.
