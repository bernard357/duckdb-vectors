# Feature Specification: Footnote chunking

**Feature Branch**: `103-footnote-chunking`

**Created**: 2026-12-06

**Status**: Draft

**Sources**: #103; `documentation/chunkers-reference.md#footnotes`; `documentation/evaluate-retrieval-procedure.md`

## User Scenarios & Testing

### User Story 1 - A footnote travels with its call (Priority: P1)

With `footnotes: attach` in the `chunking` section of the manifest, the Markdown chunker takes the definition of every called footnote out of the page body and appends it, as a `Notes:` trailer, to each chunk that calls it. With `footnotes: keep`, chunks are exactly as before. `attach` became the default after the measure of User Story 3.

**Why this priority**: A footnote qualifies the claim that calls it; indexed apart, the call loses its qualification and the note loses what it qualifies.

**Independent Test**: Index `fixtures/markdown/footnotes.md` with `footnotes: attach`, search for the distinctive token of a note, and get the chunk of its call.

**Acceptance Scenarios**:

1. **Given** a page where a paragraph calls `[^shared]` and the definition sits at the end of the section, **When** the page is chunked with `footnotes: attach`, **Then** the chunk of the paragraph ends with a `Notes:` trailer that holds the text of `[^shared]` [FR-001, FR-002].
2. **Given** a note called from two sections, **When** the page is chunked with `footnotes: attach`, **Then** both chunks hold the note [FR-002].
3. **Given** a note called twice in one chunk, **When** the page is chunked with `footnotes: attach`, **Then** the trailer holds it once [FR-002].
4. **Given** a note that calls another note, **When** the page is chunked with `footnotes: attach`, **Then** the trailer holds both notes [FR-003].
5. **Given** a call in a heading, **When** the page is chunked with `footnotes: attach`, **Then** every chunk of that section holds the note [FR-003].
6. **Given** a section made only of definitions of called notes, **When** the page is chunked with `footnotes: attach`, **Then** no chunk is produced for that section [FR-001].
7. **Given** a call with no definition, a definition with no call, and a call inside fenced code, **When** the page is chunked with `footnotes: attach`, **Then** the call is left as written, the definition stays where it is written, and the code call adds no note [FR-004].
8. **Given** a note longer than `note_words`, **When** the page is chunked with `footnotes: attach`, **Then** the trailer holds its first `note_words` words [FR-005].
9. **Given** any page, **When** it is chunked with `footnotes: keep`, **Then** every definition stays where it is written and no chunk has a `Notes:` trailer [FR-006].

---

### User Story 2 - One chunking setting everywhere (Priority: P1)

The `chunking` section of the manifest is applied wherever Markdown pages are cut: `index`, `annotate` and the question commands, so that contexts, questions and the index all see the same sections and chunks.

**Why this priority**: A setting applied by `index` and not by `annotate` would write contexts for sections that the index does not have.

**Independent Test**: Write a manifest with `footnotes: attach`, run `annotate` with the fake model on the fixture, and check that the notes-only section has no context.

**Acceptance Scenarios**:

1. **Given** a manifest with a `chunking` section, **When** it is loaded, **Then** `footnotes` is `keep` or `attach`, `note_words` a positive integer and `max_depth` an integer from 1 to 6, and an unknown key or a value out of range fails with its path [FR-007].
2. **Given** a manifest with `footnotes: attach`, **When** `annotate` runs on a page with a notes-only section, **Then** no context is written for that section [FR-008].

---

### User Story 3 - Measure footnotes with and without contexts (Priority: P2)

`generate-questions --footnote N` writes questions from a passage that calls a note and from the text of the note. `import-questions --from` copies the questions and the split of another work folder, so that a second chunking is pooled and judged on the same questions. `compare-results` compares two result files of `evaluate-retrieval` on the questions they share.

**Why this priority**: The option should become the default only if a measure on questions written for it says so.

**Independent Test**: With the fake model and the hashing embedder, run the whole path on the fixture for `keep` and `attach`, and get a comparison per stratum.

**Acceptance Scenarios**:

1. **Given** pages with footnotes, **When** `generate-questions --footnote 5` runs, **Then** footnote items are added, each with the chunk of the call and the chunk of the definition as origin, one chunk when they are the same [FR-009].
2. **Given** a work folder with questions and a frozen split, **When** `import-questions --from` it into another work folder, **Then** the items and the split are copied, without pool, grades, golden chunks or origin, and the cached answers of the judge are copied too [FR-010].
3. **Given** two result files, **When** `compare-results` runs, **Then** every condition of both is compared on the items they share, per mode, k and stratum, with a paired bootstrap interval [FR-011].

### Edge Cases

- A definition is indented by up to three spaces; its continuation lines are indented, and a blank line followed by an indented line continues the note.
- Fences are three backticks or tildes, indented by up to three spaces.
- A label is called both in prose and in code: windows holding only the code call also get the note. This is accepted.
- The contextual header prompt stays Anthropic's word for word, so its language is not forced.

## Requirements

### Functional Requirements

- **FR-001**: With `footnotes: attach`, the Markdown chunker MUST remove the definitions of called notes from the body before parsing sections; a section left empty MUST produce no chunk.
- **FR-002**: Each window MUST end with a `Notes:` trailer listing once, in order of first call, `[^label]: text` for every label it calls.
- **FR-003**: A note called by a note in the trailer, and a note called in the heading of the section, MUST be in the trailer.
- **FR-004**: Calls with no definition and definitions with no call MUST be left as written; a call in fenced code MUST NOT count as a call.
- **FR-005**: Each note in a trailer MUST be cut to `note_words` words (default 60); notes MUST NOT count in the word budget of a window.
- **FR-006**: With `footnotes: keep`, chunks MUST be byte-identical to the chunks before this feature.
- **FR-007**: The manifest MUST accept a `chunking` section with `footnotes` (`attach`, the default, or `keep`), `note_words` (positive integer, default 60) and `max_depth` (the deepest heading that opens a section, from 1 to 6, default 3).
- **FR-008**: `index`, `annotate`, `generate-questions`, `pool-passages`, `judge-passages` and `audit-judge` MUST cut pages with the `chunking` section of the manifest.
- **FR-009**: `generate-questions --footnote N` MUST write questions with the prompt `query-footnote`, from chunks cut with `footnotes: keep`, in the language of the passage.
- **FR-010**: `import-questions --from WORK` MUST copy the items and the frozen split of another work folder, and reset their pool, grades, golden chunks and origin. It MUST also copy the cached answers of the judge, keeping those already in the target, so that a passage both chunkings share is judged once.
- **FR-011**: `compare-results BASE OTHER` MUST compare each shared condition on the shared items with a paired bootstrap interval and a sign-flip test.

### Key Entities

- **Footnote**: a `[^label]` call and its `[^label]:` definition.
- **Trailer**: the `Notes:` block appended to a chunk.
- **Footnote item**: a validation item of stratum `footnote`.

## Success Criteria

### Measurable Outcomes

- **SC-001**: On `fixtures/markdown/footnotes.md` with `footnotes: attach`, a search for each note token returns, first, a chunk that calls the note.
- **SC-002**: The 2x2 measure on the chapters of *Homo sapiens var. hortus* reports, per stratum, the difference of Pass@10 with its 95% interval.

## Assumptions

- Footnotes follow the GFM syntax.
- Questions of the footnote stratum are generated once, from `keep` chunks, and reused for `attach`.
