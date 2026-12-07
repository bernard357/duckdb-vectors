# Feature Specification: Section attributes and placed projection

**Feature Branch**: `108-section-attributes`

**Created**: 2026-12-07

**Status**: Draft

**Sources**: #108; supersedes the chunk-time trailer of #103; `documentation/tags-reference.md`; `documentation/evaluate-retrieval-procedure.md`

## User Scenarios & Testing

### User Story 1 - Breadcrumbs and notes are written per section (Priority: P1)

`annotate` derives, for every section of every Markdown page, the chain of heading titles (`breadcrumbs`) and the definitions of the notes the section calls (`notes`), and writes them into the sidematter under `sections.<path>`, beside `retrieval.context`. The derivation needs no model and runs on every `annotate` run, including runs where every context is current and runs that apply a pack.

**Why this priority**: The other stories project or measure these attributes; without them there is nothing to place.

**Independent Test**: Run `annotate --model fake` on `fixtures/markdown/breadcrumbs-notes.md` and read the sidematter.

**Acceptance Scenarios**:

1. **Given** a page with H1 to H5 headings and `max_depth` 2, 4 or 5, **When** `annotate` runs, **Then** each section gets `breadcrumbs` with one heading title per line, top down, stopping at the heading that opens the section, and text under deeper headings is folded into its parent [FR-001, FR-002].
2. **Given** a section long enough to be windowed, **When** the page is indexed, **Then** every window of the section carries the same `breadcrumbs` and `notes` [FR-002].
3. **Given** notes called from prose, from a heading and from another called note, **When** `annotate` runs, **Then** each calling section gets `notes` with one `[^label]: text` line per note, once, in order of first call, heading calls first, with no word cap [FR-003].
4. **Given** a definition with no call, a call with no definition and a call inside fenced code, **When** `annotate` runs, **Then** the definition stays in the body, the call is left as written, and neither adds a note [FR-003, FR-004].
5. **Given** a page whose front matter sets `sections.<path>.breadcrumbs`, **When** `annotate` runs, **Then** the sidematter holds no `breadcrumbs` for that section and the front-matter value reaches the chunks [FR-005].
6. **Given** a page whose contexts are current, or a pack applied with `--from-pack`, **When** `annotate` runs, **Then** `breadcrumbs` and `notes` are refreshed with no model call, and a second run changes no file [FR-006].
7. **Given** a page whose `max_depth` changed since the last run, **When** `annotate --check` runs, **Then** it lists the page; after `annotate`, it lists nothing [FR-007].

---

### User Story 2 - Attributes are placed before or after the chunk (Priority: P1)

The knowledge manager lists attributes in `prefix.fields` and `suffix.fields` of the manifest, or with `--prefix-field` and `--suffix-field`. Each list renders as `label: value` lines placed before or after the chunk body, separated from it by a blank line. One top-level `bm25` switch also sends both blocks to the keyword index.

**Why this priority**: This is how the attributes of User Story 1 reach the embedding, and the only way any attribute does.

**Independent Test**: Index the fixture with a manifest that puts breadcrumbs in the prefix and notes in the suffix, and search for a heading token and a note token.

**Acceptance Scenarios**:

1. **Given** prefix and suffix fields, **When** a chunk is embedded, **Then** the text is the prefix block, a blank line, the body, a blank line, the suffix block; an empty block and its blank line are left out; with no field the text is the body alone [FR-008].
2. **Given** a multi-line value, **When** it is rendered, **Then** its first line follows `label: ` and each next line is indented by two spaces [FR-008].
3. **Given** a field in a CLI flag, in the environment and in the manifest, **When** the settings resolve, **Then** the flag wins, then the environment, then the manifest [FR-009].
4. **Given** `bm25: true`, **When** a chunk is indexed, **Then** both blocks are in the keyword index, and the stored text stays the raw body [FR-010].
5. **Given** a projection changed between two runs, **When** `index` runs, **Then** the chunks are re-embedded [FR-010].

---

### User Story 3 - Old settings fail with their replacement (Priority: P2)

`tags.fields`, `tags.bm25`, `chunking.footnotes`, `chunking.note_words`, `--tag-field`, `--tag-bm25` and the `footnotes` and `note_words` options of chunker specs are removed with no alias; each fails with a message that names its replacement. The Markdown chunker no longer removes definitions, appends a `Notes:` trailer, or sets `section.headings`.

**Why this priority**: The change breaks existing manifests; an actionable message makes the migration a one-line edit.

**Independent Test**: Load a manifest with `tags.fields` and read the error.

**Acceptance Scenarios**:

1. **Given** a manifest with `tags`, **When** it is loaded, **Then** it fails with a message naming `prefix.fields`, `suffix.fields` and `bm25` [FR-011].
2. **Given** a manifest with `chunking.footnotes` or `chunking.note_words`, **When** it is loaded, **Then** it fails with a message naming the `notes` attribute and `suffix.fields` [FR-011].
3. **Given** the chunker spec `markdown:footnotes=attach`, **When** it is resolved, **Then** it fails the same way [FR-011].
4. **Given** any page, **When** it is chunked, **Then** definitions stay where they are written, no chunk ends with `Notes:`, and no chunk carries `section.headings` [FR-012].

---

### User Story 4 - A scenario is a manifest (Priority: P2)

`evaluate-retrieval` resolves the projection like `index` does and scores that one scenario against a baseline that projects nothing. A scenario is a manifest given with `--manifest`, and flags override it. Two scenarios are compared with `compare-results`.

**Why this priority**: The file that is measured is the file that builds the index, so a winning scenario ships unchanged.

**Independent Test**: With the hashing embedder, run `evaluate-retrieval` twice in one work folder with two scenario manifests, then `compare-results` on the two result files.

**Acceptance Scenarios**:

1. **Given** a scenario manifest, **When** `evaluate-retrieval` runs, **Then** the result holds the conditions `baseline` and `scenario`, each searched vector-only and hybrid [FR-013].
2. **Given** two scenario manifests sharing `pages` and `work`, **When** both are evaluated, **Then** two result files exist, each named with the stem of its manifest [FR-014].
3. **Given** `--tags`, `--placements` or `--free-tags`, **When** `evaluate-retrieval` runs, **Then** the option is unknown [FR-015].

### Edge Cases

- A page with no sidematter attributes, not yet annotated, gets no prefix or suffix for them; nothing is derived at index time.
- A notes-only section stays indexed, and its notes may also reach callers through the suffix; the duplication is accepted.
- A heading title carrying a note call keeps the call out of its breadcrumb line.
- PDFs keep their page-level contexts and get no breadcrumbs or notes.
- `annotation.write_to: frontmatter` still governs contexts only; breadcrumbs and notes always go to the sidematter.

## Requirements

### Functional Requirements

- **FR-001**: Section boundaries for `annotate` and `index` MUST come from one function of the Markdown chunker, which applies `max_depth` and folds deeper headings into their parent.
- **FR-002**: `breadcrumbs` MUST be the titles of the section and its ancestors, one per line, top down, with note calls removed; every window of a section MUST share them.
- **FR-003**: `notes` MUST hold `[^label]: text` lines for the notes the section's heading and body call, transitively through called notes, once each, in order of first call, heading first, uncapped.
- **FR-004**: The chunker MUST NOT remove definitions from the body; uncalled definitions and undefined calls stay as written; calls in fenced code are not calls.
- **FR-005**: `annotate` MUST write `breadcrumbs` and `notes` to the sidematter only, and MUST NOT write a key the page's front matter already sets for that section; the front matter prevails at chunking.
- **FR-006**: Every `annotate` run that writes, including `--from-pack` and runs with all contexts current, MUST refresh `breadcrumbs` and `notes` on every Markdown page with no model call; an unchanged page MUST yield an unchanged sidematter.
- **FR-007**: `annotate --check` MUST also list a page whose stored `breadcrumbs` or `notes` differ from the derived ones.
- **FR-008**: Embedded text MUST be prefix block, blank line, body, blank line, suffix block; each field renders `label: value`; a multi-line value continues on lines indented by two spaces; an empty block disappears.
- **FR-009**: `prefix_fields`, `suffix_fields` and `bm25` MUST resolve from `--prefix-field`, `--suffix-field`, `--bm25/--no-bm25`, then `DUCKDB_VECTORS_PREFIX_FIELDS`, `DUCKDB_VECTORS_SUFFIX_FIELDS`, `DUCKDB_VECTORS_BM25`, then the manifest.
- **FR-010**: The stored text MUST stay raw; the `tags` column MUST hold both blocks; `bm25` MUST add both blocks to the keyword index; a projection change MUST change the etag.
- **FR-011**: The removed keys and options MUST fail with a message naming their replacement; the schema version stays 1.
- **FR-012**: Chunks MUST NOT carry `section.headings` nor a `Notes:` trailer.
- **FR-013**: `evaluate-retrieval` MUST score the resolved projection as the condition `scenario` against `baseline`, with the same `bm25` rule as `index`.
- **FR-014**: The result file name MUST carry the stem of the manifest file, or `flags` when no manifest is used.
- **FR-015**: `evaluate-retrieval` MUST NOT accept `--tags`, `--placements` or `--free-tags`.

### Key Entities

- **Section attributes**: `breadcrumbs` and `notes` of one section, in `sections.<path>` of the sidematter.
- **Projection**: the ordered `prefix.fields` and `suffix.fields`, plus `bm25`.
- **Scenario**: a manifest whose projection is evaluated.

## Success Criteria

### Measurable Outcomes

- **SC-001**: On the fixture, with breadcrumbs in the prefix and notes in the suffix, a search for a heading token and for a note token each returns, first, a chunk of the expected section.
- **SC-002**: A second `annotate` run on an unchanged folder changes no file and calls no model.
- **SC-003**: Migrating an existing manifest takes only the edit the error message names.

## Assumptions

- Existing indexes are rebuilt after the upgrade.
- Projection is a knowledge-base setting; page front matter controls values, not placement.
