---

description: "Task list for the typed MCP retrieval surface (issue #129)"
---

# Tasks: Typed MCP retrieval surface

**Input**: Design documents from `specs/129-typed-mcp-retrieval/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/mcp-tools.md

**Tests**: Yes. AGENTS.md requires test-first work with `pytest.mark.wip` and `make test-wip`; every new test starts with a `wip` mark and no mark survives a commit.

**Organization**: Tasks are grouped by user story. Foundational tasks block all stories; stories are independently testable in priority order.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: different files, no dependency on incomplete tasks
- **[Story]**: US1 to US6 from spec.md
- Every task names a file or a command

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Fix the contract in the working tree before writing code.

- [x] T001 Confirm the tool signatures and result shapes in `specs/129-typed-mcp-retrieval/contracts/mcp-tools.md`, and record the provisional defaults from `specs/129-typed-mcp-retrieval/spec.md#Assumptions` in `specs/129-typed-mcp-retrieval/plan.md`.
- [x] T002 [P] Read `AGENTS.md` and `documentation/developer-workbook.md#What-are-the-documentation-conventions` for the wip rule, the 88-character limit and the 2500-word documentation budget.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The shared filter grammar, derived tables and indexing-time statistics that every user story depends on.

**⚠️ CRITICAL**: No user story work begins until this phase is complete.

- [x] T003 [P] Add passive Markdown fixtures with scalar, array, numeric, boolean, dated and missing frontmatter attributes under `fixtures/typed-metadata/`, reusing `fixtures/topics` where it already covers a case.
- [x] T004 [P] Write `tests/test_duckdb_vectors_filters.py` first with hypothesis and unit tests for every operator, unknown paths and operators, type mismatch, case sensitivity, array semantics and absent attributes, marked `pytestmark = pytest.mark.wip`; confirm the module fails to import before implementation.
- [x] T005 Implement `src/duckdb_vectors/filters.py`: pydantic models and a compiler for the AND-of-attributes grammar with `in`/`nin` OR semantics, `exists: false`, typed values and corrective errors, applying the `Filter` entity fields from `data-model.md#Filter` (operator set, no coercion, array-set semantics, missing-path rule) and the `Attribute.path` dotted-path rule from `data-model.md#Attribute`.
- [x] T006 [P] Write `tests/test_duckdb_vectors_stats.py` first for coverage, top values, distribution shape, samples, examples, stale statistics and vocabulary counts and validation, marked `pytestmark = pytest.mark.wip`; confirm it fails before implementation.
- [x] T007 Implement `src/duckdb_vectors/attribute_stats.py` to derive statistics from chunks and scheme data, applying the `Attribute.type`, `kind`, `coverage`, `distinct`, `filterable`, `origin`, `operators`, `top_values`, `shape`, `sample` and `example` fields from `data-model.md#Attribute`, and the `Vocabulary concept` fields from `data-model.md#Vocabulary concept`.
- [x] T008 Add the `chunk_attributes`, attribute-statistics and vocabulary tables plus indexes on `(path, value)` and `chunk_id` to `_ensure_schema_once` in `src/duckdb_vectors/store.py`, applying the `Chunk attribute` fields from `data-model.md#Chunk attribute` and the version, generation time and index stamp rule from `data-model.md#Attribute`.
- [x] T009 Synchronize derived attribute rows on every write and delete in `src/duckdb_vectors/store.py` (`put_vectors`, `_write_rows`, `_write_sub_batch`, `add_texts`, `delete_vectors`) and `src/duckdb_vectors/indexer.py` (`_delete_chunks`, `_purge_all`), inside the existing stale-marking transactions.
- [x] T010 Rebuild attribute statistics and vocabulary at the end of the indexing job next to `refresh_graph` in `src/duckdb_vectors/indexer.py`, applying the visibility rule from `data-model.md#State transitions`; mark the previous generation stale on failure.

**Checkpoint**: Foundation ready. Filters compile, derived tables stay in sync and statistics are generated; user stories can now proceed.

---

## Phase 3: User Story 1 - Discover what can be filtered (Priority: P1) 🎯 MVP

**Goal**: An agent reads `schema` and `stat` to learn valid attributes, types, coverage and example values.

**Independent Test**: Index `fixtures/typed-metadata`, call `schema` and `stat`, and confirm each reported field matches the indexed documents and no SQL views or statements appear.

### Tests for User Story 1

> Write these tests first; confirm they fail before implementation.

- [x] T011 [P] [US1] Add `schema`/`stat` tests to `tests/test_duckdb_vectors_mcp_server.py` for the bounded attribute list, detail fields, example filter and unavailable statistics, marked `@pytest.mark.wip`.

### Implementation for User Story 1

- [x] T012 [US1] Replace `schema` in `src/duckdb_vectors/mcp_server.py` with the bounded attribute registry defined in `contracts/mcp-tools.md#schema`, reading only the derived statistics table.
- [x] T013 [US1] Add `stat` to `src/duckdb_vectors/mcp_server.py` with the 1-to-10 attribute bound, distribution fields and example filter from `contracts/mcp-tools.md#stat`.

**Checkpoint**: US1 works independently; the agent can discover valid filters without SQL.

---

## Phase 4: User Story 2 - Retrieve relevant chunks under constraints (Priority: P1)

**Goal**: `search` accepts the shared filters and still returns one ranked set.

**Independent Test**: Search a small corpus with and without a filter; confirm every hit satisfies the filter and a selective filter reports fewer hits without a cursor.

### Tests for User Story 2

> Write these tests first; confirm they fail before implementation.

- [x] T014 [P] [US2] Add filtered `search` tests to `tests/test_duckdb_vectors_mcp_server.py` for array filters, returned count, no cursor and the unchanged unfiltered ranking, marked `@pytest.mark.wip`.

### Implementation for User Story 2

- [x] T015 [US2] Add the optional `filters` argument to `search` in `src/duckdb_vectors/mcp_server.py`, compile it through `src/duckdb_vectors/filters.py` and pass it to `VectorStore.query` in `src/duckdb_vectors/store.py`.
- [x] T016 [US2] Make `_metadata_clause` in `src/duckdb_vectors/store.py` use the shared compiler or remove it, while preserving the SDK convenience `filter` behaviour for both ranking paths.

**Checkpoint**: US1 and US2 work independently.

---

## Phase 5: User Story 3 - Enumerate every matching chunk (Priority: P2)

**Goal**: `find` returns full chunks in stable `stamp DESC` order with opaque keyset paging.

**Independent Test**: Page a corpus of at least 100 chunks with `limit=10`; every matching chunk appears exactly once, and a changed filter or index rejects the old cursor.

### Tests for User Story 3

> Write these tests first; confirm they fail before implementation.

- [x] T017 [P] [US3] Add `find` tests to `tests/test_duckdb_vectors_mcp_server.py` for stable ordering, cursor round-trips, tie-breaking, stale cursor rejection, empty filters and the page-size cap, marked `@pytest.mark.wip`.

### Implementation for User Story 3

- [x] T018 [US3] Add `find` to `src/duckdb_vectors/mcp_server.py` with the cursor contract from `data-model.md#Cursor` and the arguments and result shape from `contracts/mcp-tools.md#find`, querying through `chunk_attributes` from `src/duckdb_vectors/store.py`.

**Checkpoint**: US1, US2 and US3 work independently.

---

## Phase 6: User Story 4 - Count and group matching chunks (Priority: P2)

**Goal**: `count` returns a scalar or bounded groups using the same filters as `find`.

**Independent Test**: `count(filters)` equals the number of chunks from paging `find(filters)`; grouped counts report `other`, `truncated` and overlapping array groups.

### Tests for User Story 4

> Write these tests first; confirm they fail before implementation.

- [x] T019 [P] [US4] Add `count` tests to `tests/test_duckdb_vectors_mcp_server.py` for scalar counts, count/find consistency, one-attribute grouping, typed groups, overlap and the 20-group cap, marked `@pytest.mark.wip`.

### Implementation for User Story 4

- [x] T020 [US4] Add `count` to `src/duckdb_vectors/mcp_server.py` with the result shape from `contracts/mcp-tools.md#count`, compiling filters through `src/duckdb_vectors/filters.py`.

**Checkpoint**: All P1 and P2 retrieval stories work independently.

---

## Phase 7: User Story 5 - Use the right vocabulary (Priority: P2)

**Goal**: `vocabulary` returns JSON concepts with hierarchy, counts and validation from the indexing-time SKOS table.

**Independent Test**: Index a corpus with a small scheme containing a used concept and one missing label; confirm counts, relations, validation findings and source identity, then confirm unavailable behaviour with no scheme.

### Tests for User Story 5

> Write these tests first; confirm they fail before implementation.

- [x] T021 [P] [US5] Add `vocabulary` tests to `tests/test_duckdb_vectors_mcp_server.py` for `root`, `depth`, `prefix`, `limit`, counts, validation findings, source hash and unavailable behaviour, marked `@pytest.mark.wip` and using the existing `skos_kb` fixture.

### Implementation for User Story 5

- [x] T022 [US5] Add `vocabulary` to `src/duckdb_vectors/mcp_server.py` with the JSON shape from `contracts/mcp-tools.md#vocabulary`, reading the table produced by `src/duckdb_vectors/attribute_stats.py`.

**Checkpoint**: All discovery and retrieval tools work independently.

---

## Phase 8: User Story 6 - Keep advanced SQL off the agent surface (Priority: P3)

**Goal**: MCP no longer exposes `sql`; CLI SQL and CI checks stay intact.

**Independent Test**: List MCP tools to confirm `sql` is absent and the new surface is present, then run `duckdb-vectors sql --list` on the CLI.

### Tests for User Story 6

> Write these tests first; confirm they fail before implementation.

- [x] T023 [P] [US6] Rewrite `features/the-agent-queries-the-knowledge-base.feature` with `schema`, `stat`, `find`, `count`, `vocabulary` and `report` scenarios tagged `@FR-xxx`, keeping the report scenario and dropping SQL scenarios.
- [x] T024 [P] [US6] Rewrite `tests/test_features_query_tool.py` step definitions for the new scenarios and remove the SQL steps.
- [x] T025 [US6] Update the tool-name, `schema`, `sql` and instructions assertions in `tests/test_duckdb_vectors_mcp_server.py`, marked `@pytest.mark.wip` where new.

### Implementation for User Story 6

- [x] T026 [US6] Remove `sql` and the views/statements section from `src/duckdb_vectors/mcp_server.py`, and update `_SERVER_DESCRIPTION` and `_SERVER_INSTRUCTIONS` so they point to `schema`, `stat`, `vocabulary`, `search`, `find` and `count` instead of SQL.
- [x] T027 [US6] Update the docstring in `tests/test_duckdb_vectors_store.py` that calls a read-only connection the `sql` tool.

**Checkpoint**: The agent surface is fully typed; the CLI still serves power users and CI.

---

## Phase 9: Polish & Cross-Cutting Concerns

**Purpose**: Documentation, verification and commit hygiene.

- [x] T028 [P] Update `documentation/mcp-reference.md` and `documentation/duckdb-vectors-guide.md` for the new tool surface, removing the `sql` section rather than appending to it so the page stays under 2500 words.
- [x] T029 [P] Update `documentation/_include-mcp-entry.md`, `documentation/communication-kit.md`, `documentation/concepts-workbook.md` and `documentation/docker-agent-guide.md` to name the new tools instead of `schema` and `sql`, preserving unrelated local edits in `communication-kit.md`.
- [x] T030 [P] Update `documentation/setup-kilo-code-knowledge-base-procedure.md`, `documentation/setup-kiro-knowledge-base-procedure.md`, `documentation/setup-opencode-knowledge-base-procedure.md` and the MCP-tool paragraph of `documentation/sql-reference.md`; leave CLI SQL procedure pages unchanged.
- [x] T031 Remove every `wip` mark from `tests/`, then run `make lint` and `make test`.
- [x] T032 Run `make build-documentation` because user-facing text changed, and check the generated site for the new tool table and the absence of MCP `sql`.
- [x] T033 Follow `specs/129-typed-mcp-retrieval/quickstart.md` end to end: index a folder, call all six tools through an MCP client, and confirm the CLI `duckdb-vectors sql --list` still works.
- [x] T034 Stage only the changed files and commit with the `write-git-commit` skill after approval; stay on the current branch, leave `CHANGES.md` untouched and put the MCP breaking change in the commit body.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: blocks every user story.
- **User stories (Phases 3 to 8)**: each depends only on Phase 2, then proceeds in priority order; US2 depends on T005, US3 and US4 on T008/T009, US5 on T010, US6 on all tool implementations.
- **Polish (Phase 9)**: depends on all user stories.

### User Story Dependencies

- **US1 (P1)**: after Phase 2, no other story.
- **US2 (P1)**: after Phase 2 and US1 contracts; independently testable.
- **US3 (P2)**: after Phase 2; uses the same filter compiler as US2.
- **US4 (P2)**: after Phase 2 and US3 for the consistency test.
- **US5 (P2)**: after Phase 2; independent of retrieval stories.
- **US6 (P3)**: after the tool implementations, because it removes `sql` and rewrites the BDD surface.

### Within Each User Story

Tests are written first and fail before implementation; models and tables precede tools; core behaviour precedes integration; each story is validated at its checkpoint.

### Parallel Opportunities

- T002, T003, T004 and T006 touch different files and can run together.
- T011, T014, T017, T019, T021, T023 and T024 are test files and can be drafted together once the contracts are fixed.
- T028, T029 and T030 touch different documentation pages and can run together.

---

## Parallel Example: User Story 1

```bash
# Tests first, then implementation
Task: "Add schema/stat tests in tests/test_duckdb_vectors_mcp_server.py"
Task: "Replace schema in src/duckdb_vectors/mcp_server.py"
Task: "Add stat in src/duckdb_vectors/mcp_server.py"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Complete Setup and Foundational phases.
2. Implement US1 and validate that an agent can discover attributes without SQL.
3. Stop at the US1 checkpoint.

### Incremental Delivery

1. Foundation → filters, derived tables, statistics.
2. US1 → discovery works.
3. US2 → filtered ranked retrieval works.
4. US3 → exhaustively enumerate with paging.
5. US4 → count and group.
6. US5 → vocabulary.
7. US6 → remove MCP `sql`, update documentation and ship.

### Notes

- [P] tasks use different files and have no dependency on incomplete tasks.
- Tests carry `wip` until the polish phase; `make test-wip` is the iteration loop.
- Do not edit `CHANGES.md`, do not create a branch, and do not push.
