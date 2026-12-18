# Tasks: Fast network ingestion

**Input**: Design documents from `specs/151-network-ingestion-speedup/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Required by the project conventions (AGENTS.md, constitution IV) and by the spec's success criteria, which are tests. Each test task is written first and must fail before its implementation task.

**Organization**: Tasks are grouped by user story so each one is independently implementable and testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Exact file paths are in each description.

## Path Conventions

Single project: `src/duckdb_vectors/`, `tests/`, `features/` at the repository root.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm the baseline before touching the walk.

- [x] T001 [P] Run `UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_indexer.py tests/test_duckdb_vectors_indexing.py tests/test_duckdb_vectors_chunkers.py` and record the passing baseline.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The capability flag, the composite resolver and the worker option that every story builds on.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [x] T002 [P] Declare `parallel_safe: bool = False` on the `Chunker` protocol in `src/duckdb_vectors/chunkers/base.py` and on `FilesystemChunker` in `src/duckdb_vectors/chunkers/filesystem.py` (`data-model.md` `Chunker capability.parallel_safe`).
- [x] T003 [P] Add `resolve(path)` to `CompositeChunker` in `src/duckdb_vectors/chunkers/composite.py`, returning the first sub-chunker that claims the path, and use it from `chunk_file` so `_active` has a single owner.
- [x] T004 [P] Add `workers: int = 16` to `index_folder` in `src/duckdb_vectors/indexer.py` and reject a value below 1 with `ValueError` (`data-model.md` `In-flight window.workers`).
- [x] T005 [P] Add the test doubles to `tests/test_duckdb_vectors_chunkers.py` - a hook/thread-recording chunker, a slow chunker and a counting wrapper - with `pytestmark = pytest.mark.wip`.

**Checkpoint**: Foundation ready.

---

## Phase 3: User Story 1 - One pass over the share (Priority: P1) 🎯 MVP

**Goal**: One listing per run, one directory read per directory, one sniff per candidate.

**Independent Test**: Index a folder with a spy on the listing and a wrapper on `Path.open`; the listing runs once and each candidate is sniffed once.

### Tests for User Story 1

- [x] T006 [P] [US1] Test that `index_folder` computes the handled-file list once, spying on `FilesystemChunker.files`, in `tests/test_duckdb_vectors_indexer.py`.
- [x] T007 [P] [US1] Test that each directory is scanned once and the result order equals the old `sorted(glob)` order on `fixtures/chunker_tree`, in `tests/test_duckdb_vectors_indexing.py`.
- [x] T008 [P] [US1] Test that a kept candidate is opened once for the sniff and once for chunking, never twice for the sniff, in `tests/test_duckdb_vectors_indexing.py`.

### Implementation for User Story 1

- [x] T009 [US1] Replace the `glob` listing in `RepositoryWalk` / `FilesystemChunker.files` with a recursive `os.scandir` walk that keeps the sorted order, in `src/duckdb_vectors/indexing.py` and `src/duckdb_vectors/chunkers/filesystem.py`.
- [x] T010 [US1] Reuse one `stat` between the size cap and the binary sniff in `RepositoryWalk.content_reason`, in `src/duckdb_vectors/indexing.py`.
- [x] T011 [US1] Reuse the walk entries for the orphan check instead of a second glob, in `src/duckdb_vectors/chunkers/sidematter.py` and `src/duckdb_vectors/chunkers/filesystem.py`.
- [x] T012 [US1] Compute the list once in `index_folder`, remove the second walk from `_count_files`, and pass the list to `chunk_folder` (`data-model.md` `Handled-file list.paths`), in `src/duckdb_vectors/indexer.py` and `src/duckdb_vectors/chunkers/filesystem.py`.
- [x] T013 [US1] Run `make test-wip` and remove the US1 `wip` marks from `tests/test_duckdb_vectors_indexing.py`, `tests/test_duckdb_vectors_indexer.py` and `tests/test_duckdb_vectors_chunkers.py`.

**Checkpoint**: User Story 1 is fully functional and testable on its own.

---

## Phase 4: User Story 2 - Reads overlap with processing (Priority: P1)

**Goal**: A bounded, order-preserving window of files read and chunked ahead of the consumer.

**Independent Test**: Index with 1 and 4 workers; identical chunks, and the in-flight count never exceeds the bound.

### Tests for User Story 2

- [x] T014 [P] [US2] Test that 1 worker and 4 workers produce the same chunk sequence, in `tests/test_duckdb_vectors_chunkers.py`.
- [x] T015 [P] [US2] Test that in-flight files never exceed `workers` with a blocking chunker (`data-model.md` `In-flight window.futures`), in `tests/test_duckdb_vectors_chunkers.py`.
- [x] T016 [P] [US2] Test that a worker exception is logged, counted `unreadable`, and the run continues, in `tests/test_duckdb_vectors_chunkers.py`.
- [x] T017 [P] [US2] Row-identity test: `index_folder` with 1 and 16 workers into two stores yields the same rows, in `tests/test_duckdb_vectors_indexer.py`.

### Implementation for User Story 2

- [x] T018 [US2] Implement the ordered bounded pipeline in `FilesystemChunker.chunk_folder` (`data-model.md` `In-flight window.budget`), in `src/duckdb_vectors/chunkers/filesystem.py`: submit up to `workers` files, consume futures in submission order, keep hooks and `_files_seen` on the main thread.
- [x] T019 [US2] Resolve the owning chunker on the main thread and derive `chunk_id` from it; never write `CompositeChunker._active` from a worker, in `src/duckdb_vectors/chunkers/composite.py`.
- [x] T020 [US2] Set `parallel_safe = True` on the audited text, Markdown and code chunkers, in `src/duckdb_vectors/chunkers/text.py`, `src/duckdb_vectors/chunkers/markdown.py` and `src/duckdb_vectors/chunkers/code.py`.
- [x] T021 [US2] Thread `workers` through `chunk_folder` and `index_folder`, and expose `--workers` on `duckdb-vectors index` (`src/duckdb_vectors/cli/knowledge.py`) and `workers` on the MCP `index` tool (`src/duckdb_vectors/mcp_server.py`), default 16, reject 0.
- [x] T022 [P] [US2] Test `--workers` forwarding and the rejection of 0, in `tests/test_duckdb_vectors_cli.py`.
- [x] T023 [P] [US2] Test the MCP `index` tool's `workers` input, in `tests/test_duckdb_vectors_mcp_server.py`.
- [x] T024 [US2] Run `make test-wip` and remove the US2 `wip` marks from `tests/test_duckdb_vectors_chunkers.py`, `tests/test_duckdb_vectors_indexer.py`, `tests/test_duckdb_vectors_cli.py` and `tests/test_duckdb_vectors_mcp_server.py`.

**Checkpoint**: User Stories 1 and 2 both work independently.

---

## Phase 5: User Story 3 - Same results and hooks (Priority: P2)

**Goal**: Concurrency never changes the chunk stream, the hook order or the thread that fires hooks.

**Independent Test**: A recording chunker shows serial execution when unsafe, hooks in order on the main thread, and the same stream with one worker.

### Tests for User Story 3

- [x] T025 [P] [US3] Test that an unsafe chunker runs serially (maximum one active file), in `tests/test_duckdb_vectors_chunkers.py`.
- [x] T026 [P] [US3] Test that hooks fire once each, in order, on the main thread, recording thread names, in `tests/test_duckdb_vectors_chunkers.py`.
- [x] T027 [P] [US3] Test that a one-worker run yields the same chunk stream as the current serial behavior on `fixtures/chunker_tree`, in `tests/test_duckdb_vectors_chunkers.py`.

### Implementation for User Story 3

- [x] T028 [US3] Implement the inline serial path for a file whose resolved chunker is not `parallel_safe`, draining the earlier futures first, in `src/duckdb_vectors/chunkers/filesystem.py`.
- [x] T029 [US3] Add the `workers=1` fast path and keep the hook nesting documented on `chunk_folder`, in `src/duckdb_vectors/chunkers/filesystem.py`.
- [x] T030 [US3] Run `make test-wip` and remove the US3 `wip` marks from `tests/test_duckdb_vectors_chunkers.py`.

**Checkpoint**: All three stories are independently functional.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [x] T031 [P] Add feature files under `features/` for the three user stories, tagged with the FR ids of `specs/151-network-ingestion-speedup/spec.md`, and scaffold the steps in `tests/test_features_*.py`; leave an unclear step as `# TODO`.
- [x] T032 [P] Document `--workers` / `workers`, the default 16 and the memory bound in `documentation/duckdb-vectors-guide.md` and `documentation/mcp-reference.md`.
- [x] T033 Run `make build-documentation` to regenerate the CLI reference in `documentation/cli-reference.md` and check the links.
- [x] T034 Run `make lint` and `make test`, and confirm that no `wip` mark remains under `tests/`.
- [x] T035 Index a significant knowledge base with the default worker count and report the end-to-end time (potion over `documentation/`: 9.4 s for 197 files / 5,402 chunks, 2.1 s unchanged, 10.4 s with one worker).
- [x] T036 Re-index an unchanged local folder and confirm its report and duration are unchanged.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: depends on T001; blocks every story.
- **US1 (Phase 3)**: after Phase 2. No dependency on other stories.
- **US2 (Phase 4)**: after US1 in practice - both edit `src/duckdb_vectors/chunkers/filesystem.py`; the pipeline builds on the single walk.
- **US3 (Phase 5)**: after US2 - it hardens the pipeline.
- **Polish (Phase 6)**: after the stories.

### Within Each User Story

- Tests first, and they must fail before the implementation.
- Core implementation before the CLI/MCP wiring.
- Remove the `wip` marks before the checkpoint.

### Parallel Opportunities

- T002-T005 touch different files and can run together.
- T006-T008 (US1 tests) can run together; T009-T012 are ordered by file overlap.
- T014-T017 (US2 tests) can run together; T022 and T023 touch different test files.
- T025-T027 (US3 tests) can run together.
- T031 and T032 are independent.

---

## Parallel Example: User Story 1

```bash
Task: "Test that index_folder computes the handled-file list once in tests/test_duckdb_vectors_indexer.py"
Task: "Test that each directory is scanned once in tests/test_duckdb_vectors_indexing.py"
Task: "Test that a candidate is sniffed once in tests/test_duckdb_vectors_indexing.py"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Complete Phase 1 and Phase 2.
2. Complete Phase 3 (US1): the single walk is the core network reduction.
3. Validate US1 independently, then continue.

### Incremental Delivery

1. Setup + Foundational.
2. US1 → validate → demo (MVP).
3. US2 → validate → the overlap is added.
4. US3 → validate → the safety guarantees are locked.
5. Polish: feature files, docs, full gate, end-to-end check.

---

## Notes

- [P] means different files and no dependency on an incomplete task.
- Tests are deterministic: the `hashing` embedder, no network, no timing assertion.
- No cache and no benchmark is added, per the spec's FR-014.
- Commit after each logical group; no `wip` mark survives a commit.

## Execution notes

- T033: done on a clean tree - `make build-documentation` regenerated `llms.txt`
  and the manifest schema with no change, built the site and passed the link check.
- T035: validated on a significant local knowledge base instead of a network
  share (none is mounted here): potion over `documentation/`, 197 files and
  5,402 chunks, 9.4 s first index, 2.1 s unchanged re-index, 10.4 s with one
  worker. The embedder dominates on local disk; the read overlap grows on a share.
