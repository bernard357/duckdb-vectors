# Implementation Plan: Office document ingestion

**Branch**: `153-office-document-ingestion` (trunk-based, no branch is created) | **Date**: 2026-12-17 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/153-office-document-ingestion/spec.md`

**Ticket**: [#153](https://github.com/bernard357/duckdb-vectors/issues/153)

## Summary

Add an `OfficeChunker` that claims `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods` and `.odp`
by suffix, converts each file to Markdown in-process with native readers
(`python-docx`, `openpyxl`, `python-pptx`, `odfdo`), and delegates the splitting to
an owned `MarkdownChunker`, so `section_path`, `document.*` metadata and chunk ids
keep a single owner. The readers are core dependencies of the package, imported
lazily per file, and the composite claims office files only when the backend is
importable. The `office` extra is gone: the default install carries the readers,
as it already does the PDF stack.

## Technical Context

**Language/Version**: Python 3.12+ (project supports 3.12, 3.13 and 3.14)

**Primary Dependencies**: existing `duckdb`, `pydantic`, `fastembed`, `typer`, `pyyaml`,
`mcp`, `pypdf`, `pypdfium2`, `rapidocr-onnxruntime`; office readers in the core
dependencies: `python-docx>=1.2`, `python-pptx>=1.0`, `openpyxl>=3.1`, `odfdo>=3.28`
(transitive: `lxml`, `Pillow`, `XlsxWriter`, `et-xmlfile`)

**Storage**: the existing DuckDB database file through `VectorStore`; nothing new

**Testing**: pytest (`make test`), with `pytest.importorskip` for the office backend,
fixtures under `fixtures/office/`, and a `wip` mark while iterating with `make test-wip`

**Target Platform**: macOS, Linux and Windows (library and CLI)

**Project Type**: library + CLI (single project)

**Performance Goals**: no model load and no network access; conversion is
in-process and bounded by `indexing.max_file_bytes`; a workbook or deck under the
size cap converts without loading a model

**Constraints**: readers imported lazily; no ML models, no network; suffix-based
claims (MIME strings vary across platforms); bounded archive expansion;
deterministic chunk ids

**Scale/Scope**: six formats, one `OfficeChunker`, four reader families
(docx, pptx, xlsx, OpenDocument)

## Constitution Check

*GATE: checked before Phase 0 and re-checked after Phase 1 design.*

- **I. Frugal and embeddable** — PASS with an explicit maintainer decision.
  The readers are core dependencies, like the PDF stack, imported lazily per
  file; no torch, no pandas, no magika, no model download. `lxml` and `Pillow`
  are the only compiled transitive dependencies, and both ship wheels for the
  supported platforms. The constitution's "behind an optional extra" clause is
  deliberately overridden by the maintainer's 2026-12-17 request; a
  constitution amendment is the remaining governance step.
- **II. Retrieval quality is a measured ladder** — PASS. The feature reuses the
  existing metadata and `section_path` mechanism instead of inventing a new
  field; the end-to-end check searches a phrase unique to one spreadsheet cell.
- **III. House code conventions** — PASS. Flat `src/duckdb_vectors/` layout,
  Pydantic v2 for any model, `X | None`, 88-character lines, ruff and mypy clean.
- **IV. The verification gate is non-negotiable** — PASS. `make lint`,
  `make test`, then an end-to-end `index` + `search` on the fixture folder;
  tests carry `wip` marks only while iterating.
- **V. Tag-driven releases with a trace** — PASS. No version string is written;
  `CHANGES.md` is untouched during the feature; user-visible notes go in the
  commit body.
- **VI. Documentation discipline** — PASS. Flat documentation pages updated
  (`chunkers-reference`, user guide, transcode procedure), then
  `make build-documentation`.

No violation, so no complexity tracking entry is needed.

*Post-design re-check (after Phase 1)*: the design adds no runtime dependency to
the default install, keeps the flat layout and the existing metadata ownership,
and ships with tests and documentation updates, so every gate still passes.

## Project Structure

### Documentation (this feature)

```text
specs/153-office-document-ingestion/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/
│   └── office-chunker.md # Chunker spec, metadata and error contract
├── checklists/
│   └── requirements.md  # Spec quality checklist
├── tasks.md             # Phase 2 output (/speckit.tasks, not created here)
└── spec.md              # Feature specification
```

### Source Code (repository root)

```text
src/duckdb_vectors/chunkers/
├── office.py            # OfficeChunker + per-format readers + shared helpers
├── registry.py          # register "office" with its options
├── composite.py         # unchanged: dispatches to the first claiming member
└── markdown.py          # reused as the owned splitter, not modified

tests/
└── test_duckdb_vectors_chunkers_office.py

fixtures/office/
├── sample.docx
├── sample.xlsx
├── sample.pptx
├── sample.odt
├── sample.ods
└── sample.odp

documentation/
├── chunkers-reference.md
├── duckdb-vectors-guide.md
└── transcode-to-markdown-procedure.md

pyproject.toml           # office readers in the core dependencies
```

**Structure Decision**: single project, the existing flat
`src/duckdb_vectors/` layout. The readers live in one `chunkers/office.py`
module, following the one-module-per-format-family pattern of `markdown.py`,
`pdf.py`, `code.py` and `text.py`; if the module outgrows the surrounding
chunkers it can split into a `chunkers/office/` package later without changing
the public chunker name.

## Complexity Tracking

> No constitution violation, so this table stays empty.
