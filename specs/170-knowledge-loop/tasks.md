# Tasks: Knowledge loop over MCP

**Input**: Design documents from `specs/170-knowledge-loop/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/mcp-tools.md](contracts/mcp-tools.md), and the first increment

**Tests**: required by the constitution. Each phase starts with tests that fail, marked `wip`, and ends with the gate.

## Phase 1: Setup

- [X] T001 Declare `numpy` as a direct dependency in `pyproject.toml` and refresh `uv.lock`
- [X] T002 [P] Test then add the key `mcp.write` (`data-model.md`, manifest `mcp.write`) in `tests/test_duckdb_vectors_manifest.py` and `src/duckdb_vectors/manifest.py`

## Phase 2: Foundational

- [X] T003 Test the merge of `assigned` for Markdown sections, PDF pages, an office page and a page without other sidematter, and its absence from the metadata, in `tests/test_duckdb_vectors_chunkers_sidematter.py`
- [X] T004 Merge `assigned` in `src/duckdb_vectors/chunkers/sidematter.py` and apply it in `src/duckdb_vectors/chunkers/filesystem.py`
- [X] T005 Test that `annotate`, `annotate --check` and `move-tags` leave `assigned` alone, in `tests/test_duckdb_vectors_chunkers_sidematter.py`

## Phase 3: User Story 1 - Groups (P1)

**Goal**: named drafts by `categories`, `facets` and `revisions`

**Independent test**: known families and a known recurring subject are found again

- [X] T006 [US1] Test vectors, k-means, linkage, small groups, repeatability and terms in `tests/test_duckdb_vectors_grouping.py`
- [X] T007 [US1] Write `src/duckdb_vectors/grouping.py`
- [X] T008 [US1] Test saving, replacing, deleting, the limit and the read-only database in `tests/test_duckdb_vectors_drafts.py`
- [X] T009 [US1] Write the tables (`data-model.md`, `cluster_drafts.name`, `cluster_drafts.kind`, `cluster_members.section`) in `src/duckdb_vectors/drafts.py`
- [X] T010 [US1] Add `cluster_documents` in place of `cluster` in `src/duckdb_vectors/mcp_server.py`
- [X] T011 [US1] Bind `features/the-agent-groups-the-knowledge-base.feature` in `tests/test_features_knowledge_loop.py`

## Phase 4: User Story 2 - Evidence (P1)

**Goal**: enough evidence to name a group, and its members in every filter

**Independent test**: each piece of evidence is found in the documents

- [X] T012 [US2] Test then add the field `cluster_group` in `tests/test_duckdb_vectors_filters.py`, `src/duckdb_vectors/filters.py`, `src/duckdb_vectors/catalog.py` and `src/duckdb_vectors/store.py`
- [X] T013 [US2] Test then add the fingerprint, the states and the description in `tests/test_duckdb_vectors_drafts.py` and `src/duckdb_vectors/drafts.py`
- [X] T014 [US2] Add `describe_clusters` in place of `clusters`, and the drafts in the overview, in `src/duckdb_vectors/mcp_server.py` and `src/duckdb_vectors/catalog.py`
- [X] T015 [US2] Bind `features/the-agent-describes-the-groups.feature`

## Phase 5: User Stories 3 and 5 - Labels, with the permission (P1)

**Goal**: approved labels are kept next to the documents, only when the owner allows it

**Independent test**: assign, index, annotate, filter, remove; the same without the permission

- [X] T016 [US3] Test the replacement of the `assigned` block, with comments, a file that does not parse and an atomic rename, in `tests/test_duckdb_vectors_labels.py`
- [X] T017 [US3] Write the assignment in `src/duckdb_vectors/labels.py`
- [X] T018 [US5] Add `assign_labels`, present only with `mcp.write` and a served folder, in `src/duckdb_vectors/mcp_server.py`
- [X] T019 [US3] Bind `features/the-agent-assigns-approved-labels.feature`
- [X] T020 [US5] Bind `features/the-owner-controls-what-agents-write.feature`

## Phase 6: User Story 4 - Vocabulary (P2)

**Goal**: approved topics, concepts and other names, checked before writing

**Independent test**: a vocabulary with comments receives entries, and refuses wrong ones

- [X] T021 [US4] Test the insertions for each layout of the topic list, the statements added to the scheme, and the refusals, in `tests/test_duckdb_vectors_vocabulary.py`
- [X] T022 [US4] Write the additions (`data-model.md`, topic `id`, concept `broader`, aliases `of`) in `src/duckdb_vectors/vocabulary.py`
- [X] T023 [US4] Add `update_vocabulary` in `src/duckdb_vectors/mcp_server.py`
- [X] T024 [US4] Bind `features/the-agent-extends-the-vocabulary.feature`

## Phase 7: User Story 6 - Recipe (P2)

**Goal**: one prompt guides the loop

**Independent test**: the prompt with and without the permission

- [X] T025 [US6] Add the prompt `organise_knowledge_base` and update the instructions in `src/duckdb_vectors/mcp_server.py`
- [X] T026 [US6] Bind `features/the-agent-follows-the-recipe.feature`

## Phase 8: Polish and checks

- [X] T027 Test the size of the definitions, at most 4,000 tokens, in `tests/test_duckdb_vectors_mcp_server.py`
- [X] T028 [P] Update the lists of tools in `src/windows_installer/mcpb/manifest.json`, `fixtures/docker-agent/` and `fixtures/hol-guard/`
- [X] T029 [P] Update `documentation/`: clustering, tags, SKOS, topics, settings, filters, MCP reference and upgrade notes
- [X] T030 [P] Align the skill for annotating a knowledge base with the loop
- [X] T031 Test that the ranking is the same before and after an assignment, in `tests/test_duckdb_vectors_labels.py`
- [X] T032 Measure SC-001 to SC-005 on the reference corpus, on a corpus with PDF files and with a second model, and record them in `quickstart.md`
- [X] T033 Run the steps of `quickstart.md`, `make lint`, `make test` and `make build-documentation`
- [X] T034 Run the recipe with a real agent and a person on a public corpus (SC-009). It needs the maintainer
- [X] T035 Test that a group of sections is labelled in part, and that the preview shows examples (FR-031, FR-032), in `tests/test_duckdb_vectors_strength.py`
- [X] T036 Choose the sections that fit a label best in `src/duckdb_vectors/strength.py`, and use it in `assign_labels`
- [X] T037 Show the examples in the recipe, and mark `facets` as experimental in the documentation
- [X] T038 Measure SC-012 on a new random draw, and record it in `quickstart.md`
- [X] T039 Test that the recipe reads the sections of `facets` before it labels them (FR-033), in `tests/test_duckdb_vectors_mcp_server.py`
- [X] T040 Change the recipe in `src/duckdb_vectors/mcp_server.py`, the workbook and the skill, and record the second trial in `quickstart.md`

## Dependencies

- Phase 2 blocks phase 5. Phases 3 and 4 need phase 1 only.
- Phase 5 needs phase 4 for the groups. Phase 6 needs T002 only.
- Phase 7 needs every tool. Phase 8 comes last.

## Parallel opportunities

T002 with T003. In phase 8, T028, T029 and T030.

## Strategy

The smallest useful result is phases 1, 3 and 4: better groups that filters can use, without writing any file. Phase 5 makes them last.

Suggested commits: one for phases 1 and 2, one per story phase, one for phase 8. Each uses `refs #170`.
