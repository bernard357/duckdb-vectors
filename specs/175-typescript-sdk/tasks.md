# Tasks: Read-only TypeScript SDK

**Input**: Design documents from `specs/175-typescript-sdk/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/sdk-api.ts](contracts/sdk-api.ts), [contracts/site-command.md](contracts/site-command.md)

**Tests**: included, and written first: AGENTS.md requires it.

**Organization**: one phase per user story, in priority order. No feature file: a function call checks every requirement.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: other files than the tasks beside it, and no dependency on an unfinished task
- **[Story]**: the user story of the spec, US1 to US7
- "Prototype" is `tmp/typescript-sdk/src/`, which git ignores: rewrite each module in the style of the project, do not copy it.
- A test file starts with `// Source: specs/175-typescript-sdk/spec.md`, and a title ends with its requirements, such as `[FR-008]`. Iterate with `node --test typescript/tests/<module>.test.ts`.
- A phase is done when `make lint` and `make test` pass.

## Phase 1: Setup

**Purpose**: rules that allow a second package, and a gate that runs it before there is code

- [X] T001 Amend `.specify/memory/constitution.md` to 1.4.0 and `AGENTS.md` with it: `typescript/` is a second shipped package, its rules (no syntax that needs a transformation, dependencies justified in the commit), Node in the gate, and a conformance case with each change of the read path. The maintainer approves the text before the commit
- [X] T002 Create `typescript/package.json` (name `duckdb-vectors`, version `0.0.0`, dependencies of research 10 with DuckDB-Wasm pinned), `typescript/package-lock.json`, `typescript/tsconfig.json` (strict, `erasableSyntaxOnly`, `noUncheckedIndexedAccess`), `typescript/README.md`, `typescript/LICENSE`, and `typescript/src/errors.ts` with `KnowledgeBaseError` and its test `typescript/tests/errors.test.ts` (FR-017)
- [X] T003 Add `setup-typescript`, `lint-typescript` (type check) and `test-typescript` to `Makefile`, make `setup`, `lint` and `test` call them, add `typescript/README.md` to the Markdown files, and remove `typescript/dist` in `clean`
- [X] T004 Install Node 22 in `.github/workflows/integrate.yml`, on Linux and on Windows, with the npm cache
- [X] T005 [P] Test in `tests/test_scripts_converge.py`, then write in `scripts/converge.py`, the reading of the requirements that `typescript/tests/**/*.test.ts` cites, per research 13

**Checkpoint**: the gate passes on GitHub, on Linux and on Windows, with one TypeScript test.

---

## Phase 2: Foundational

**Purpose**: the contract, and an engine that several databases share. It blocks every story.

- [X] T006 Test in `tests/test_scripts_make_conformance_set.py`, then write in `scripts/make_conformance_set.py`, the changes of data-model "Conformance set, changes": built-in fields, missing attribute refused, attributes in each `expected.json`, code `newer`
- [X] T007 [P] Write `typescript/src/types.ts` from `contracts/sdk-api.ts`, and a test in `typescript/tests/types.test.ts` that fails when both differ
- [X] T008 [P] Write `typescript/tests/conformance-set.ts`: build the set once with the `hashing` embedder in a temporary folder, by calling `scripts/make_conformance_set.py`, and load its files. Try it on Windows early
- [X] T009 Test in `typescript/tests/engine.test.ts`, then write `typescript/src/engine.ts`, per research 1: start DuckDB-Wasm in memory, attach a database read-only under its own name, one connection each, detach one while the other answers, use a name again, refuse a write (FR-001)
- [X] T010 [P] Test in `typescript/tests/locator.test.ts`, then write `typescript/src/locator.ts`: schemes, local paths

**Checkpoint**: two databases of the set answer an SQL query in one engine.

---

## Phase 3: User Story 1 - Search a knowledge base from a web page (Priority: P1)

**Goal**: a page asks a question and gets the passages of the Python package.

**Independent Test**: the questions without filter of the conformance set, in Node with recorded vectors, then in three browsers with the default model.

### Ranking, without a page

- [X] T011 [US1] Write `typescript/tests/conformance.test.ts` with the questions that have no filter, compared with Python, and the rule for near ties of research 7 (FR-008)
- [X] T012 [US1] Write `typescript/src/fragments.ts` with the slugs and the chunk numbers of the hits, and its test `typescript/tests/fragments.test.ts` (FR-009)
- [X] T013 [US1] Write `typescript/src/knowledge-base.ts` with `search`: vector and BM25 rankings, fusion, number of results, meaning only, questions that are empty or cut (FR-008 to FR-010)
- [X] T014 [P] [US1] Test in `typescript/tests/embedder.test.ts`, then write `typescript/src/embedder.ts`: tokens to vector, and the rows of a model read by range, by part or whole, per data-model "Files of a model" (`model`, `dimensions`, `rows`, `rowsPerPart`, `access`). The test uses a table of a few rows
- [X] T015 [P] [US1] Test in `typescript/tests/model-files.test.ts`, then write `typescript/src/model-files.ts`: the table of `model.safetensors` or of `model.onnx`, cut in files, and `model.json`, per research 11. The test writes small files of both formats

### Page

- [X] T016 [US1] Test in `typescript/tests/client.test.ts`, with a worker played by the test, then write `typescript/src/client.ts`: runtime for each pair of addresses, count of the open knowledge bases, calls and answers matched when two questions run at once (FR-021)
- [X] T017 [US1] Write `typescript/src/worker.ts`, `typescript/src/index.ts` and `typescript/scripts/build.mjs`: `tsc` for modules and types, `esbuild` for the worker in one file; add `build-typescript` to `Makefile`
- [ ] T018 [US1] Write `typescript/tests/browser/` and the target `test-browsers`: a static server with the policy of FR-020 that records every request, Playwright with Chromium, Firefox and WebKit, the replay with the default model from the folder of `fetch-models`, the cosine of each vector (SC-002), the requests outside (FR-019, SC-005) and the longest pause of the page (SC-006). Written, and run in Chrome 159; still open: Firefox and WebKit
- [ ] T019 [US1] Run `make test-browsers`, and record in `specs/175-typescript-sdk/quickstart.md` the results, the size of the first load (SC-003), and the memory of the shared engine in a page. Recorded for Chrome; still open: Firefox and WebKit

**Checkpoint**: first useful state. Stop, and try it in a real page before going on.

---

## Phase 4: User Story 2 - Read around a passage (Priority: P1)

**Goal**: an agent reads a document from a hit, and lists the documents.

**Independent Test**: the readings of the conformance set.

- [X] T020 [US2] Add the readings and the list of documents of the set to `typescript/tests/conformance.test.ts`, one of them longer than the default limit (FR-014 to FR-016)
- [X] T021 [P] [US2] Add to `typescript/src/fragments.ts` and `typescript/tests/fragments.test.ts` the resolution of a locator, slug, fragment or chunk id, and the first line of each passage
- [X] T022 [US2] Add `read` and `documents` to `typescript/src/knowledge-base.ts`, `typescript/src/worker.ts` and `typescript/src/client.ts`: limits in bytes and in lines, a long line cut at the end of a character, the reason of the cut and the next line (FR-015)

**Checkpoint**: every reading of the set is the one of Python.

---

## Phase 5: User Story 3 - Know why something failed (Priority: P1)

**Goal**: a file that cannot be used is refused, and each error says what to do.

**Independent Test**: the refused files of the conformance set, and an engine that never starts.

- [X] T023 [US3] Add the refused files of the set to `typescript/tests/conformance.test.ts`, with a file without version that is accepted (FR-002, FR-003)
- [X] T024 [US3] Add to `typescript/src/knowledge-base.ts` the checks of data-model "Checks at opening, in order", each limited to `current_database()`, with a test in `typescript/tests/knowledge-base.test.ts` where two attached files differ
- [X] T025 [US3] Test in `typescript/tests/client.test.ts`, then add to `typescript/src/client.ts`, the states of data-model "States of a knowledge base": time limit (FR-004), new start after a failure (FR-005), calls after or during `close`, download that fails (FR-018)
- [X] T026 [US3] Add to `typescript/tests/browser/` a `.wasm` file served with a wrong type, then a second opening that succeeds

**Checkpoint**: no failure waits for ever, and each code of `contracts/sdk-api.ts` but `filter` has a test.

---

## Phase 6: User Story 4 - Narrow a search with filters (Priority: P2)

**Goal**: the filters of the MCP tools, and the list of what they accept.

**Independent Test**: the filtered questions, the refused filters and the attributes of the conformance set.

- [X] T027 [US4] Add the filtered questions, the refused filters and the attributes of the set to `typescript/tests/conformance.test.ts` (FR-011 to FR-013)
- [X] T028 [US4] Test in `typescript/tests/filters.test.ts`, then write `typescript/src/filters.ts`: operators by type, built-in fields, `$.title`, times with and without offset, `under`, refusals that give the valid names, per research 4. Every value goes as a parameter, never in the text of the query
- [X] T029 [US4] Add `filter` to `search`, and `attributes`, in `typescript/src/knowledge-base.ts`, `typescript/src/worker.ts` and `typescript/src/client.ts`, per research 5
- [X] T030 [US4] Check that a change of the read path in Python fails the gate: change `RRF_K` in `src/duckdb_vectors/store.py`, see `make test-typescript` fail, undo (FR-025), and time the replay (SC-009)

**Checkpoint**: the whole conformance set passes. The prototype has no more use.

---

## Phase 7: User Story 5 - Prepare the files of a site (Priority: P2)

**Goal**: one command gathers the files to publish.

**Independent Test**: serve the folder with a plain static server, and search.

- [X] T031 [US5] Test in `typescript/tests/cli.test.ts` the contract `contracts/site-command.md`: files, layouts, limit, names of the files above it, exit codes, nothing written on a refusal (FR-022 to FR-024)
- [X] T032 [US5] Write `typescript/src/cli.ts` and declare `duckdb-vectors-site` in `typescript/package.json`. Do not empty an output folder that holds anything else than a former output
- [X] T033 [US5] Gather the licences of DuckDB-Wasm, of the tokenizer and of the model in `LICENSES.txt`, from the installed packages and from the folder of `fetch-models`, in `typescript/src/cli.ts`
- [X] T034 [US5] Make `typescript/tests/browser/` use the output of the command, in both layouts, in place of its own files

**Checkpoint**: step 3 of `quickstart.md` works as written.

---

## Phase 8: User Story 6 - Ship a library in a desktop application (Priority: P3)

**Goal**: an application without network, and a database that is replaced.

**Independent Test**: bytes in place of an address, then a newer file.

- [X] T035 [US6] Test in `typescript/tests/engine.test.ts` and in `typescript/tests/browser/`, then add to `typescript/src/client.ts` and `typescript/src/worker.ts`, a database given as bytes, which stay usable by the application (FR-001)
- [X] T036 [US6] Test in `typescript/tests/browser/` that a closed database can be replaced by a newer one of the same address, and that the answers come from the new file

---

## Phase 9: User Story 7 - Use several knowledge bases, or another model (Priority: P3)

**Goal**: common parts loaded once, and models that the SDK does not run.

**Independent Test**: two knowledge bases in one page, and an embedder of the application.

- [X] T037 [US7] Test in `typescript/tests/client.test.ts` and in `typescript/tests/browser/` that two knowledge bases use one worker and one copy of the model, and that closing one, or failing to open one, leaves the other working (FR-006)
- [X] T038 [US7] Test in `typescript/tests/client.test.ts`, then add to `typescript/src/client.ts`, an embedder of the application, called in the page, refused when its model or its width is not the one of the file (FR-007)
- [X] T039 [US7] Measure the memory of a second knowledge base (SC-007) and record it in `specs/175-typescript-sdk/quickstart.md`

---

## Phase 10: Documentation and release

- [X] T040 [P] Write `documentation/typescript-sdk-guide.md` with its sidebar entry: install, prepare a site, host, search, errors, sizes, public data (FR-028); link it from `README.md` and `typescript/README.md`
- [X] T041 [P] Describe the package, its targets and the update of DuckDB-Wasm in `documentation/developer-workbook.md` and `CONTRIBUTING.md`, then run `make build-documentation`
- [X] T042 Test in `tests/test_scripts_npm_version.py`, then write `scripts/npm_version.py`, which turns a tag into the version of npm, per research 12
- [X] T043 Write `.github/workflows/release-npm.yml`: `make test-browsers`, then publication on a tag, with the identity of GitHub and no stored secret (FR-026, FR-027)
- [X] T044 Measure 95% of the questions on 10,000 synthetic chunks (SC-004) and record it in `specs/175-typescript-sdk/quickstart.md`
- [ ] T045 Do the checks by hand of `specs/175-typescript-sdk/quickstart.md`, step 6: Safari, a phone, a packaged application on macOS and on Windows, a real host, and a developer with a clock (SC-001, SC-008). They need the maintainer
- [X] T046 Run `/speckit.converge` and correct what it finds in `specs/175-typescript-sdk/` or in the code
- [ ] T047 Publish the first version from `typescript/`. The maintainer follows "Release the TypeScript SDK" in `CONTRIBUTING.md`: npm account, version `0.0.0` by hand to reserve the name, link to `.github/workflows/release-npm.yml`, then the tag within two days

---

## Dependencies & Execution Order

- **Setup, then Foundational**: they block every story.
- **US1**: blocks the others, which add functions to its modules.
- **US2, US3, US4**: independent of each other after US1.
- **US5**: needs US3, since it refuses what the SDK refuses.
- **US6, US7**: need US1 and US3.
- **Release**: needs all stories. T047 needs T042, T043 and T045.

Inside a phase, the cases of the conformance set come first and fail, then the modules.

### Parallel work

Stories share `knowledge-base.ts`, `client.ts` and `conformance.test.ts`, so they are done one after the other. The parallel tasks are these:

```text
Phase 1:   T005 beside T002 to T004
Phase 2:   T007, T008 and T010 beside T006 and T009
Phase 3:   T014 and T015 beside T011 to T013
Phase 4:   T021 beside T020
Phase 10:  T040, T041
```

## Implementation Strategy

1. **First useful state**: phases 1 to 3. A page searches a knowledge base with the default model.
2. **Then** phases 4 to 6: the SDK gives everything that an agent needs, and the prototype can go.
3. **Then** phases 7 to 9, one story at a time.
4. **No publication before phase 10**.

Suggested commits: one per phase, two for phase 3. Each uses `refs #175`; the last one closes the issue.
