# Research: Office document ingestion

Phase 0 decisions for [#153](https://github.com/bernard357/duckdb-vectors/issues/153).
The package decision is also recorded on the issue; this page keeps the
reasoning that drives the implementation.

## R1. Native readers per format, not one converter

- **Decision**: `python-docx` for `.docx`, `openpyxl` for `.xlsx`,
  `python-pptx` for `.pptx`, `odfdo` for `.odt/.ods/.odp`.
- **Rationale**: each reader exposes the document model directly, so the
  chunker can emit Markdown headings and tables in document order and map
  sheet names and slide numbers into `section_path`. markitdown's xlsx output
  is flat text, its pptx output keeps only the slide title, and it has no ODF
  support; it also pulls `pandas` and `magika`.
- **Alternatives considered**: `mammoth` for docx (rejected: mammoth → HTML →
  markdownify is two hops, images become data URIs by default); `docling`
  (rejected for this ticket: `pip install docling` resolves to
  `docling-slim[standard]`, pulling torch and the model stack, for serializers
  that need no ML models on office formats); `pptx2md` (rejected: pulls numpy,
  scipy); LibreOffice headless (rejected: external binary, slow, not in-process).

## R2. Emit Markdown, delegate splitting to MarkdownChunker

- **Decision**: each reader returns a Markdown document; `OfficeChunker`
  owns one `MarkdownChunker` instance and calls `chunk(markdown, source)`.
- **Rationale**: heading-scoped sections, `section_path`, frontmatter merging,
  the reserved `document.*` keys and `{source}:{position}` ids stay owned by one
  implementation. The office chunker then only maps a format to Markdown.
- **Alternatives considered**: docling-style own chunkers or a DoclingDocument
  model (rejected: duplicates metadata ownership); using `HybridChunker`
  (rejected: bypasses the project's id and metadata conventions).

## R3. Suffix-based claims, availability without import

- **Decision**: `OfficeChunker.handles` matches the six suffixes and returns
  False unless the backend is importable, checked with
  `importlib.util.find_spec` and cached.
- **Rationale**: `mimetypes` strings for OOXML vary across platforms
  (Windows registry). `find_spec` decides availability without importing the
  readers, so a walk of a folder without office files pays nothing
  (`TextChunker` already claims `.xml` through the walk rules; office suffixes
  are not text extensions).
- **Alternatives considered**: MIME matching (fragile); importing in
  `handles` (side effects on every walk).

## R4. Broken reader environment: silent in the composite, loud when asked

- **Decision**: construction never raises. In the composite, unclaimed office
  files are ignored. Direct use (`OfficeChunker().chunk_file`, or
  `index_folder(..., chunker=resolve_chunker("office"))`) raises `ImportError`
  with the reinstall command.
- **Rationale**: the composite resolves every registered chunker at startup;
  raising at construction would break every run. The issue's test "a missing
  extra raises a clear error" is satisfied on the direct path. With the readers
  in the core dependencies this is a broken-environment path, not the normal
  one.

## R5. Archive expansion guard

- **Decision**: before parsing an OOXML or ODF file, open it as a zip, sum the
  declared member sizes and refuse anything above a module constant
  (`MAX_UNCOMPRESSED_BYTES`, 256 MiB), reporting the file as unreadable.
- **Rationale**: `indexing.max_file_bytes` caps the compressed file only; a
  5 MiB zip can expand to gigabytes. 256 MiB is generous for real documents.
- **Alternatives considered**: relying on the reader's own limits (not
  guaranteed); a separate `defusedxml` parse (only useful for raw XML parts).

## R6. Table windowing with a repeated header

- **Decision**: a shared `table_markdown(rows, target_words)` helper emits a
  GFM table whole when it fits, otherwise splits it into row blocks, repeating
  the header row and prefixing a `### Rows N-M` sub-heading.
- **Rationale**: `split_windows` cuts by words and can break a table mid-row;
  a repeated header keeps each block readable and independently searchable.
- **Alternatives considered**: relying on the generic window (accepted for
  Markdown today, but a spreadsheet is mostly tables, so it matters more).

## R7. Spreadsheet policy

- **Decision**: one `## <sheet name>` heading per worksheet, in workbook order,
  hidden sheets included, then one table per used range. Formula cells index
  their cached value when present, else the formula text. Dates render as ISO
  8601.
- **Rationale**: sheet names are the natural section path; hidden sheets should
  not vanish silently; cached values are what a reader of the document sees.
- **Alternatives considered**: `read_only=True` mode (rejected: no merged-cell
  model; the size cap makes normal mode acceptable); skipping hidden sheets.

## R8. Presentation policy

- **Decision**: `## Slide N: <title>` (or `## Slide N`), body paragraphs as
  nested bullets by outline level, tables as GFM tables, and `### Notes` for
  speaker notes.
- **Rationale**: slide number and title in the heading put both in
  `section_path`; bullets stay out of the heading chain so the section path
  stays short.
- **Alternatives considered**: one heading per text frame (too many tiny
  sections); dropping notes (the existing procedure keeps them).

## R9. Word and OpenDocument text policy

- **Decision**: walk the body in document order, mapping heading styles or ODF
  heading elements to `#`…`######`, paragraphs to text, tables to GFM tables,
  lists to indented bullets. `.docx` core properties feed a YAML frontmatter
  block (`title`, `author`, `subject`, `created`), which `MarkdownChunker`
  already parses into metadata.
- **Rationale**: frontmatter reuses the existing metadata pipeline with no new
  field. Mapping on stable style ids or outline levels (not localized style
  names) survives French Word documents.
- **Alternatives considered**: a new metadata parameter on `chunk` (more API).

## R10. Testing and fixtures

- **Decision**: the four office readers are core dependencies, next to the PDF
  stack (maintainer decision, 2026-12-17); the tests therefore read them without
  `pytest.importorskip`. Fixtures are six small committed files under
  `fixtures/office/`, generated once by a script under `scripts/`.
- **Rationale**: `uv sync` installs the core dependencies, so the office tests
  run in the standard gate.
- **Alternatives considered**: keeping the readers behind an `office` extra
  (the earlier plan), which left the default install smaller but made office
  files invisible until the extra was installed.

## R11. Documentation update

- **Decision**: extend `documentation/chunkers-reference.md` with an "Office
  ingestion" section, add the six formats to the guide's first-class list, and
  add a note to `transcode-to-markdown-procedure.md` that native ingestion
  supersedes it for the six formats (the procedure stays for legacy formats and
  out-of-band conversion).
- **Rationale**: the guide is the user-facing source of truth and the docs build
  is part of the gate.
