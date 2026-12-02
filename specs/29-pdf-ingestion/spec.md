# Feature Specification: PDF Ingestion

**Feature Branch**: `29-pdf-ingestion`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #29 (primary), #30, #73; releases v261024 … v261130; `documentation/chunkers-reference.md`, `documentation/transcode-to-markdown-procedure.md`

## User Scenarios & Testing

### User Story 1 - Index PDFs directly, no transcode (Priority: P1)

A folder holding PDFs indexes in one pass: per-page text through `pypdf`, page-aware chunks carrying `metadata["page"]` and ids of the form `{source}#p{N}:{pos}`, with `pypdf`, `pypdfium2` and `rapidocr-onnxruntime` in the base install.

**Why this priority**: PDF is the second native format; transcode-free ingestion is the differentiator over the Markdown-only baseline.

**Independent Test**: Index `fixtures/pdf/`; every page yields chunks whose ids encode the page number.

**Acceptance Scenarios**:

1. **Given** a text PDF, **When** indexed, **Then** each page's extracted text appears in its chunks with the right `page`.
2. **Given** a scanned page, **When** its text layer is empty, **Then** the local RapidOCR fallback supplies the text — offline, no cloud call.

---

### User Story 2 - PDF document info becomes searchable metadata (Priority: P2)

A non-empty `title`, `author`, `subject` or `keywords` in the file appears in every chunk's metadata next to `page`, so `title: $.title` tag projection works on PDFs as on Markdown (v261119).

**Why this priority**: It makes the tagging ladder (`64-tagged-retrieval`) apply to PDF corpora unchanged.

**Independent Test**: Index a PDF with document info; the stored metadata carries those keys; existing PDF rows rewrite once with embeddings reused.

---

### User Story 3 - Regression-proof extraction (Priority: P3)

Real-document fixtures under `fixtures/pdf/`, including a synthetic scanned PDF that exercises the OCR path offline, pin extraction behavior in non-regression tests (#30).

**Why this priority**: PDF text extraction fails silently; fixtures make every change measurable.

**Independent Test**: `make test` runs the PDF fixtures without network access.

### Edge Cases

- Zero-text pages (decorative scans with no OCR recovery) produce no chunks for that page.
- Encrypted PDFs raise a named error at file level; the run continues on other files.
- The PDF file itself is never modified; annotations and tags go to its sidematter file (#73, `72-sidematter`).

## Requirements

### Functional Requirements

- **FR-001**: System MUST extract per-page text via `pypdf` and chunk with page awareness.
- **FR-002**: System MUST fall back to local OCR (RapidOCR) on pages with no text layer.
- **FR-003**: Chunks MUST carry `page` and PDF document-info keys in metadata when present.
- **FR-004**: Test suite MUST include real-document PDF fixtures and an offline scanned-page fixture (#30).
- **FR-005**: The PDF MUST never be modified by indexing or tagging.

### Key Entities

- **PdfChunker**: registered chunker for `application/pdf`, exposing `page_texts()` as the indexer reads it.
- **Page chunk**: id `{source}#p{N}:{pos}`, metadata with `page` and document info.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A mixed folder indexes Markdown and PDFs in a single `index` run.
- **SC-002**: OCR-path coverage runs offline in CI on the synthetic scanned fixture.

## Assumptions

- Word/PowerPoint documents are converted by `69-transcode-skill`; only PDF is indexed natively.
- Per-page tagging is specified in `72-sidematter` (`pages.<n>` keys) and `64-tagged-retrieval`.
