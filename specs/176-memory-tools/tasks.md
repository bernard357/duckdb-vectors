# Tasks: Agentic memory, phase 2: MCP tools

**Input**: Design documents from `specs/176-memory-tools/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/mcp-tools.md](contracts/mcp-tools.md)

**Tests**: included, and written first: AGENTS.md requires it.

**Organization**: one phase per user story, in priority order. Two journeys need a real agent, and come last.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: other files than the tasks beside it, and no dependency on an unfinished task
- **[Story]**: the user story of the spec, US1 to US5
- "Test, then write" means: a failing test first, marked `wip`, run with `make test-wip`. Each test cites its requirement with `@pytest.mark.requirement("176-memory-tools", "FR-xxx")`, with the literal name of the folder.
- Tests use the `hashing` embedder.
- A phase is done when `make lint` and `make test` pass and no `wip` mark is left.

## Phase 1: Setup

**Purpose**: fix what must not change

- [X] T001 Push the Windows fix `e9f2ce9` when the maintainer asks, then check that `.github/workflows/integrate.yml` passes on Windows: the lock of phase 1 has never run there
- [X] T002 Keep a baseline in `tests/test_duckdb_vectors_mcp_server.py` and `tests/fixtures/mcp_surface.json`: tools, prompts and instructions of a server without a memory, with and without `mcp.write`. It passes today (FR-019)
- [X] T003 Keep a baseline in `tests/test_duckdb_vectors_mcp_server.py`: the answers of the `search` tool to 20 questions on documents, and on a page that has its own `memory.status`. It passes today (FR-006, SC-007)

**Checkpoint**: a change for those who have no memory makes a test fail.

---

## Phase 2: Foundational

**Purpose**: a place for the tools, shown by the settings. It blocks every story.

- [X] T004 Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/memory_tools.py` the function that registers the tools, and call it from `build_server` in `src/duckdb_vectors/mcp_server.py`: only with the folder of the pages and a section `memory` (FR-019, FR-020)
- [X] T005 Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/memory_tools.py`, a `MemoryRefusedError` as an error of the tool, with its message, what to do next, and the advice to try again after `busy` (FR-024)
- [X] T006 Test in `tests/test_duckdb_vectors_memory_tools.py`: the definitions of the memory tools take at most 1,200 tokens, counted as in `tests/test_duckdb_vectors_mcp_server.py` (SC-001). The models without generated titles, per research 5, come with the first tool that needs them, T017

**Checkpoint**: the baselines of T002 and T003 pass.

---

## Phase 3: User Story 1 - Recall what is already known (Priority: P1) 🎯 MVP

**Goal**: an agent finds the notes of a memory that was filled from Python.

**Independent Test**: recall with a question, without a question, and with ids, on notes written by `Memory.write`.

- [X] T007 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.recent`: the latest notes first, active ones only, with filters (FR-001, FR-002)
- [X] T008 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, notes by id from the index, whatever their status, with the closest ids for the unknown ones, and the links that come to a note (FR-001, FR-005)
- [X] T009 [US1] Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/memory_tools.py`, the tool `recall` of the contract: question, ids or neither, `query` with `ids` refused, `more`, empty memory, missing index, indexing in progress (FR-001 to FR-005, FR-022)
- [X] T010 [US1] Test in `tests/test_duckdb_vectors_memory_tools.py`: filters on kind, tag, status and date in `recall`, a wrong name with the valid ones, and a version that `Memory.correct` accepts (FR-003, FR-004)
- [X] T011 [US1] Test in `tests/test_duckdb_vectors_store.py`, then write in `src/duckdb_vectors/store.py`, `VectorStore.query(current_notes=True)` per research 4: both rankings, with a filter beside it, a page of a person that has its own `memory.status`, and a ranking in SQL of the owner. Off by default, and the conformance set does not change (FR-006)
- [X] T012 [US1] Test in `tests/test_duckdb_vectors_mcp_server.py`, then change in `src/duckdb_vectors/mcp_server.py` the answers of `search`: replaced notes left out unless `filters` names `memory.status`, and `note` on the passage of a note. The baseline of T003 passes (FR-006, SC-007)

**Checkpoint**: check 4 of the [quickstart](quickstart.md). An agent can use a memory that an application fills.

---

## Phase 4: User Story 2 - Remember something (Priority: P1)

**Goal**: an agent writes notes, and sees the close ones at once.

**Independent Test**: write a note close to another one through the tool, then check the answer, the files and the next recall.

- [X] T013 [P] [US2] Test in `tests/test_duckdb_vectors_memory_review.py`, then write in `src/duckdb_vectors/memory_review.py`, the rule on probable duplicates of research 1, on vectors given by the test: nearest of each other, distance to the next one, 0.9 alone, three copies, one or two notes only (FR-009)
- [X] T014 [P] [US2] Test in `tests/test_duckdb_vectors_memory_review.py`, then write in `src/duckdb_vectors/memory_review.py`, close tags per research 2, with the pairs found in the pilot and those that must not be found, such as `career` and `care` (FR-010)
- [X] T015 [US2] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.close_to` with the fields of `CloseNote` in [data-model.md](data-model.md#closenote): `CloseNote.similarity` and `CloseNote.probable_duplicate`, at most 5, notes of the same call, target of `supersedes` left out, and a trial that embeds without writing (FR-008, FR-009, FR-015)
- [X] T016 [US2] Test in `tests/test_duckdb_vectors_notes.py` and `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/notes.py` and `src/duckdb_vectors/memory.py`, the key `memory.sources` of [data-model.md](data-model.md#in-the-sidematter-file): documents under the pages only, same hash with the line ends of Windows, one attribute in the index, and nothing for a note without a document in `memory.origin` (FR-016)
- [X] T017 [US2] Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/memory_tools.py`, the tool `remember` of the contract, with its models and its advice: 1 to 20 notes, all or none, every problem at once, same text, trial mode, note not searchable yet, close notes and close tags (FR-007 to FR-010, FR-015, FR-022, FR-025, FR-026)

**Checkpoint**: checks 3 and 5 of the quickstart. First useful state for an agent alone.

---

## Phase 5: User Story 3 - Correct and replace notes (Priority: P2)

**Goal**: several corrections in one call, without losing the change of another writer.

**Independent Test**: correct three notes in one call, one from an old copy, and compare the files.

- [X] T018 [US3] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.correct_many` with the model `Correction`, per research 6 and [data-model.md](data-model.md#correction) for `Correction.id`, `Correction.version`, `Correction.keywords`, `Correction.tags`, `Correction.context` and `Correction.status`: outdated copies put aside with the current note, all the others or none, the same id twice refused. `Memory.correct` calls it, and its tests pass unchanged (FR-011, FR-012, FR-014)
- [X] T019 [US3] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Correction.link` and `Correction.unlink` of [data-model.md](data-model.md#correction): one link added or removed, an id that is not linked, a loop made by two corrections of one call, and a note that is corrected and superseded in the same call, in each order (FR-013)
- [X] T020 [US3] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, the confirmation of a note: an id and a version alone renew `memory.sources`, and write nothing when they are the same (FR-016)
- [X] T021 [US3] Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/memory_tools.py`, the tool `correct_notes` of the contract: `conflicts` with whole notes, `text` refused with the advice to supersede, trial mode (FR-011, FR-012, FR-014, FR-015, FR-022, FR-024)

**Checkpoint**: checks 6 and 7 of the quickstart.

---

## Phase 6: User Story 4 - Use only what the owner allows (Priority: P2)

**Goal**: the agent sees what works, and knows how the owner can allow more.

**Independent Test**: start a server with each combination of settings, and compare tools, instructions and files.

- [X] T022 [US4] Test in `tests/test_duckdb_vectors_memory_tools.py`: the tools of the eight combinations of `memory`, `memory.write` and `mcp.write`, and of a server without the folder of the pages. No file changes without the permission (FR-020)
- [X] T023 [US4] Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/mcp_server.py`, the paragraph of the instructions that tells to recall notes, per the contract. The baseline of T002 passes (FR-019, FR-021). Done before the writing tools, after the trial of `recall`: the agent called `search` too, for the same notes
- [X] T040 [US4] After T017, test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/mcp_server.py`, the sentences on writing for each case, per the contract. They name `remember`, so they wait for it (FR-021, FR-025 to FR-027)
- [X] T024 [US4] Test in `tests/test_duckdb_vectors_mcp_server.py`, then add `memory` to the answer of `describe_database` in `src/duckdb_vectors/mcp_server.py`, with a memory only (FR-023)

**Checkpoint**: checks 1 and 2 of the quickstart.

---

## Phase 7: User Story 5 - Tidy the memory (Priority: P3)

**Goal**: the agent gets a list of what deserves attention, and repairs it.

**Independent Test**: plant one problem of each kind, get one item for each, and nothing on a clean memory.

- [X] T025 [US5] Test in `tests/test_duckdb_vectors_memory_review.py`, then write in `src/duckdb_vectors/memory_review.py`, the checks `duplicates`, `tags`, `links` and `contradictions` of [data-model.md](data-model.md#reviewitem), with `ReviewItem.check`, `ReviewItem.reason`, `ReviewItem.notes` and `ReviewItem.values` (FR-016, FR-017)
- [X] T026 [US5] Test in `tests/test_duckdb_vectors_memory_review.py`, then write in `src/duckdb_vectors/memory_review.py`, the check `sources`: document changed, document gone, note of phase 1 without a hash, session or web address left alone (FR-016)
- [X] T027 [US5] Test in `tests/test_duckdb_vectors_memory_review.py` and `tests/test_duckdb_vectors_doctor.py`, then move the check of the files from `src/duckdb_vectors/cli/doctor.py` to `src/duckdb_vectors/memory_review.py`, used by both. The tests of `doctor` pass unchanged (FR-016)
- [X] T028 [US5] Test in `tests/test_duckdb_vectors_memory.py` and `tests/test_duckdb_vectors_memory_tools.py`, then write `Memory.review` in `src/duckdb_vectors/memory.py` and the tool `review_memory` in `src/duckdb_vectors/memory_tools.py`: choice of the checks, counts also when the list is cut, a share for each check, nothing written, and a clean memory of 20 notes (FR-016 to FR-018, FR-022, SC-006)
- [X] T029 [US5] Test in `tests/test_duckdb_vectors_memory_tools.py`, then write in `src/duckdb_vectors/memory_tools.py`, the prompts `remember_session` and `tidy_memory`, with and without the permission to write (FR-028)

**Checkpoint**: checks 8 and 9 of the quickstart.

---

## Phase 8: Polish and cross-cutting

- [X] T030 Export `Correction` in `src/duckdb_vectors/__init__.py`, with its case in `tests/test_duckdb_vectors_init.py`
- [X] T031 [P] Describe `review_memory`, its answer and the prompts (the other tools are done) in `documentation/mcp-reference.md`, within its budget of words or with a new one that the commit body explains. Give the limits of the duplicates and of the close tags
- [X] T032 [P] Describe `review` (the other methods and `memory.sources` are done) in `documentation/python-api-reference.md`, `memory.sources` in `documentation/tags-reference.md`, what `memory.write` gives in `documentation/settings-reference.md`, and the change of the `search` tool in `documentation/upgrade-reference.md`
- [X] T033 Run `make build-documentation`, then the 11 checks of `specs/176-memory-tools/quickstart.md` with a real client, and record the results there, with the times of SC-005
- [X] T034 Check SC-004 by hand, per `specs/176-memory-tools/quickstart.md`, with 20 new pairs and the default embedding model. Count also the probable duplicates found, and record both. If fewer than 18 are found, come back to research 1

---

## Phase 9: Journeys with a real agent

**Purpose**: SC-002 and SC-003. The recording runs on the account of the maintainer.

- [X] T035 Test in `tests/test_development_claude_code.py`, then write in `src/development/claude_code.py`, several messages in one run: a new session for each, on the same knowledge base (research 10)
- [X] T036 Write `features/the-agent-keeps-a-memory.feature` with `/speckit-agent-bdd-draft`: the life of a note over several sessions, and recall before an answer about a past decision (SC-002, SC-003). The maintainer chooses the scenarios
- [X] T037 Bind the steps in `tests/test_features_agent_journeys.py`, with the notes in the saved state. An unclear step stays a `# TODO`
- [X] T038 Give the maintainer the cost of the recording, and wait for the approval. Then run `make record-agents` for the new journeys only, read `tests/cassettes/`, remove the tag `@unrecorded` with its marker and its fixture, correct the cost in `features/README.md`, and record the results in `specs/176-memory-tools/quickstart.md`
- [X] T039 Run `make converge`, `make lint` and `make test`: every requirement of `specs/176-memory-tools/spec.md` is cited, and no `wip` mark is left

---

## Dependencies & Execution Order

```text
Phase 1 → Phase 2 → Phase 3 (US1) → Phase 4 (US2) → Phase 5 (US3) → Phase 7 (US5)
                                  → Phase 6 (US4), after the tools exist
                    Phases 3 to 7 → Phase 8 → Phase 9
```

- **T001** waits for the maintainer. The other tasks can start without it.
- **US1** needs phase 2 only.
- **US2** needs `recall` for its test from end to end.
- **US3** needs `memory.sources` of T016 for T020.
- **US4** checks the tools of US1 to US3, so T022 comes after them. T023 and T024 need phase 2 only.
- **US5** needs the rules of T013 and T014, and `correct_notes` for its prompt.
- **T038** is the only paid task.

### What can go in parallel

- T001, beside everything else.
- T013 and T014, beside T011 and T012 of US1.
- T024, beside any task on `memory.py`.
- T031 and T032.
- T035, beside any task from phase 3 on.

Most other tasks share `memory.py` or `memory_tools.py`, so they stay in order.

## Implementation Strategy

1. **Nothing changes for others**: phases 1 and 2.
2. **MVP**: phase 3. Connect a real agent to a memory filled from Python, and look at how it uses `recall`.
3. **A complete memory**: phase 4, then 5 and 6. The tools can be released from there.
4. **Upkeep**: phase 7.
5. **Proof**: phases 8 and 9. If SC-002 or SC-003 fails, change the instructions and the texts of the tools first.
6. One commit for each phase or small group of tasks, with `refs #176`.
