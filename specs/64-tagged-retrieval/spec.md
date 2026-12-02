# Feature Specification: Tagged Retrieval

**Feature Branch**: `64-tagged-retrieval`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #64 (primary), #66, #70, #71, #75; releases v261119 … v261130; `documentation/tagged-retrieval-workbook.md`, `documentation/tags-reference.md`, `documentation/generate-contextual-tags-procedure.md`, `documentation/project-tags-in-embeddings-procedure.md`, `documentation/troubleshoot-retrieval-procedure.md`

## User Scenarios & Testing

### User Story 1 - Project front matter tags into the embedding (Priority: P1)

Tags projected by JSONPath from a document's front matter (`tags.fields`, `--tag-field "title: $.document.title"`) prefix the chunk text at embedding time, optionally matched in the keyword index too (`tag_bm25`, `--tag-bm25`). Stored and returned text stays raw; only changed prefixes re-embed; an index built without tags is unchanged.

**Why this priority**: The zero-cost rung of the retrieval ladder: metadata the corpus already has, made to help search.

**Independent Test**: Index with and without a tag field on the same corpus; the untagged vectors are byte-identical and only the tagged prefixes differ.

**Acceptance Scenarios**:

1. **Given** `--tag-field title:$.document.title`, **When** embedding, **Then** every chunk's embedded text carries the projected title prefix while `search` returns the raw text.
2. **Given** the reserved keys (`document.title`, `document.path`, `section.headings`), **When** projected, **Then** they work with no authoring at all (#75's free tags).

---

### User Story 2 - Generate contextual tags with a model (Priority: P2)

`annotate` writes the context of every Markdown section and every PDF page into sidematter, using `annotation.model` (`bedrock:`, `anthropic:`, `openai:`, with `openai_base_url` for compatible servers); a top-level `crc` skips unchanged pages and `--check` lists stale ones with no model call (#70, #71).

**Why this priority**: Context tags reproduce Anthropic's contextual retrieval offline and are the measured second rung of the ladder.

**Independent Test**: Edit one section; `annotate --check` names exactly that page as stale; a full `annotate` refreshes it alone.

**Acceptance Scenarios**:

1. **Given** generated keys under the reserved `retrieval` name (#66, renamed from `llm`), **When** re-running `annotate`, **Then** unchanged pages are skipped by `crc` and the file is idempotent.
2. **Given** a stale tree in CI, **When** `annotate --check` runs, **Then** it exits 1 naming the pages (#71).

---

### User Story 3 - Tell effective tags from decorative ones (Priority: P3)

`duckdb-vectors tags` reports per tag: coverage, cardinality, entropy, documents per value, embedding separation — with an effective/decorative verdict; `--queries FILE` also checks that queries actually use the values (#64).

**Why this priority**: Without measurement, tags accrete as noise; this is the audit rung.

**Independent Test**: Feed a corpus with one decorative tag; its verdict is `decorative`, the useful one `effective`.

### Edge Cases

- A JSONPath that matches nothing yields an empty projection for that tag — reported, never crash.
- Section-key slugs resolve through the sidematter normalization (`72-sidematter`).
- Generated tags for PDFs land in sidematter pages keys; the PDF bytes never change (#73).

## Requirements

### Functional Requirements

- **FR-001**: System MUST project configured JSONPath tags into the embedded text, never the stored text.
- **FR-002**: System MUST keep vector reuse correct when tag prefixes change (re-embed only differences).
- **FR-003**: `annotate` MUST write section/page contexts and derived tags to sidematter by default.
- **FR-004**: `annotate --check` MUST detect stale entries via `crc` and per-section fingerprints with zero model calls (#71).
- **FR-005**: `tags` MUST report the quality metrics above and a verdict per tag set.
- **FR-006**: The retrieval troubleshooting procedure MUST order the four layers by cost, tags included.

### Key Entities

- **Tag field**: name + JSONPath spec (`tags.fields`, `--tag-field`).
- **Context**: per-section or per-page generated sentence(s) embedded with the chunk.
- **Verdict**: effective vs decorative, from coverage/entropy/separation/query-usage.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Gains (and limits) of each tag set are measured on the project's own corpora (results workbook, four corpora, v261119).
- **SC-002**: A fully tagged corpus re-tags zero model calls when untouched.

## Assumptions

- Question-based measurement of tag value is `65-retrieval-evaluation`; sidematter is `72-sidematter`.
- Page-level tag classification was measured and removed (no measurable gain, v261130) — out of scope.
