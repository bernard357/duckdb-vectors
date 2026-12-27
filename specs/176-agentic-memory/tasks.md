# Tasks: Agentic memory, phase 1: notes with attributes

**Input**: Design documents from `specs/176-agentic-memory/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/memory-api.md](contracts/memory-api.md)

**Tests**: included, and written first: AGENTS.md requires it.

**Organization**: one phase per user story, in priority order. No feature file: a function call checks every requirement of this phase.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: other files than the tasks beside it, and no dependency on an unfinished task
- **[Story]**: the user story of the spec, US1 to US5
- "Test, then write" means: a failing test first, marked `wip`, run with `make test-wip`. Each test cites its requirement with `@pytest.mark.requirement("176-agentic-memory", "FR-xxx")`.
- Tests use the `hashing` embedder.
- A phase is done when `make lint` and `make test` pass and no `wip` mark is left.

## Phase 1: Setup

**Purpose**: a clean start on the function that both works change

- [X] T001 Bring in the fix of the keyword search that ignored digits, #177, in `_rebuild_fts_locked` of `src/duckdb_vectors/store.py`. On `main` since 2026-12-27
- [X] T002 Keep a baseline for FR-028: a test in `tests/test_duckdb_vectors_store.py` that records the passages and the rounded scores of 20 questions on documents with labels, with `bm25` on and off. It passes today

**Checkpoint**: the answers on documents are fixed by a test before anything changes.

---

## Phase 2: Foundational

**Purpose**: the form of a note, and notes in the index. A folder of notes written by hand can be searched. It blocks every story, and holds the main risk.

### Form of a note

- [X] T003 Test in `tests/test_duckdb_vectors_notes.py`, then write in `src/duckdb_vectors/notes.py`, the models `NewNote`, `Note` and `NoteLinks` of the contract, with the constraints of [data-model.md](data-model.md#the-note-written-once) for `title`, `memory.kind`, `memory.created`, `memory.observed`, `memory.origin` and the body, and of [data-model.md](data-model.md#its-sidematter-which-can-be-corrected) for `memory.keywords`, `memory.tags`, `memory.context`, `memory.links.<type>`, `memory.status`, `memory.revision`, `memory.updated` and `memory.updated_by`. One check returns every problem at once, each with its correction (FR-001 to FR-005, FR-007, FR-017, FR-018)
- [X] T004 Test in `tests/test_duckdb_vectors_notes.py`, then write in `src/duckdb_vectors/notes.py`, both files of a note to a `Note` and back: a text that starts with `---` or `#`, accents, Windows line ends, a key in both files, other keys and comments kept (FR-020)
- [X] T005 Test in `tests/test_duckdb_vectors_notes.py`, then write in `src/duckdb_vectors/notes.py`, the id from a date and a title (`memory.id` in [data-model.md](data-model.md#the-note-written-once)), and the version per [data-model.md](data-model.md#version): the same for the files and for the metadata of a search result, and another one when a person changes a word (FR-006, FR-022)
- [X] T006 Test in `tests/test_duckdb_vectors_notes.py`, then write in `src/duckdb_vectors/notes.py`, the softer rules for files changed by people, per [data-model.md](data-model.md#invalid-files) (FR-032)

### Notes in the index

- [X] T007 [P] Test in `tests/test_duckdb_vectors_manifest.py` and `tests/test_duckdb_vectors_config.py`, then write in `src/duckdb_vectors/manifest.py` and `src/duckdb_vectors/config.py`, the section with `memory.folder` and `memory.write`, per [data-model.md](data-model.md#settings) (FR-008)
- [X] T008 Test in `tests/test_duckdb_vectors_store.py`, then write in `src/duckdb_vectors/store.py`, the column `chunks.note_tags` of [data-model.md](data-model.md#in-the-database): new database, existing database, read-only database without the column, keyword index with it as soon as the file holds a note. The baseline of T002 passes with a memory that has no note (FR-026, FR-028)
- [X] T009 Test in `tests/test_duckdb_vectors_store.py`, then write in `src/duckdb_vectors/store.py`, the attributes of a note before its embedded text, without repeating a field of the manifest, and `note_fields` in the projection. No document is embedded again when a memory is added (FR-026)
- [X] T010 Test in `tests/test_duckdb_vectors_chunkers_notes.py`, then write `src/duckdb_vectors/chunkers/notes.py`: one note gives one chunk, also with headings (FR-001)
- [X] T011 Test in `tests/test_duckdb_vectors_chunkers_composite.py` and `tests/test_duckdb_vectors_indexer.py`, then change `src/duckdb_vectors/chunkers/composite.py`, `src/duckdb_vectors/indexing.py` and `src/duckdb_vectors/indexer.py`: the Markdown files of the memory folder go to the note chunker, and a file that is not a note is counted as `invalid_note`, with a warning that names it. The other notes are indexed (FR-032)
- [X] T012 Test in `tests/test_duckdb_vectors_indexer.py`: filters on kind, tag, status, date and link, and a link that is not followed (FR-027). Expect no new code
- [X] T013 Test in `tests/test_scripts_make_conformance_set.py`, then add to `scripts/make_conformance_set.py` the corpus of research 11, and replay it with `typescript/tests/conformance.test.ts` (FR-029). Expect no change in `typescript/src/`

**Checkpoint**: a question that only an attribute answers finds a note written by hand, in Python and in TypeScript, and the answers on documents are those of T002.

---

## Phase 3: User Story 1 - Keep a note and find it again (Priority: P1) 🎯 MVP

**Goal**: an agent writes a note and finds it at once.

**Independent Test**: write notes in an empty memory, ask with words that only their attributes have, and get the notes.

- [X] T014 [US1] Test in `tests/test_duckdb_vectors_indexer.py`, then write in `src/duckdb_vectors/indexer.py`, `index_files` of the contract: the same rows and ids as a full run, and nothing removed (FR-025)
- [X] T015 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory`, `MemoryRefusedError` with its codes, `Memory.get`, and the reading of the folder for ids and texts, per research 5: unknown id with the closest ones, moved file, same id in two files
- [X] T016 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.write` for one note: files in the order of research 4, in exclusive mode, then the row. Same title on the same day, title without a letter, unknown target of a link, same text as an active note (FR-006, FR-007, FR-013, FR-018, FR-023)
- [X] T017 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.write` for several notes: all or nothing, with a failure at each step, and the trial mode, which changes no file (FR-011, FR-012)
- [X] T018 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, the answer when the note is written and cannot be indexed, for example with a locked database: `searchable` is false with the reason, and the next run finds the note (FR-031)
- [X] T019 [US1] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.search`: notes only, active ones by default, with their version and a locator that `get_document` accepts (FR-025, FR-027)

**Checkpoint**: first useful state, checks 2 and 3 of the [quickstart](quickstart.md). Do not release it before phase 7.

---

## Phase 4: User Story 2 - Let the agent write without approval, inside limits (Priority: P1)

**Goal**: nothing can change outside the memory, whatever the agent sends.

**Independent Test**: compare every file of the knowledge base before and after each forbidden write.

- [X] T020 [US2] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, the refusals `no-memory`, `read-only` and `ignored`, each with the setting to change, and a write that asks for nothing when it is allowed (FR-008, FR-009)
- [X] T021 [US2] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, the refusal `outside`: `memory.folder` that leaves the pages, folder or year that is a symbolic link, id and title with `..` or a separator. The test compares all the files, except the database and the work folder (FR-010, SC-005)
- [X] T022 [P] [US2] Test in `tests/test_duckdb_vectors_mcp_server.py`: `memory.write` alone gives no right on labels and on the vocabulary (FR-008). Expect no new code

**Checkpoint**: check 9 of the quickstart.

---

## Phase 5: User Story 3 - Correct a note without losing what happened (Priority: P2)

**Goal**: attributes can be corrected, and a fact that changed gets a new note.

**Independent Test**: correct a note from two copies of the same version, supersede it, then compare the files and the search.

- [X] T023 [US3] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, `Memory.correct`: revision, date and author, the text byte for byte the same, no change when nothing differs, trial mode, and the search with the new tags (FR-014, FR-015)
- [X] T024 [US3] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, the refusal `conflict` with the current note (FR-016)
- [X] T025 [US3] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py`, the states of [data-model.md](data-model.md#states): `supersedes` in a new note and in a correction, target that is already superseded or retired, refusal `loop`, failure between both files (FR-017, FR-019)

**Checkpoint**: checks 4 and 6 of the quickstart.

---

## Phase 6: User Story 4 - Read, correct and rebuild the memory as files (Priority: P2)

**Goal**: people work on the files, and the database can be lost.

**Independent Test**: delete the database, index, compare. Correct a note by hand, index, compare.

- [X] T026 [P] [US4] Test in `tests/test_duckdb_vectors_indexer.py`: a database deleted and built again gives the same notes, links, revisions and answers to 20 questions (FR-021, SC-002)
- [X] T027 [US4] Test in `tests/test_duckdb_vectors_memory.py`, then write in `src/duckdb_vectors/memory.py` what is missing: a correction by hand is refused to an agent with the older version, before and after indexing. An attribute that a person put in the note itself is refused with the reason (FR-022)
- [X] T028 [P] [US4] Test in `tests/test_duckdb_vectors_doctor.py`, then write in `src/duckdb_vectors/cli/doctor.py`: memory that accepts writing and is not under version control, invalid notes, ids in two files, note replaced and still active (FR-024, FR-032)

**Checkpoint**: checks 5, 7, 10 and 11 of the quickstart.

---

## Phase 7: User Story 5 - Write while the knowledge base is being indexed (Priority: P2)

**Goal**: no note and no correction is lost.

**Independent Test**: write from two processes during a full run, then count the notes in the folder and in the search.

- [X] T029 [P] [US5] Test in `tests/test_duckdb_vectors_locks.py`, then write `src/duckdb_vectors/locks.py`, per research 7: two processes, two threads, a process that dies with the lock, a wait that ends. The tests run on Linux, macOS and Windows
- [X] T030 [US5] Test in `tests/test_duckdb_vectors_memory.py`, then hold the lock in `Memory.write` and `Memory.correct` of `src/duckdb_vectors/memory.py`, from the check to the row, with the refusal `busy`. Two processes that correct the same version, 100 times: one succeeds each time (FR-016, SC-004)
- [X] T031 [US5] Test in `tests/test_duckdb_vectors_indexer.py`, first the note that disappears today, then a correction covered by an older state. Then write the last step of a full run in `src/duckdb_vectors/indexer.py`, per research 7, also after a cancelled run. The existing tests of this file pass unchanged (FR-030)
- [X] T032 [US5] Test in `tests/test_duckdb_vectors_memory.py`: two processes write 100 notes each during a full run, and the 200 notes are in the folder and in the search (FR-030, SC-003). Reduce the numbers in the gate if it takes more than 20 seconds, and keep the full numbers for check 8 of the quickstart

**Checkpoint**: check 8 of the quickstart, and `.github/workflows/integrate.yml` passes on Linux and on Windows. The feature can be released from here.

---

## Phase 8: Polish and cross-cutting

- [X] T033 Export the public names of the contract in `src/duckdb_vectors/__init__.py`, with their case in `tests/test_duckdb_vectors_init.py`
- [X] T034 [P] Define the reserved key `memory` in `documentation/tags-reference.md`
- [X] T035 [P] Describe the section in `documentation/settings-reference.md`, `Memory` in `documentation/python-api-reference.md`, and the new column in `documentation/upgrade-reference.md`. Say that a memory of its own avoids the slow first search of a large knowledge base, that some models read 256 or 512 tokens only, and that network folders are not covered. Then run `make build-documentation`
- [X] T036 Run the 12 checks of `specs/176-agentic-memory/quickstart.md` with a real folder, and record the results there, with the time of one note among 1,000 (SC-001)
- [X] T037 Check SC-006 by hand, per `specs/176-agentic-memory/quickstart.md`, and record the share of evidence. Measure the arm B of the pilot again first, since #177 changed the keyword search. The data stays outside the repository
- [X] T038 Give the maintainer the cost of SC-007, and wait for the approval. Then run it, let a person read the refused contexts, and record the result in `specs/176-agentic-memory/quickstart.md`. It has to be done before phase 2 of the roadmap, not before the release. Run on 2026-12-27: 3 of 60 refused, at the limit. The maintainer read the three contexts and found all of them wrong
- [X] T039 Run `make converge`, `make lint` and `make test`: every requirement of `specs/176-agentic-memory/spec.md` is cited, and no `wip` mark is left

---

## Dependencies & Execution Order

```text
Phase 1 → Phase 2 → Phase 3 (US1) → Phase 4 (US2)
                                  → Phase 5 (US3) → Phase 6 (US4)
                    Phases 4 to 6 → Phase 7 (US5) → Phase 8
```

- **US1** needs phase 2 only.
- **US2** and **US3** need `Memory.write` of US1. Both change `memory.py`, so they go one after the other.
- **US4**: T026 needs phase 2 only. T027 needs `Memory.correct`.
- **US5** needs writing and correcting. T029 needs nothing, and can start early to learn about Windows.
- T038 needs no code: it can run at any time once its cost is approved.

### What can go in parallel

- Phase 2: T007 beside T003 to T006.
- Phase 4: T022 beside T020.
- Phase 6: T026 and T028, beside T027.
- T029, beside any task from phase 3 on.
- Phase 8: T034 and T035.

Most other tasks share `memory.py` or `indexer.py`, so they stay in order.

## Implementation Strategy

1. **Risk first**: phases 1 and 2. If the answers on documents change, stop and come back to research 1.
2. **MVP**: phase 3. Try it with a real folder before going on.
3. **Limits and corrections**: phases 4 to 6, each one checked alone.
4. **Safety**: phase 7, then release. A version without it can lose notes from the search.
5. One commit for each task or small group of tasks, with `refs #176`.
