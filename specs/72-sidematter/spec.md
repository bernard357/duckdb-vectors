# Feature Specification: Sidematter

**Feature Branch**: `72-sidematter`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #72 (primary), #73, #99 (fix shipped as `a56ee08`, issue open); releases v261127 … v261130; `documentation/tags-reference.md`

## User Scenarios & Testing

### User Story 1 - Produced metadata beside the document (Priority: P1)

Machine-written metadata (contexts, tags, the skip fingerprint) lives in `<document>.sidematter.yaml` next to the source, merged into the metadata of its chunks by the Markdown and PDF chunkers; native metadata wins on collision; the document itself stays byte-for-byte untouched.

**Why this priority**: It separates hand-written front matter from model output — the ownership rule the tagging ladder depends on.

**Independent Test**: Add tags to a page's sidematter, re-index, search; the chunk carries the merged metadata, the source file's checksum is unchanged.

**Acceptance Scenarios**:

1. **Given** a PDF, **When** tagged, **Then** per-page entries sit under `pages.<n>.retrieval.context` and document tags under `retrieval`, with a `crc` of the file bytes (#73).
2. **Given** the same key in front matter and sidematter, **When** merged, **Then** the native value wins.

---

### User Story 2 - Move tags between the two homes (Priority: P2)

`move-tags-to-sidematter` and `move-tags-to-frontmatter` migrate the generated keys (`retrieval`, `sections`, `crc`) across folders, `--dry-run` writes nothing, and a collision leaves that page unchanged with exit 1.

**Why this priority**: Teams flip between "everything in the file" and "keep the source clean"; both layouts must be one command apart.

**Independent Test**: Move out, move back, diff the tree against a snapshot — content-equivalent.

### Edge Cases

- A sidematter file with no matching document is ignored at index time.
- Keys must resolve to chunk slugs after normalizing to letters/digits: `skill-md-only` finds `skill.md-only`, `duckdb-s3` finds `duckdbs3` (#99's fix, shipped Unreleased); still-unmatched keys report once per document with a count, not a warning each.
- Corrupt YAML names the file and fails the page, never the whole run silently.

## Requirements

### Functional Requirements

- **FR-001**: Chunkers MUST merge `<document>.sidematter.yaml` into chunk metadata with native-first precedence.
- **FR-002**: `annotate` and the tagging scripts MUST write to sidematter by default (`--write-to frontmatter` keeps the old target).
- **FR-003**: The reserved keys `retrieval`, `sections`, `crc` MUST be defined once, in `tags-reference`.
- **FR-004**: `annotate` MUST maintain a top-level `crc` (CRC32 of the body) so unchanged pages skip re-tagging, honored by `--force` override and `--check`.
- **FR-005**: Both `move-tags-to-*` commands MUST be idempotent and collision-safe (exit 1 on collision).

### Key Entities

- **Sidematter file**: `<document>.sidematter.yaml`; the produced-metadata home.
- **Reserved keys**: `retrieval` (document-level), `sections`/`pages.<n>` (section-level), `crc` (fingerprint).

## Success Criteria

### Measurable Outcomes

- **SC-001**: Indexing a fully sidemattered corpus leaves every source document byte-identical.
- **SC-002**: A second `annotate` pass on an unchanged tree makes zero model calls (`crc` skip).

## Assumptions

- Human-written curation stays in front matter; sidematter holds model output (the ownership split in `tags-reference`).
- Tag consumption at embedding time is `64-tagged-retrieval`; issue #99 confirms the slug-matching contract above.
