# Feature Specification: Repeated page lines of PDF files

**Feature Branch**: `116-pdf-repeated-lines`

**Created**: 2026-12-09 (retrofit of a shipped change)

**Status**: Complete — shipped as `8fc61ac`

**Sources**: #116; `documentation/chunkers-reference.md#running-headers-and-footers`

## User Scenarios & Testing

### User Story 1 - Running headers and footers stay out of the chunks (Priority: P1)

A PDF repeats a header or a footer on its pages: a title, a notice, a page number. The `pdf` chunker drops these lines before it cuts the pages into windows, so they are not embedded, not matched by keyword search and not returned with every result.

**Why this priority**: The repeated text dilutes every embedding and makes keyword search match on boilerplate; it is the friction #116 reports.

**Independent Test**: Index `fixtures/pdf/`, then search for the footer of the Kim fixture; no hit carries it.

**Acceptance Scenarios**:

1. **Given** a document whose pages end with the same line and a page number, **When** its pages are read, **Then** that line is in no page.
2. **Given** a header on odd pages and another on even pages, **When** the pages are read, **Then** both headers are dropped.
3. **Given** a document of fewer than four pages, **When** its pages are read, **Then** they are unchanged.
4. **Given** a line seen at the top of one page only, **When** the pages are read, **Then** the line is kept.

---

### User Story 2 - The lines can be kept (Priority: P2)

A person who wants the headers and footers in the index keeps them with a flag, an environment variable or the manifest, and `annotate` reads the pages as `index` does.

**Why this priority**: Removal is on by default; a page whose header carries meaning needs a way out.

**Independent Test**: Index the Kim fixture with `--keep-repeated-lines`; every hit for the footer carries it.

**Acceptance Scenarios**:

1. **Given** `--keep-repeated-lines`, **When** a PDF is indexed, **Then** the footer stays in its chunks.
2. **Given** `DUCKDB_VECTORS_DROP_REPEATED_LINES=false` and `--drop-repeated-lines`, **When** a PDF is indexed, **Then** the footer is dropped.
3. **Given** `chunking.drop_repeated_lines: false`, **When** the manifest is loaded, **Then** the chunker spec keeps the lines.

### Edge Cases

- A page with no text, or a scanned page read by OCR, takes part like any other page.
- A line repeated in the middle of pages is never dropped.
- A body line that differs from page to page only by its numbers counts as repeated when it sits at the edge of a page.

## Requirements

### Functional Requirements

- **FR-080**: The `pdf` chunker MUST drop, by default, the lines among the first or last three lines that carry text of a page, compared with digits and spaces folded, that are found on at least three pages and on at least half of the pages, or half of the odd pages, or half of the even pages.
- **FR-081**: A document of fewer than four pages MUST be left as it is, and a line that is not at the edge of a page, or that is seen on fewer than three pages, MUST be kept.
- **FR-082**: `PdfChunker.page_texts`, `chunk_file` and the PDF paths of `annotate` MUST read the same pages.
- **FR-083**: `drop_repeated_lines` MUST resolve from `--drop-repeated-lines/--keep-repeated-lines` on `index` and `annotate`, then `DUCKDB_VECTORS_DROP_REPEATED_LINES`, then `chunking.drop_repeated_lines`, then `true`; a variable other than true or false MUST fail with its name.
- **FR-084**: The composite chunker MUST give `drop_repeated_lines` to the `pdf` chunker only, so a composite spec with both `max_depth` and `drop_repeated_lines` resolves.

### Key Entities

- **Repeated line**: a line at the edge of pages, compared with digits and spaces folded.

## Success Criteria

### Measurable Outcomes

- **SC-001**: On the Kim fixture, the footer is in 0 of 22 chunks, against 22 before.
- **SC-002**: On the Louvet fixture, the chunks are unchanged.

## Assumptions

- The document title travels in `document.title`, so dropping a title repeated on every page loses nothing.
