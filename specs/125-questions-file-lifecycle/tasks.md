---

description: "Tasks for the questions file lifecycle"
---

# Tasks: Questions File Lifecycle

**Input**: Design documents from `/specs/125-questions-file-lifecycle/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Included, because the repository's AGENTS.md and constitution require test-first work (`pytestmark = pytest.mark.wip`, `make test-wip`).

**Organization**: Tasks are grouped by user story so each increment can be validated on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1 to US5)
- Exact file paths are in each description

## Phase 1: Setup

**Purpose**: Record a clean baseline before touching the evaluation code

- [X] T001 Run `make` to list the targets, then `UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_evaluation_reference.py tests/test_duckdb_vectors_evaluation_evaluate.py` and record the baseline; leave the pre-existing modified files (`Makefile`, `documentation/validate-windows-msi-procedure.md`, `scripts/validate_windows_ec2.py`, `tests/test_scripts_validate_windows_ec2.py`) untouched

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The minimal model, file layer and resolution every story uses

**⚠️ CRITICAL**: No user story starts before this phase is complete

- [X] T002 Rewrite `ReferenceSet`, `ReferenceQuestion` and `Evidence` in `src/duckdb_vectors/evaluation/reference.py` per `data-model.md` QuestionRecord (`ReferenceQuestion.id`, `ReferenceQuestion.hash`, `ReferenceQuestion.answer`, `ReferenceQuestion.split`) and Evidence (`Evidence.page` optional, `Evidence.grades`), removing `version`, `corpus`, `licence`, `provenance`, `strata`, the split rule, `alternatives` and `chunk`
- [X] T003 Implement `content_hash(question, quotes)` and `ReferenceSet.digest()` in `src/duckdb_vectors/evaluation/reference.py` per `data-model.md` Derived values `hash` and `digest`, reusing `quotes.normalize`
- [X] T004 Implement multi-document `load_reference_set` in `src/duckdb_vectors/evaluation/reference.py`: `yaml.safe_load_all`, skip empty documents, name the 1-based index on error, refuse a legacy single-document file with a message pointing to the migration script (`data-model.md` Validation rules 1 to 3 and 9)
- [X] T005 Implement `dump_reference_set` in `src/duckdb_vectors/evaluation/reference.py` as a document-preserving writer: keep comment-only blocks and untouched documents byte-for-byte, rewrite only changed documents
- [X] T006 Update `src/duckdb_vectors/evaluation/quotes.py`: when `Evidence.page` is absent match the quote across the whole knowledge base into one group, check staleness across every page body, and set `Item.stratum = "skos"` (`data-model.md` Evidence.page)
- [X] T007 Update `src/duckdb_vectors/evaluation/evaluate.py` and `src/duckdb_vectors/evaluation/campaign.py`: use `Path(folder).name` as the corpus, remove licence and provenance from reports, and keep `--strata` working for `validation.json` runs

**Checkpoint**: the file loads and writes, quotes resolve with or without a page, and the existing evaluation drivers still run.

---

## Phase 3: User Story 1 - One question per record (Priority: P1) 🎯 MVP

**Goal**: the file is a multi-document stream with no envelope, readable and rewritable without losing comments.

**Independent Test**: load a two-record file, comment one out, reload, and only the other remains; rewrite the file and the comments are intact.

- [X] T008 [P] [US1] Rewrite `fixtures/tagged/.questions-and-answers.yaml` as a multi-document stream of the same 14 questions with hashes and grades
- [X] T009 [P] [US1] Rewrite `fixtures/evaluation/reference-set.template.yaml` for the new format
- [X] T010 [US1] Add tests in `tests/test_duckdb_vectors_evaluation_reference.py`: multi-document load, empty documents, non-mapping index, duplicate id, empty stream, legacy refusal, comment preservation, hash normalization and digest stability
- [X] T011 [US1] Update `features/one-file-scores-any-chunking.feature` and its steps in `tests/test_features_questions_and_answers.py` for the new file shape

**Checkpoint**: US1 passes on its own; `UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_evaluation_reference.py` is green.

---

## Phase 4: User Story 2 - The lifecycle commands (Priority: P1)

**Goal**: `generate-questions`, `review-questions`, `hash-questions` and `lint-questions` drive the file.

**Independent Test**: from no file, run the four commands in order on `fixtures/tagged` and reach a lint-clean file.

- [X] T012 [P] [US2] Add CLI tests in `tests/test_duckdb_vectors_cli_reference.py` for `hash-questions` (missing hash, stale hash, `--check` exit 1 and no write) and `lint-questions` (each error)
- [X] T013 [P] [US2] Add tests for `review-questions` and `generate-questions` file mode in `tests/test_duckdb_vectors_cli_workflow.py`: fill order, idempotence, append and dedupe
- [X] T014 [US2] Implement `generate-questions` file mode in `src/duckdb_vectors/cli/questions.py`: append records with quotes, dedupe on normalized text
- [X] T015 [US2] Implement `review-questions` in `src/duckdb_vectors/cli/questions.py` per `contracts/cli.md`: fill hash, evidence, agent grades, id and split (`ReferenceQuestion.split`) in order, never change an existing value
- [X] T016 [US2] Implement `hash-questions` in `src/duckdb_vectors/cli/questions.py`: rewrite only the `hash:` line, print id and question, `--check` exits 1 without writing
- [X] T017 [US2] Rename `check-questions-and-answers` to `lint-questions` in `src/duckdb_vectors/cli/campaign.py` and extend it with hash alignment, id and split presence, quote-in-KB, grades and golden-evidence checks
- [X] T018 [US2] Update `features/edited-pages-show-up-as-stale-questions.feature` and `tests/test_features_questions_and_answers.py` for the renamed command

**Checkpoint**: the four commands run on `fixtures/tagged`, and `hash-questions --check` returns 0.

---

## Phase 5: User Story 3 - Hybrid grading (Priority: P2)

**Goal**: agent and human grades coexist, and a run states which channel it used.

**Independent Test**: grade one evidence with the agent, add a human grade, and score with the default and forced channels.

- [X] T019 [P] [US3] Add tests in `tests/test_duckdb_vectors_evaluation_evaluate.py` for the effective-grade policy (`Evidence.grades`: human when present, else agent, forced channel) and for channel recording
- [X] T020 [US3] Implement the effective-grade policy and `--grades` in `src/duckdb_vectors/evaluation/evaluate.py` and `src/duckdb_vectors/cli/evaluate.py`
- [X] T021 [US3] Record the grading channel in the result report and `campaign.json` in `src/duckdb_vectors/evaluation/campaign.py`

**Checkpoint**: both channels are preserved, and each report names the one it used.

---

## Phase 6: User Story 4 - Existing files migrate (Priority: P2)

**Goal**: every live single-document file becomes multi-document with its questions, evidence and split intact.

**Independent Test**: migrate a copy of the engineering-brain file and lint it; the count stays 617.

- [X] T022 [P] [US4] Add tests in `tests/test_scripts_migrate_questions_and_answers.py`: legacy version 2 to multi-document, channel mapping, id and split preserved, hash computed, envelope dropped, second run no-op, version 1 refused
- [X] T023 [US4] Implement `scripts/migrate_questions_and_answers.py` with `--file`, `--channel human|agent`, `--force` and `--dry-run` per `contracts/cli.md`
- [X] T024 [US4] Back up and migrate `~/Public/engineering-brain/documentation/.questions-and-answers.yaml` (617) and `~/Public/pot42/fixtures/knowledge/HSVH-3.0.2/.questions-and-answers.yaml` (528), then lint each and confirm the counts

**Checkpoint**: both live files pass lint with unchanged counts.

---

## Phase 7: User Story 5 - Evidence follows its question (Priority: P3)

**Goal**: a changed question or quote regenerates its evidence.

**Independent Test**: change one word of a question, run review, and the evidence is recreated; a matching hash keeps it.

- [X] T025 [P] [US5] Add tests in `tests/test_duckdb_vectors_cli_workflow.py`: missing hash keeps evidence, matching hash keeps evidence, mismatch drops and recreates, no model refuses to drop (`ReferenceQuestion.hash`)
- [X] T026 [US5] Wire the mismatch behavior into `review-questions` in `src/duckdb_vectors/cli/questions.py`, depending on T015

**Checkpoint**: the three hash states behave as specified.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T027 Remove `to_validation`, `from_validation`, the `import-reference-set` and `export-reference-set` commands, `scripts/convert_questions_and_answers.py` and their tests
- [X] T028 Update or retire `features/existing-judged-questions-become-quotes.feature`, `features/verified-questions-travel-with-the-corpus.feature`, `fixtures/evaluation/tagged/README.md` and `skills/evaluate-duckdb-vectors/SKILL.md`
- [X] T029 Decide the fate of `--strata` in `src/duckdb_vectors/cli/evaluate.py` now that a Q&A item is always `skos`, and update `documentation/cli-reference.md`
- [X] T030 Update `documentation/evaluation-workbook.md`, `documentation/cli-reference.md` and `documentation/evaluate-retrieval-procedure.md` with the lifecycle, the migration and the `hash`/`digest` distinction
- [X] T031 Run `git grep` for `check-questions-and-answers`, `import-reference-set`, `export-reference-set`, `to_validation`, `from_validation` and `--strata`; every remaining hit is intentional (historical specs) or fixed
- [X] T032 Run `make lint`
- [X] T033 Run `make test-wip` during the work and remove every `pytestmark = pytest.mark.wip` before committing
- [ ] T034 Run `make test`
- [ ] T035 Run the quickstart scenarios of `specs/125-questions-file-lifecycle/quickstart.md` and `make build-documentation`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependency.
- **Foundational (Phase 2)**: depends on Setup; blocks every story.
- **US1 (Phase 3)**: depends on Foundational.
- **US2 (Phase 4)**: depends on US1 (it reads and writes the same file).
- **US3 (Phase 5)**: depends on Foundational (T007) and can run in parallel with US2.
- **US4 (Phase 6)**: depends on Foundational (T005 writer) and can run in parallel with US2 and US3.
- **US5 (Phase 7)**: depends on US2 (T015).
- **Polish (Phase 8)**: depends on all selected stories.

### Parallel Opportunities

- T008 and T009 are independent fixtures.
- T012 and T013 are independent test files.
- US3 (T019) and US4 (T022) can be developed while US2 is in progress, on different files.
- T025 can be written with T013.

### Within Each Story

- Tests first, then implementation, then the checkpoint.
- Models and the file layer before the commands that use them.

## Implementation Strategy

### MVP First

1. Phase 1 and Phase 2.
2. Phase 3 (US1): the file loads and writes.
3. **Stop and validate**: the reference tests pass.
4. Continue with US2, then US3, US4 and US5.

### Incremental Delivery

Each story leaves a working repository: US1 the file layer, US2 the commands, US3 the grading, US4 the migration, US5 the hash refresh. The migration runs last before the legacy code is deleted so no live file is stranded.
