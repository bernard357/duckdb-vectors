# Feature Specification: Flat CLI and Knowledge-Base Manifest

**Feature Branch**: `98-flat-cli-manifest`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #98 (primary), #35, #36; release v261130; `documentation/cli-reference.md`, `documentation/manifest-reference.md`, `documentation/configuration-reference.md`

## User Scenarios & Testing

### User Story 1 - One flat command covers the knowledge base's life (Priority: P1)

`duckdb-vectors` exposes 19 commands in workflow order — `init`, `config`, `status`, `index`, `search`, `tags`, `mcp`, `annotate`, `move-tags-to-sidematter`, `move-tags-to-frontmatter`, the question workflow (`generate-questions`, `import-questions`, `split-questions`, `pool-passages`, `judge-passages`, `audit-judge`, `score-audit`, `evaluate-retrieval`) — each doing one thing; `--help` lists them, `<command> --help` their options, `--version` the tag-derived version (#35, #36).

**Why this priority**: It replaced scattered `make kb-*` targets and script wrappers with one stable, documented surface.

**Independent Test**: From a fresh folder: `init → annotate → index → search → status` runs the full life with no other tool.

**Acceptance Scenarios**:

1. **Given** a folder, **When** `init` runs, **Then** it writes a commented `.duckdb-vectors.yaml` (schema modeline, `pages: .`, default model, pre-filled `tags.fields`, commented `annotation` and `batch` blocks), runs no model, downloads nothing, and refuses to overwrite without `--force`.
2. **Given** a knowledge base, **When** `status` runs, **Then** it reports where the base stands and the next command — "what `git status` is to a repository".

---

### User Story 2 - Settings live once, in the manifest (Priority: P2)

The optional `.duckdb-vectors.yaml` holds the knowledge base's settings, validated by pydantic models, with `${VAR}` substitution, a refusal of literal secrets in `_api_key`/`_token` keys, and a published JSON Schema (`config --schema`). Resolution: `--manifest`, then `DUCKDB_VECTORS_MANIFEST`, then a walk up from the current folder.

**Why this priority**: One home for settings is what makes every command's behavior reproducible.

**Independent Test**: `config` prints every resolved value and its origin: flag, environment, manifest or default.

**Acceptance Scenarios**:

1. **Given** precedence, **When** a flag and the manifest disagree, **Then** flag wins over environment, which wins over manifest, which wins over default.
2. **Given** a literal key in `bedrock_api_key`, **When** any command reads the manifest, **Then** it exits 2 naming the key.

---

### User Story 3 - Renames without breakage (Priority: P3)

`--database`/`--embeddings` replace `--db`/`--backend`, `status` absorbs `report`, `local:`/`huggingface:` replace `fastembed:`/`hf:` — the old names stay one release as hidden aliases or accepted prefixes, recording the same model identifier so no index re-embeds (#98).

**Why this priority**: The CLI is public API; a clean rename protects downstream scripts.

**Independent Test**: Run `duckdb-vectors report` — it works, undocumented; the stored model id is identical before and after an `hf:`→`huggingface:` switch.

### Edge Cases

- Exit codes are contractual: 0 done, 1 stale `annotate --check` or `move-tags-*` collision, 2 invalid usage/manifest/settings/missing extra, 3 batch jobs pending.
- The manifest, work folder (`.duckdb-vectors/`) and database file are never indexed.
- No manifest is valid: every command falls back to flags, environment and defaults.

## Requirements

### Functional Requirements

- **FR-001**: System MUST provide one flat command line (no sub-command nesting) driving the whole workflow.
- **FR-002**: System MUST validate the manifest with pydantic models and publish its JSON Schema.
- **FR-003**: System MUST refuse literal secrets in `_api_key`/`_token` manifest keys.
- **FR-004**: System MUST document the precedence flag → environment → manifest → default everywhere settings appear.
- **FR-005**: Renamed flags MUST keep hidden aliases for one release before removal.

### Key Entities

- **Manifest**: `.duckdb-vectors.yaml` — pages, database, embeddings, tags, annotation, batch sections.
- **Work folder**: `.duckdb-vectors/` holding question sets, results and caches.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Every former `make kb-*` action has a named CLI replacement (mapping table in `cli-reference`).
- **SC-002**: `config` explains the origin of every active value for any knowledge base.

## Assumptions

- Bedrock batch semantics (status 3 loop) are specified in `901-bedrock-batch`.
- Question workflow commands are the surface of `65-retrieval-evaluation`.
