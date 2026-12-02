# Feature Specification: Bedrock Batch Jobs

**Feature Branch**: `901-bedrock-batch`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: no issue (delivered in v261130 with #98); `CHANGES.md` v261130; `documentation/cli-reference.md`, `documentation/manifest-reference.md` (batch section), `documentation/embedders-reference.md`

## User Scenarios & Testing

### User Story 1 - Queue it, leave, come back (Priority: P1)

With a `batch` section in the manifest, `index` (Bedrock embeddings), `annotate` and `judge-passages` queue their model requests as Bedrock batch jobs and exit with status 3 until the work is done; running the same command again is the whole procedure.

**Why this priority**: Thousands of section contexts or a corpus re-embed is hours of quota; doing it interactively is non-starters.

**Independent Test**: `annotate` on a Bedrock-configured base exits 3; after the job completes upstream, re-running finishes with exit 0 and no model call per already-answered text.

**Acceptance Scenarios**:

1. **Given** pending batch jobs, **When** the command is re-run, **Then** it fetches what finished, queues what is new, and exits 3 while anything runs.
2. **Given** all results in, **When** re-run, **Then** tags/vectors are written and the command exits 0.

---

### User Story 2 - Cache so a re-run embeds nothing (Priority: P2)

An embeddings cache keyed by model and text means a re-run after a fetch does zero embedding work; `--no-batch` opts a single call back to synchronous requests.

**Why this priority**: Idempotent replay is what makes "run it again" safe.

**Independent Test**: Interrupt between two runs; the second completes without re-queued requests.

### Edge Cases

- A corrupted or unreadable batch output fails the fetch step, never silently marks items done.
- Non-Bedrock embedders ignore batch mode (it is a Bedrock capability); status 3 only ever appears with `bedrock:`.
- `judge-passages` audits and question generation keep synchronous behavior unless the manifest's `batch` covers them (document per command).

## Requirements

### Functional Requirements

- **FR-001**: System MUST queue Bedrock embedding and generation requests as batch jobs when a `batch` section is configured.
- **FR-002**: Commands in batch mode MUST exit with status 3 while jobs are pending, and resume by re-running.
- **FR-003**: System MUST cache embeddings by model and text so completed requests are never repeated.
- **FR-004**: `--no-batch` MUST force the synchronous path for one invocation.

### Key Entities

- **Batch section**: manifest block naming the output location and job settings.
- **Status 3**: the contract "pending — run me again" (`98-flat-cli-manifest` exit codes).

## Success Criteria

### Measurable Outcomes

- **SC-001**: A corpus re-embed runs unattended to completion through only repeated command calls.
- **SC-002**: A completed round-trip re-run makes zero billable model calls.

## Assumptions

- Batch is Bedrock-specific; other providers stay synchronous (`26-embedding-backends`).
- Generation engines (`bedrock:`, `anthropic:`, `openai:`) route through the same batch mechanism for `annotate` and `judge-passages` where supported.
- Delivered before issue tracking for batch work; #98's release carries it — hence the synthetic id 901.
