# Feature Specification: Chunking Pipeline

**Feature Branch**: `11-chunking-pipeline`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #11 (primary), #28, #33, #34, #63; releases v261019 … v261025; `documentation/chunkers-reference.md`

## User Scenarios & Testing

### User Story 1 - Split Markdown on structure, keep its front matter (Priority: P1)

The default path turns a Markdown page into heading-aligned chunks; the page's front matter becomes chunk metadata, and per-section entries under the reserved `sections` key attach to one section's chunks only.

**Why this priority**: The Markdown chunker is what most folders run; structure-aware splits are the retrieval quality baseline.

**Independent Test**: Index a page with two H2 sections and a `sections` entry for one of them; the tagged section's chunks carry the extra metadata, the other's do not, and `sections` itself never appears in chunk metadata.

**Acceptance Scenarios**:

1. **Given** a page with headings, **When** it is chunked, **Then** chunks respect heading boundaries and carry `document.title`, `document.path` and `section.headings`.
2. **Given** front matter with a bare date (`started: 2026-05-30`), **When** the folder is indexed, **Then** the value normalizes to ISO 8601 text and the run completes (#63).

---

### User Story 2 - Index a mixed folder in one pass (Priority: P2)

Composite is the default: `index_folder` dispatches each file to the registered chunker claiming its MIME type, so Markdown and PDF (and any future format) land in one index without a selector (#34).

**Why this priority**: Mixed real-world folders are the common case; a single-chunker selector was removed for it.

**Independent Test**: A folder with `.md` and `.pdf` files indexes fully with no option set; `.MD` and `.markdown` resolve as Markdown through `mimetypes.guess_type` (#34).

**Acceptance Scenarios**:

1. **Given** a new chunker registered for a MIME type, **When** a matching file is indexed, **Then** it is claimed with no code change elsewhere (#33).
2. **Given** a file no chunker claims, **When** indexing, **Then** it is skipped, and the report counts it.

---

### User Story 3 - Own the folder walk (Priority: P3)

Chunkers own the recursive walk themselves (`chunk_folder` / `chunk_file` / `handles`) with begin/end lifecycle hooks at index, folder and file levels, so a chunker can pool expensive setup — e.g. one DuckDB connection for a whole run (#28).

**Why this priority**: The contract that made the Markdown chunker 8× faster; contributor-facing more than user-facing.

**Independent Test**: A registered test chunker observes hook order: begin (index) → begin (folder) → file hooks → end, on a two-folder run.

### Edge Cases

- The `chunker=` argument stays as a code-level override for indexing one format.
- Files whose MIME guess is `None` fall to suffixless handling and are skipped.
- The manifest, work folder and database file are never indexed.

## Requirements

### Functional Requirements

- **FR-001**: System MUST resolve chunkers from a registry keyed by prefix/name (#11).
- **FR-002**: Chunkers MUST claim files by a declared `mimetypes` frozenset, not by suffix (#34).
- **FR-003**: The composite chunker MUST dispatch each file to the first registered chunker that claims it (#33).
- **FR-004**: Chunkers MUST expose filesystem-aware traversal with lifecycle hooks (#28).
- **FR-005**: Reserved metadata keys `document.title`, `document.path`, `section.headings` MUST be present on every chunk.

### Key Entities

- **Chunker**: registry entry owning walk, claim and split for a MIME set.
- **Composite chunker**: the default dispatcher, itself registered.
- **sections**: reserved front matter key mapping a `section_path` to per-section metadata.

## Success Criteria

### Measurable Outcomes

- **SC-001**: 247 Markdown files chunk in ~0.9 s (from 7.8 s) with identical output.
- **SC-002**: A mixed Markdown + PDF folder indexes with zero options.

## Assumptions

- PDF splitting details live in `29-pdf-ingestion`; tags read from `sections` in `64-tagged-retrieval`.
- Sidematter merge (native metadata wins on collision) is specified in `72-sidematter`.
