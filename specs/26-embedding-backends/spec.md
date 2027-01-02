# Feature Specification: Embedding Backends

**Feature Branch**: `26-embedding-backends`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #26 (primary), #37, #38, #39, #40, #41, #10; releases v261019 … v261130; `documentation/embedders-reference.md`

## User Scenarios & Testing

### User Story 1 - Pick a model off a ladder, offline (Priority: P1)

`local:<model>` runs a bundled ONNX model through fastembed with no torch: a 256/384/768/1024 multilingual ladder plus English `bge` tiers, chosen by string; the default is `local:minishlab/potion-multilingual-128M` (256-dim).

**Why this priority**: The default path must work on a laptop with one pip install — the product claim of frugality.

**Independent Test**: `duckdb-vectors index` with no config embeds at 256-dim; switching the string to a 1024-dim tier re-embeds and reports the new dimension.

**Acceptance Scenarios**:

1. **Given** a bare name `hashing`, **When** resolved, **Then** the deterministic test embedder loads with no download.
2. **Given** any configured model string, **When** stored, **Then** the etag records the model identifier, so switching models re-embeds and switching back reuses.

---

### User Story 2 - Load any Hugging Face ONNX embedder (Priority: P2)

`huggingface:<repo-id>` loads the large majority of ONNX embedding exports (#38): simple encoders, external-data ONNX (sibling `model.onnx_data`), decoder-style graphs (synthesized `position_ids`, empty KV-cache, e.g. Qwen3-Embedding), and full-pipeline exports exposing a baked-in `sentence_embedding` output, which the loader prefers over re-pooling the backbone (#40).

**Why this priority**: The escape hatch from bundled models to frontier open ones, without a new runtime.

**Independent Test**: Opt-in `model`-marker tests download `huggingface:onnx-community/Qwen3-Embedding-0.6B-ONNX` and `embedd...gemma-300m-ONNX` and embed a sentence end to end (#37).

**Acceptance Scenarios**:

1. **Given** a gated repository, **When** `huggingface_token` is set, **Then** the download authenticates.
2. **Given** an export with a `sentence_embedding` output, **When** loaded, **Then** pooling is skipped and its vectors are used.

---

### User Story 3 - Cloud embeddings through Bedrock (Priority: P3)

`bedrock:<model>` (e.g. `bedrock:titan`, `bedrock:cohere.embed-multilingual-v3`) runs Amazon Bedrock with `bedrock_region` / `bedrock_profile`, the `bedrock` extra, and an injectable boto3 session; batch mode is in `901-bedrock-batch`.

**Why this priority**: Teams already on Bedrock embed with their own credentials and quota.

**Independent Test**: With credentials present, index a folder with `--embeddings bedrock:titan`; vectors match the model's dimension.

### Edge Cases

- Former prefixes `fastembed:` and `hf:` stay accepted as aliases resolving to the same embedder and the same recorded model id — no re-embedding (#98 renames).
- `openai:` is reserved and not implemented; resolving it is an invalid-settings error.
- A model that only ships a tokenizer without an embedding output fails with a named error at load, not mid-index.

## Requirements

### Functional Requirements

- **FR-001**: System MUST resolve embedders from a `prefix:model` string through an extensible registry (#26).
- **FR-002**: Contributors MUST be able to register a new backend without touching core code.
- **FR-003**: The `huggingface:` loader MUST handle the four ONNX graph shapes above (#38, #40).
- **FR-004**: Every boto-dependent function MUST accept an optional boto3 `session`.
- **FR-005**: The recorded model identifier MUST govern vector reuse across runs.
- **FR-006**: The default model MUST give the vectors that ONNX Runtime gives with the same table, within 1e-6 (#195).
- **FR-007**: The default model MUST leave its table on disk and read the rows that a text needs, with one tokenizer in memory (#195).
- **FR-008**: When the files of the default model have another form than the one expected, the system MUST run them with fastembed (#195).
- **FR-009**: The default model already in the cache of a former release MUST be used with no download, offline included (#195).
- **FR-010**: The default model in use MUST NOT prevent an installer from moving or removing its file, on Windows too (#195).

### Key Entities

- **Embedder**: registry entry producing vectors for text at a stated dimension.
- **Model identifier**: the string stored in the database etag prefix; stable across alias renames.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Per-model latency and relevance are measured rows in the performance workbook (#39, #41).
- **SC-002**: An index built under `hf:` reads unchanged under `huggingface:` with zero re-embedding.
- **SC-003**: A search with the default model runs in a Linux container limited to 1 GB of memory (#195).

## Assumptions

- Brute-force similarity is fine at target scale; no ANN index is planned (`1-core-hybrid-search`).
- Downloaded weights live in a local cache, out of the repository.
