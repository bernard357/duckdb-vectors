---

description: "Tasks for the offline Windows installer of #114"
---

# Tasks: An all-inclusive Windows installer that runs offline

**Input**: Design documents from `specs/114-windows-installer/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md)

**Tests**: included: the repository works test first (AGENTS.md); new tests enter with a `wip` mark and run with `make test-wip`, with the network blocked and the `hashing` embedder or stubbed ONNX sessions and downloaders.

**Organization**: by user story. US2, US3 and US4 are code changes that work on every OS; US1 and US5 package them for Windows and wait for #111.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story of spec.md the task serves

## Phase 1: Setup

- [X] T001 Register the markers `FR-085` to `FR-105` as "requirement N of specs/114-windows-installer/spec.md" under `[tool.pytest.ini_options] markers` in `pyproject.toml`
- [X] T002 Run `speckit.agent-bdd.draft` on spec.md, one feature file per story that runs off Windows: `features/a-missing-model-fails-at-once.feature` (US2), `features/a-model-is-fetched-for-an-offline-machine.feature` (US3) and `features/a-long-window-model-embeds-long-chunks.feature` (US4), tagged `@FR-xxx`; US1 and US5 run on Windows only and stay out of `features/`
- [X] T003 Run `speckit.agent-bdd.scaffold` on the three feature files, writing the steps to `tests/test_features_windows_installer.py` with `pytestmark = pytest.mark.wip`, and a `# TODO` for any unclear step

---

## Phase 2: Foundational (blocks every story)

- [X] T004 Write tests in `tests/test_duckdb_vectors_config.py` (`wip`) for the two settings of data-model.md `Settings.models_folder` and `Settings.offline`: environment over manifest over default, a relative folder resolved against the manifest folder, and the boolean words of `_TRUE` and `_FALSE`
- [X] T005 Add `models_folder: str | None` and `offline: bool` to `EmbeddingsConfig` in `src/duckdb_vectors/manifest.py`, and their entries to `SETTING_KEYS` and `Settings` in `src/duckdb_vectors/config.py`, per data-model.md `Settings` (depends on T004)
- [X] T006 Add `ModelNotAvailableError(LookupError)` to `src/duckdb_vectors/embedders/base.py`, with the fields and message of data-model.md `ModelNotAvailableError.model`, `.folder`, `.missing` and the text of contracts/cli.md "Offline behaviour"
- [X] T007 Pass the model folder and the offline mode from `Settings` through `resolve_embedder` to the `local:` and `huggingface:` factories in `src/duckdb_vectors/embedders/registry.py`, leaving `hashing` and `bedrock:` unchanged (depends on T005)

**Checkpoint**: settings resolve and reach the factories; no behaviour change yet.

---

## Phase 3: User Story 2 - A missing model fails at once, with a clear message (Priority: P1) 🎯 MVP

**Goal**: both backends read one model folder, and offline mode turns a missing model into an immediate, named error (FR-092, FR-093).

**Independent Test**: with the network blocked, a model in a folder loads offline; a missing one fails in under 5 seconds naming the model and the folder.

### Tests for User Story 2

- [X] T008 [P] [US2] Write tests in `tests/test_duckdb_vectors_embedders.py` (`wip`) for `FastembedEmbedder`: `cache_dir` and `local_files_only` reach `TextEmbedding` (stubbed), and a lookup failure becomes `ModelNotAvailableError` naming the model and folder (research R2, R3)
- [X] T009 [P] [US2] Write tests in `tests/test_duckdb_vectors_embedders.py` (`wip`) for `HuggingFaceEmbedder`: `snapshot_download` gets `cache_dir` and `local_files_only` (stubbed), the process environment left unchanged, a partial snapshot names its first missing file (data-model.md `ModelNotAvailableError.missing`), and no socket is opened
- [X] T010 [US2] Bind the steps of `features/a-missing-model-fails-at-once.feature` in `tests/test_features_windows_installer.py`

### Implementation for User Story 2

- [X] T011 [P] [US2] Add `cache_dir` and `local_files_only` to `FastembedEmbedder` in `src/duckdb_vectors/embedders/fastembed.py`, catching the library's lookup errors into `ModelNotAvailableError` (depends on T006, T008)
- [X] T012 [P] [US2] Add `cache_dir` and `local_files_only` to `HuggingFaceEmbedder._snapshot_dir` in `src/duckdb_vectors/embedders/huggingface.py`, and raising `ModelNotAvailableError` (depends on T006, T009)
- [X] T013 [US2] Make the CLI exit 1 with the message of `ModelNotAvailableError` and no traceback in `src/duckdb_vectors/cli/_common.py`, and the MCP server report it as a tool error in `src/duckdb_vectors/mcp_server.py` (depends on T011, T012)

**Checkpoint**: quickstart.md step 3 passes on macOS.

---

## Phase 4: User Story 3 - Fetch a model on a connected machine (Priority: P2)

**Goal**: `duckdb-vectors fetch-models MODEL ... --to DIR` fills a model folder that US2 reads (FR-095, FR-096).

**Independent Test**: with a stubbed downloader, fetch into a temporary folder, then load from it offline with the network blocked.

### Tests for User Story 3

- [X] T014 [P] [US3] Write tests in `tests/test_duckdb_vectors_cli.py` (`wip`) for `fetch-models` per contracts/cli.md: one JSON object per model, files skipped when present, the offline mode ignored, `hashing` and `bedrock:` refused with exit 1, an unknown model named with exit 1
- [X] T015 [US3] Bind the steps of `features/a-model-is-fetched-for-an-offline-machine.feature` in `tests/test_features_windows_installer.py`

### Implementation for User Story 3

- [X] T016 [US3] Add a `fetch()` method to `FastembedEmbedder` and `HuggingFaceEmbedder` that downloads into a given folder and returns the files written, in `src/duckdb_vectors/embedders/fastembed.py` and `src/duckdb_vectors/embedders/huggingface.py`, including each model's licence file (depends on T011, T012)
- [X] T017 [US3] Add the flat `fetch-models` command to `src/duckdb_vectors/cli/manage.py`, per contracts/cli.md and research R10 (depends on T014, T016)

**Checkpoint**: quickstart.md step 2 passes with potion on macOS.

---

## Phase 5: User Story 4 - A long-window model for long chunks (Priority: P2)

**Goal**: `huggingface:onnx-community/embeddinggemma-2-ONNX` works with its prompts, a 2,048-token window, 256 dimensions and batches of 8, downloading only the q8 text model (FR-096 to FR-101).

**Independent Test**: with a stubbed ONNX session and tokenizer, check feeds, prompts, window, batch size and output size.

### Tests for User Story 4

- [X] T018 [P] [US4] Write tests in `tests/test_duckdb_vectors_embedders.py` (`wip`) for the options of data-model.md `HuggingFaceEmbedder.onnx_file`, `.query_prompt`, `.passage_prompt`, `.max_length`, `.dimensions`, `.batch_size`: `allow_patterns` limited to the file, its data and the tokenizer files; prompts on queries and passages; truncation at 2,048; vectors of 256 at unit length; at most 8 texts per session run; empty `(0, width)` feeds for `*_features` inputs; the catalogue filling the options and explicit arguments winning; a model identifier that includes the dimensions
- [X] T019 [US4] Bind the steps of `features/a-long-window-model-embeds-long-chunks.feature` in `tests/test_features_windows_installer.py`

### Implementation for User Story 4

- [X] T020 [US4] Add the options and `_KNOWN_MODELS` to `HuggingFaceEmbedder` in `src/duckdb_vectors/embedders/huggingface.py`, per research R4 and data-model.md `HuggingFaceEmbedder`, promoting the working code of `tmp/embedder-2k/bench_backends.py` (depends on T012, T018)
- [X] T021 [US4] Add the token window of EmbeddingGemma 2 to the catalogue of `src/duckdb_vectors/tag_stats.py`, next to the 2,048 of embeddinggemma
- [ ] T022 [US4] Score EmbeddingGemma 2 against potion on the full HSVH reference set (511 questions) with `evaluate-campaign`, and post the results on #114 (FR-101, SC-006); stop before US1 if it fails more often than potion in vector mode

**Checkpoint**: quickstart.md step 2 passes with EmbeddingGemma 2; FR-101 results are on #114.

---

## Phase 6: User Story 1 - Install once, search offline (Priority: P1)

**Goal**: one per-user MSI with both models runs `duckdb-vectors` as a CLI and MCP server with no network (FR-085 to FR-091, FR-094). Starts once #111 has landed.

**Independent Test**: quickstart.md step 5 on a clean VM.

- [X] T023 [US1] Rename the app of `src/windows_installer/pyproject.toml` and its source package from `dvspike` to `duckdb-vectors-app` (package `duckdb_vectors_app`), a name that does not shadow `duckdb_vectors`, and pass `prog_name="duckdb-vectors"` to Typer in its `__main__.py` (research R5)
- [X] T024 [US1] Make the entry point default the model folder to its bundled `models/` and the offline mode on, unless the user set either, through `use_bundled_models()` in `src/duckdb_vectors/config.py`, called from `src/windows_installer/src/duckdb_vectors_app/__main__.py`, and ignore `src/windows_installer/src/*/models/` in `.gitignore` (FR-094, research R7)
- [X] T025 [US1] Install the stub as `duckdb-vectors.exe` and put the install folder on the user's `PATH`: Briefcase's own template already adds the folder to the `PATH` of a per-user console app, so `scripts/prepare_windows_bundle.py` copies `duckdb-vectors-app.exe` to `duckdb-vectors.exe` between `briefcase build` and `briefcase package`, with no template override (research R5)
- [X] T026 [US1] Copy the Visual C++ runtime DLLs that the built app lacks from the build machine's `System32` into the app folder, in `scripts/prepare_windows_bundle.py`, which also flattens the hub cache of the bundled models so each file ships once (research R6)

**Checkpoint**: a hand-run build installs, `duckdb-vectors --help` works from a new terminal, and the self-check passes.

---

## Phase 7: User Story 5 - Every release carries the installer (Priority: P3)

**Goal**: each `vYYMMDD` tag gets a checked MSI on its GitHub release (FR-102 to FR-104).

**Independent Test**: quickstart.md step 4.

- [X] T027 [US5] Write `.github/workflows/deploy-windows.yml` per research R9: on `v*` tags and by hand, build the wheel, run `fetch-models` for both models into the app's `models/`, run `scripts/prepare_windows_bundle.py`, package with `-C version=YY.MM.DD` (research R8), install per user, run the self-check, `index` and `search` on `fixtures/pdf/`, and `gh release upload` the MSI (depends on T017, T023 to T026)
- [X] T028 [US5] Remove `.github/workflows/spike-windows-msi.yml`
- [X] T029 [US5] Run `deploy-windows.yml` by hand on `main` and check every step and the MSI size (SC-004)

---

## Phase 8: Polish & Cross-Cutting Concerns

- [ ] T030 [P] Write `documentation/setup-windows-offline-procedure.md` with its description, sidebar entry and word budget: download, install, first index and search, MCP client configuration with `duckdb-vectors mcp --index`, the model folder, the offline mode, `fetch-models`, and the SmartScreen warning of an unsigned MSI (FR-105)
- [X] T031 [P] Document `embeddings.models_folder`, `embeddings.offline` and their environment variables in `documentation/configuration-reference.md`
- [X] T032 [P] Document the `huggingface:` options and EmbeddingGemma 2 in `documentation/embedders-reference.md`, and `fetch-models` in `documentation/duckdb-vectors-guide.md`
- [X] T033 Record the installer, `fetch-models`, the offline mode and EmbeddingGemma 2 under `## Unreleased` in `CHANGES.md`
- [X] T034 Run quickstart.md steps 1 to 3 on macOS as the end-to-end check
- [ ] T035 On a clean Windows VM with the network off, no Visual C++ redistributable, as a standard user, run quickstart.md step 5 and post the outcome on #114 (SC-001, SC-002)
- [X] T036 Run `make lint`
- [X] T037 Run `make test-wip`, then remove every `wip` mark from `tests/`
- [X] T038 Run `make test` and `make build-documentation`

---

## Dependencies & Execution Order

- **Setup (T001 to T003)** first.
- **Foundational (T004 to T007)** blocks every story.
- **US2 (T008 to T013)** is the MVP and blocks US3 and US4, which extend the same backends.
- **US3 (T014 to T017)** and **US4 (T018 to T022)** can run side by side after US2; they touch the same two backend files, so take them one at a time or in separate commits.
- **US1 (T023 to T026)** waits for #111 and for T022's go.
- **US5 (T027 to T029)** waits for US1 and US3.
- **Polish (T030 to T038)**: documentation can start after US3; the VM check needs a built MSI.

## Parallel Example

```text
T008 and T009 (tests of the two backends, separate test functions)
T011 and T012 (the two backend modules)
T030, T031 and T032 (three documentation pages)
```

## Implementation Strategy

1. MVP: Setup, Foundational and US2, so the package already works offline from a model folder on any OS; release it on its own.
2. Add US3 (`fetch-models`), then US4, and post the HSVH score before bundling.
3. After #111, add US1 and US5, then the VM check and the documentation.
