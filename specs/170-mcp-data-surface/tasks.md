# Tasks: MCP data surface for agents

**Input**: Design documents from `specs/170-mcp-data-surface/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/mcp-tools.md](contracts/mcp-tools.md), and the seven feature files in `features/` whose `# Source:` line names this spec

**Tests**: included, and written first: AGENTS.md requires it.

**Organization**: one phase per user story, in priority order. The old tools stay beside the new ones until phase 10.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: other files than the tasks beside it, and no dependency on an unfinished task
- **[Story]**: the user story of the spec, US1 to US7
- Mark the tests of the current phase `wip` and iterate with `make test-wip`. A phase is done when its marks are removed, and `make lint` and `make test` pass.
- Tests that call the tools go to `tests/test_duckdb_vectors_mcp_server.py`, tests of queries to `tests/test_duckdb_vectors_catalog.py`, steps of scenarios to `tests/test_features_data_surface.py`.

## Phase 1: Setup

**Purpose**: one place for the queries, one for the steps, and no gap left in the spec

- [X] T001 Say in the edge cases of `specs/170-mcp-data-surface/spec.md` which parts need a new indexing on a database of an earlier release (`list_concepts` and `under`, research R4), then replace the `# TODO` of `features/the-agent-decides-whether-a-knowledge-base-fits.feature` with a scenario
- [X] T002 [P] Create `src/duckdb_vectors/catalog.py` with its module docstring, and `tests/test_duckdb_vectors_catalog.py` with a fixture that indexes, with `hashing`, the documents of the background of `features/the-agent-counts-and-lists-documents.feature`
- [X] T003 [P] Create `tests/test_features_data_surface.py` with the shared steps: index a folder, connect a client, call a tool, follow a cursor to the end. Bind each feature file in its own phase

---

## Phase 2: Foundational

**Purpose**: storage, filters and paging, used by every story. No tool changes.

**Critical**: no story starts before the end of this phase.

### Tests

- [X] T004 [P] Test in `tests/test_duckdb_vectors_store.py` that a stamp is stored in UTC whatever the zone of the machine, that `graph_prefixes` is written, updated and dropped with the graph, and that an older database gets it at the next indexing
- [X] T005 [P] Test in `tests/test_duckdb_vectors_manifest.py` the two new keys: valid, absent, over their limits
- [X] T006 [P] Test in `tests/test_duckdb_vectors_filters.py`: document matching for each operator, built-in fields, `$.title`, `under`, times with and without offset, operators refused on a field, and closest names in errors. Leave the existing tests unchanged: they prove that the SDK keeps its results
- [X] T007 [P] Test in `tests/test_duckdb_vectors_catalog.py` the page function: each item once, same total, last page without cursor, and refusal when the tool, order, arguments or index change, including chunks written during a job

### Implementation

- [X] T008 Write UTC times in `src/duckdb_vectors/store.py`, per `chunks.stamped_at` of `data-model.md`, and check the other readers of the column in `src/duckdb_vectors/views.py` (FR-024)
- [X] T009 Store the prefixes of the scheme in `src/duckdb_vectors/store.py` and pass them from `src/duckdb_vectors/indexer.py`, per `index_state.graph_prefixes` of `data-model.md`; include them in the fingerprint of the graph
- [X] T010 [P] Add the keys to `src/duckdb_vectors/manifest.py`, per `Manifest.title` and `Manifest.description` of `data-model.md` (FR-009)
- [X] T011 Add `unit` and `fields` to `compile_filters` in `src/duckdb_vectors/filters.py`, both off by default, per research R2 and R3 (FR-002 to FR-004)
- [X] T012 Add `under` for `skos.subject` to `src/duckdb_vectors/filters.py`, with the recursive query of research R4 (FR-006)
- [X] T013 Name the closest valid alternatives in the errors of `src/duckdb_vectors/filters.py`, at most 20 (FR-008)
- [X] T014 Add the page function, the cursor and the identity of the index to `src/duckdb_vectors/catalog.py`, per research R5 (FR-019, FR-020)
- [X] T015 Add to `src/duckdb_vectors/mcp_server.py` the helpers that every new tool uses: open the database, turn errors into tool errors, say that there is no index yet, add `"indexing": "running"`, and the read-only annotations (FR-025, FR-027)

**Checkpoint**: the gate passes, and the tool list is unchanged.

---

## Phase 3: User Story 1 - Decide whether a knowledge base fits (Priority: P1)

**Goal**: an agent knows what a knowledge base covers before it searches.

**Independent Test**: serve two knowledge bases, tell them apart from their instructions, then call `describe_database` on each.

- [X] T016 [US1] Bind `features/the-agent-decides-whether-a-knowledge-base-fits.feature` in `tests/test_features_data_surface.py` and write its steps. Two edge cases wait for the tools they call
- [X] T017 [US1] Add the figures of the database to `src/duckdb_vectors/catalog.py`: counts, last indexing, folders, topics, sample titles, numbers of attributes and concepts (FR-011)
- [X] T018 [US1] Add `describe_database` to `src/duckdb_vectors/mcp_server.py`, with an answer on an empty or missing index
- [X] T019 [US1] Give the server the title of the manifest, or the name of the pages folder, and start the instructions with the title and the description, in `src/duckdb_vectors/mcp_server.py` (FR-010)

**Checkpoint**: scenarios of story 1 pass.

---

## Phase 4: User Story 2 - Count and list documents (Priority: P1)

**Goal**: documents are a unit that an agent can count, filter and list.

**Independent Test**: on the three documents of the background, compare every count and list with the known answer.

- [X] T020 [US2] Bind `features/the-agent-counts-and-lists-documents.feature` in `tests/test_features_data_surface.py` and write its steps. Bind the edge case of story 1 that calls `count_documents`
- [X] T021 [US2] Add the counting and the listing of documents, with the requested attributes and three orders, to `src/duckdb_vectors/catalog.py` (FR-014, FR-015)
- [X] T022 [US2] Add `count_documents` and `list_documents` to `src/duckdb_vectors/mcp_server.py`, with one sentence on document matching in each description

**Checkpoint**: scenarios of story 2 pass.

---

## Phase 5: User Story 3 - Understand the attributes (Priority: P1)

**Goal**: an agent writes a valid filter on the first attempt.

**Independent Test**: compare the described attributes and values with the known content, and run every example filter.

- [X] T023 [US3] Bind `features/the-agent-understands-the-attributes.feature` in `tests/test_features_data_surface.py` and write its steps
- [X] T024 [US3] Add the description of attributes to `src/duckdb_vectors/catalog.py`: short entries, detail, level, computed live. Reuse the operators, shape and example of `src/duckdb_vectors/attribute_stats.py` (FR-012)
- [X] T025 [US3] Add the listing of values with documents and chunks to `src/duckdb_vectors/catalog.py` (FR-017)
- [X] T026 [US3] Add `describe_attributes` and `list_values` to `src/duckdb_vectors/mcp_server.py`

**Checkpoint**: the three P1 stories work together. An agent can scope, count, list and classify.

---

## Phase 6: User Story 4 - Read documents (Priority: P2)

**Goal**: from a list of documents to their content, for analysis or for quotes.

**Independent Test**: on one long document, get the outline, read all chunks, then a passage of the source.

- [X] T027 [US4] Bind `features/the-agent-reads-documents.feature` in `tests/test_features_data_surface.py` and write its steps
- [X] T028 [US4] Add the description of documents, with a bounded outline, and the listing of chunks in two orders to `src/duckdb_vectors/catalog.py` (FR-013, FR-016)
- [X] T029 [US4] Add `describe_documents` and `list_chunks` to `src/duckdb_vectors/mcp_server.py` (FR-005)
- [X] T030 [US4] Add `read_document` to `src/duckdb_vectors/mcp_server.py` with the code of `get`, and run the cases of `tests/test_duckdb_vectors_get.py` on it (FR-021)

**Checkpoint**: scenarios of story 4 pass.

---

## Phase 7: User Story 5 - Search, then refine (Priority: P2)

**Goal**: search accepts the shared filters and costs less.

**Independent Test**: the same search with and without attributes gives the same ranking, and no metadata by default.

- [X] T031 [US5] Record in `tests/test_duckdb_vectors_mcp_server.py` the ranking of `search` on a fixture before any change, as the reference of FR-022
- [X] T032 [US5] Bind `features/the-agent-searches-then-refines.feature` in `tests/test_features_data_surface.py` and write its steps
- [X] T033 [US5] Let `query` of `src/duckdb_vectors/store.py` accept the built-in fields and `under`, off by default
- [X] T034 [US5] Align `search` in `src/duckdb_vectors/mcp_server.py` with the contract: `attributes`, no `metadata` nor `source`, `context` format kept; update the existing tests that read these two fields

**Checkpoint**: scenarios of story 5 pass, and the ranking equals the reference.

---

## Phase 8: User Story 6 - Navigate the concepts (Priority: P2)

**Goal**: an agent walks the scheme and selects a whole branch.

**Independent Test**: on a scheme of three levels, `documents_under` equals the total of a filter `under` the same id, for every concept.

- [X] T035 [US6] Bind `features/the-agent-navigates-the-concepts.feature` in `tests/test_features_data_surface.py` and write its steps, with SC-006 checked on every concept of `fixtures/skos`. Bind the edge case of story 1 that calls `list_concepts`
- [X] T036 [US6] Add the concept tree with compact ids, own and subtree counts to `src/duckdb_vectors/catalog.py`, and the answer for a database without `graph_prefixes` (FR-018)
- [X] T037 [US6] Add `list_concepts` to `src/duckdb_vectors/mcp_server.py`

**Checkpoint**: scenarios of story 6 pass.

---

## Phase 9: User Story 7 - Refresh and see what changed (Priority: P3)

**Goal**: after a refresh, an agent lists what was indexed again.

**Independent Test**: change one file out of two, index, and list the documents indexed since the start of the job.

- [X] T038 [US7] Bind `features/the-agent-refreshes-and-sees-what-changed.feature` in `tests/test_features_index_tool.py`, whose steps it reuses, and write the others
- [X] T039 [US7] Point the description of `index` to `describe_database` and to the filter on `indexed_at`, and declare its annotations, in `src/duckdb_vectors/mcp_server.py` (FR-023, FR-027)

**Checkpoint**: the eleven tools work beside the old ones.

---

## Phase 10: Switch

**Purpose**: one surface. The whole phase is one commit, since each part breaks the gate without the others.

- [X] T040 Write in `tests/test_duckdb_vectors_mcp_server.py` the tests of the surface: exactly 13 tools, no SQL tool, structured content and annotations on each, and at most 3,000 tokens for the definitions of the eleven; the same filter accepted by the six tools that take one, and every identifier returned by a tool accepted by the others (FR-001, FR-007, FR-026 to FR-028, SC-007)
- [X] T041 Remove `report`, `schema`, `stat`, `find`, `get`, `count`, `documents` and `vocabulary`, and the code that only they use, from `src/duckdb_vectors/mcp_server.py`
- [X] T042 Name the new tools in the descriptions of `cluster` and `clusters` and give them annotations and structured content, without another change, in `src/duckdb_vectors/mcp_server.py`
- [X] T043 [P] Replace the old names in the docstrings and messages of `src/duckdb_vectors/`: `attribute_stats.py`, `manifest.py`, `config.py`, `indexing.py`, `indexer.py`, `clustering.py`, `annotation/__init__.py`, `cli/knowledge.py`
- [X] T044 [P] Delete `features/the-agent-queries-the-knowledge-base.feature`, which the new files cover, with their steps in `tests/test_features_query_tool.py`, and update `features/the-agent-refreshes-the-index.feature`, `features/the-server-answers-while-it-indexes.feature`, `features/an-indexing-job-survives-a-restart.feature` and `features/a-document-is-fetched-by-reference.feature`
- [X] T045 [P] Move the tests that call a removed tool in `tests/test_duckdb_vectors_get.py`, `tests/test_duckdb_vectors_read_only.py`, `tests/test_features_background_indexing.py`, `tests/test_features_context_formatter.py`, `tests/test_features_document_clustering.py`, `tests/test_features_index_tool.py`, `tests/test_features_indexing_job.py` and `tests/test_features_repository_indexing.py`. Keep one test for each defect found by the spike
- [X] T046 [P] Update the tool lists of `src/windows_installer/mcpb/manifest.json`, `scripts/validate_windows_ec2.py`, `fixtures/docker-agent/agent.yaml`, `fixtures/docker-agent/README.md`, `fixtures/hol-guard/duckdb-vectors-tools.json`, `fixtures/hol-guard/duckdb-vectors-review.json` and `fixtures/hol-guard/README.md`
- [X] T047 [P] Call `describe_database` in `scripts/smoke_mcp_bundle.py` and its test, and check the names in `scripts/benchmark_attributes.py`
- [X] T048 [P] Rewrite `documentation/mcp-reference.md` and `documentation/filters-reference.md` from the contract, within their word budgets
- [X] T049 [P] Add to `documentation/upgrade-reference.md` the table of removed tools, the fields that left `search`, the need for a new indexing for concepts, and the change of times to UTC (FR-029)
- [X] T050 [P] Document the two manifest keys in `documentation/settings-reference.md` (done with phase 2: the gate asks for it)
- [X] T051 [P] Replace the old names in `documentation/`: `coding-agents-guide.md`, `docker-agent-guide.md`, `cli-reference.md`, `sql-reference.md`, `document-clustering-workbook.md`, `performance-workbook.md`, `setup-windows-offline-procedure.md`, `validate-windows-msi-procedure.md`
- [X] T052 Run `make build-documentation`, then search the repository for the old names once more, outside `CHANGES.md`, `history/`, `notes/` and earlier specs

**Checkpoint**: the gate passes with one surface.

---

## Phase 11: Checks before the release

- [X] T053 Run the end-to-end steps of `specs/170-mcp-data-surface/quickstart.md` in a real MCP session
- [X] T054 Measure SC-002 to SC-004 on a corpus of about 200 documents, and time each tool on a synthetic database of 10,000 documents; record the results in `specs/170-mcp-data-surface/quickstart.md`
- [X] T055 Compare both surfaces with an agent, by hand, per `specs/170-mcp-data-surface/quickstart.md` (SC-001, SC-008). It needs a model and the approval of the maintainer
- [X] T056 Run `/speckit.converge` and `/speckit.agent-bdd.verify`, and correct what they find in `specs/170-mcp-data-surface/` or in the code

---

## Dependencies & Execution Order

- **Setup, then Foundational**: they block every story.
- **US1, US2, US4**: independent of each other after phase 2.
- **US3 and US6**: need US2 for their scenarios. The example filter of US3 calls `count_documents`, and `under` in US6 calls `list_documents`.
- **US5**: independent; T031 comes before T033.
- **US7**: needs US1 and US2, since its scenarios call `describe_database` and `list_documents`.
- **Switch**: needs all stories. **Checks**: need the switch.

Inside a phase, the steps of the scenarios come first and fail, then the queries, then the tools.

### Parallel work

Stories share `catalog.py`, `mcp_server.py` and `test_features_data_surface.py`, so they are done one after the other. The parallel tasks are these:

```text
Phase 1:  T002, T003
Phase 2:  T004, T005, T006, T007    then T010 beside T008-T009 or T011-T013
Phase 10: T043 to T051              after T041 and T042
```

## Implementation Strategy

1. **First useful state**: phases 1 to 5, the three P1 stories. An agent can choose a knowledge base, count, list and classify. Stop and try it on a real knowledge base before going on.
2. **Then** phases 6 to 9, one story at a time.
3. **Switch** in one commit, whose body names the removed tools and the replacements.
4. **No release between phase 3 and phase 10**: users would see two surfaces.

Suggested commits: one for phase 2, one per story, one for the switch. Each uses `refs #170`. The issue stays open for the second increment.

---

## Phase 12: Convergence

- [X] T057 Say that the first indexing is under way when no document is written yet, in the error of each reading tool, `src/duckdb_vectors/mcp_server.py` per FR-025 (partial)
- [X] T058 Read the state of the job before the data as well, so that an answer read during a job that ends meanwhile still says it may be incomplete, `src/duckdb_vectors/mcp_server.py` per FR-025 (partial)
- [X] T059 Accept a file path without scheme, as `clusters` returns it, in `describe_documents` and in the filters on `locator`, `src/duckdb_vectors/catalog.py` and `src/duckdb_vectors/filters.py` per FR-007 (partial)
- [X] T060 Answer in less than one second when ten attributes are described with a filter, on 10,000 documents and 200,000 chunks, `src/duckdb_vectors/catalog.py` per plan: performance goals (partial)
- [X] T061 Record in `specs/170-mcp-data-surface/convergence.md` which tests cover FR-026 to FR-029, which have no scenario, per FR-026 (partial)
