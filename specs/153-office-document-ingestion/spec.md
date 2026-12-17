# Feature Specification: Office document ingestion

**Feature Branch**: `153-office-document-ingestion` (trunk-based, no branch is created)

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "Ticket #153: index office documents (`.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods`, `.odp`) in one pass, without growing the default install."

**Ticket**: #153 (synced 2026-12-18)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Index a folder of office documents in one pass (Priority: P1)

A person holding a folder of Word, Excel, PowerPoint and OpenDocument files indexes the folder with one command. Every document yields searchable chunks, and each chunk names the file it came from, so a mixed folder of Markdown, PDF and office files is indexed in a single pass.

**Why this priority**: This is the feature: turning "convert first, then index" into one step for the formats corporate archives are made of.

**Independent Test**: Index a folder holding one file of each of the six formats, then search a phrase that appears in only one of them.

**Acceptance Scenarios**:

1. **Given** the office support is installed and a folder holds one `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods` and `.odp`, **When** the folder is indexed, **Then** every file yields at least one chunk and the report counts six documents.
2. **Given** that index, **When** a phrase that appears only in one spreadsheet cell is searched, **Then** the chunk from that spreadsheet is returned.
3. **Given** a folder mixing Markdown, PDF and office files, **When** it is indexed, **Then** each file is handled by its own format in the same pass.

---

### User Story 2 - Structure survives into the section path (Priority: P1)

A reader of a Word report, a workbook or a slide deck gets chunks that still know where they came from: the heading chain of a Word section, the sheet name of a worksheet, the slide number and title of a presentation. Document properties such as title and author are available as metadata, and tables stay readable.

**Why this priority**: A flat dump of an office document retrieves poorly; the structure is what makes the result usable and what lets existing tag projection work unchanged.

**Independent Test**: Index a workbook with two sheets and a Word file with nested headings, then inspect the section path of a chunk from each.

**Acceptance Scenarios**:

1. **Given** a Word document with nested headings, **When** it is indexed, **Then** each chunk's section path is the chain of heading titles of its section.
2. **Given** a workbook with several worksheets, **When** it is indexed, **Then** every chunk of a sheet carries that sheet's name in its section path.
3. **Given** a presentation, **When** it is indexed, **Then** every chunk carries its slide number and, when the slide has one, its title.
4. **Given** a document whose properties declare a title and an author, **When** it is indexed, **Then** both are available in the chunk metadata under the existing reserved keys.
5. **Given** a document holding tables, **When** it is indexed, **Then** the table content is searchable as readable rows.

---

### User Story 3 - Light when office files are unused (Priority: P2)

A person who never touches office documents pays nothing at run time: the office readers ship with the package but are imported only when an office file is actually indexed, and a folder without one behaves exactly as before. If a reader cannot be imported, the composite skips office files instead of failing, and asking for the office chunker explicitly stops with a message that names the reinstall command.

**Why this priority**: The project's frugality is a promise; shipping the readers must not cost anything until they are used.

**Independent Test**: Index a Markdown-only folder and check that no office reader module is imported.

**Acceptance Scenarios**:

1. **Given** a folder with no office files, **When** it is indexed, **Then** no office reader is imported and the run is unchanged.
2. **Given** a reader that cannot be imported, **When** a folder holding office files is indexed with the default chunker, **Then** the run succeeds and no office file is indexed.
3. **Given** a reader that cannot be imported, **When** the office chunker is requested explicitly, **Then** the run stops with a message naming the reinstall command.
4. **Given** office files, **When** they are indexed, **Then** nothing is downloaded and no network access happens.

---

### User Story 4 - One bad file does not stop the run (Priority: P2)

A corporate folder holds a corrupt workbook, an encrypted contract and a huge slide deck. Each is reported with its reason and skipped; every other file is still indexed.

**Why this priority**: Robustness is what makes a batch ingestion trustworthy, but it refines a working ingestion.

**Independent Test**: Index a folder with one good and one corrupt file of the same format and check that the run completes with one document.

**Acceptance Scenarios**:

1. **Given** a folder with one corrupt office file among N, **When** it is indexed, **Then** the run completes and N-1 documents are indexed.
2. **Given** an encrypted or password-protected document, **When** it is indexed, **Then** it is reported as unreadable and skipped.
3. **Given** an office file larger than the configured size cap, **When** it is indexed, **Then** it is skipped and counted as too large.
4. **Given** an empty document, **When** it is indexed, **Then** it yields no chunks, is counted, and raises no error.

---

### Edge Cases

- Legacy binary formats (`.doc`, `.xls`, `.ppt`) and RTF: not claimed; the documentation points to the existing conversion procedure.
- Macro-enabled and template variants (`.docm`, `.dotx`, `.xlsm`, `.potx`, `.ott`, `.ots`, `.otp`, …): out of scope in this ticket, left unclaimed.
- A file whose suffix lies (a `.doc` renamed to `.docx`): reported as unreadable and skipped.
- Merged cells and repeated ODF cells: their content is expanded into readable rows, not lost.
- An empty worksheet, a chart-only sheet, or a slide with no title: the sheet is indexed empty or the slide falls back to `Slide N`.
- Hidden worksheets: indexed like visible ones, so nothing is silently lost.
- Formulas: the cached value is indexed; when no cached value exists, the formula text is indexed instead.
- A file above `indexing.max_file_bytes`: skipped and counted; the operator raises the cap to index it.
- An archive that would expand enormously (zip bomb): guarded and reported, never expanded without a limit.
- Different MIME strings across platforms: office files are claimed by suffix, not by MIME type.
- OpenDocument files: read in-process, with no LibreOffice installed.
- Speaker notes of a presentation: indexed with their slide.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to index `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods` and `.odp` files in one pass.
- **FR-002**: The office readers MUST be imported lazily, so a folder without office files pays nothing, and the composite MUST claim office files only when the backend is importable.
- **FR-003**: Requesting the office chunker without its support MUST fail with an actionable message naming the install command.
- **FR-004**: Every chunk MUST carry its source file, and its section path MUST reflect the document structure: the heading chain for text documents, the sheet name for worksheets, the slide number and title for presentations.
- **FR-005**: Document properties (title, author, subject, creation date) MUST be exposed in chunk metadata through the existing reserved keys where the format provides them.
- **FR-006**: Tables MUST be indexed as readable rows, not as a blob of cell values.
- **FR-007**: Indexing MUST work entirely offline: no network access and no model download at install or first use.
- **FR-008**: One unreadable, encrypted or malformed file MUST NOT abort the run; it MUST be reported with its reason and skipped.
- **FR-009**: The configured size cap MUST apply, and archive expansion MUST be bounded, so a small file cannot exhaust memory.
- **FR-010**: Legacy binary office formats and RTF MUST NOT be claimed; the documentation MUST point to the existing conversion procedure.
- **FR-011**: Re-indexing an unchanged folder MUST embed zero chunks: chunk identities are deterministic per source and structure.
- **FR-012**: OpenDocument files MUST be read without LibreOffice.
- **FR-013**: Presentation speaker notes MUST be indexed with their slide.
- **FR-014**: Office files MUST be claimed by suffix so that dispatch is identical on every platform.

### Key Entities

- **Office document**: one indexed file; carries its format, its source path, its document properties and an ordered set of sections.
- **Section**: a structural unit of a document: a heading and its body, a worksheet, or a slide; carries a path from the document root and a title.
- **Chunk**: the existing indexed unit; carries its source, its position, its section path and metadata.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a fixture folder with one file per format, 100% of the six files produce chunks.
- **SC-002**: 100% of spreadsheet chunks carry their sheet name in the section path, and 100% of slide chunks carry their slide number.
- **SC-003**: Re-indexing an unchanged office folder embeds 0 chunks.
- **SC-004**: With the readers unavailable, the same folder indexes 0 office chunks, with 0 failures; requesting the office chunker directly produces 1 actionable error.
- **SC-005**: With one corrupt file among N office files, the run completes and indexes N-1.
- **SC-006**: A phrase unique to one spreadsheet cell is returned among the top results of a search.
- **SC-007**: Indexing performs 0 network calls and downloads 0 models.

## Assumptions

- The office readers run in-process on native document libraries; no external converter binary is required. They ship with the package like the PDF stack (maintainer decision, 2026-12-17), so no extra is needed; the plan picks the libraries.
- Scope is the six formats of the ticket: `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods`, `.odp`. Macro-enabled, template and legacy variants come later unless a reader handles them for free.
- Pictures and diagrams are not OCR'd; chart data is indexed only when the reader exposes it trivially.
- The office reader produces Markdown and the existing Markdown chunker owns the final splitting, so section metadata keeps a single owner.
- Hidden worksheets are indexed; an operator can exclude them with the existing walk rules if needed.
- The size cap applies to office files like any other file; raising `indexing.max_file_bytes` is the documented way to index a large deck.
- Existing metadata conventions and tag projection are reused; no new query language is introduced.
- The existing `transcode-to-markdown` procedure remains the path for legacy formats and for anyone who prefers an out-of-band conversion.
