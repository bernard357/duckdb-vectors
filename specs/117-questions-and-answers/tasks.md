---

description: "Tasks for questions and answers that travel with the pages"
---

# Tasks: Questions and answers that travel with the pages

**Input**: Design documents from `specs/117-questions-and-answers/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/cli.md), [quickstart.md](quickstart.md)

**Tests**: Included. The project works test first (AGENTS.md): new tests enter with `pytestmark = pytest.mark.wip`, iterate with `make test-wip`, and every `wip` mark is removed before the commit.

**Organization**: Tasks are grouped by user story; each story is testable on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story of the task (US1 to US4)

---

## Phase 1: Setup

**Purpose**: Register the requirements and the fixture the feature files run on

- [ ] T001 Register the markers `FR-062` to `FR-079` as "requirement N of specs/117-questions-and-answers/spec.md" under `[tool.pytest.ini_options] markers` in `pyproject.toml`
- [ ] T002 Run `speckit.agent-bdd.scaffold` on `features/one-file-scores-any-chunking.feature`, `features/existing-judged-questions-become-quotes.feature`, `features/edited-pages-show-up-as-stale-questions.feature` and `features/hsvh-and-engineering-brain-carry-their-questions.feature`, writing unbound step stubs to `tests/test_features_questions_and_answers.py` with `pytestmark = pytest.mark.wip`, reusing the steps of `tests/test_features_annotations_federation.py` (`a copy of`, `duckdb-vectors runs`, `it exits with status`, `the output says`, `the file ... is unchanged`)

---

## Phase 2: Foundational (blocks every story)

**Purpose**: The version 2 model and quote matching that all stories use

- [ ] T003 [P] Write tests in `tests/test_duckdb_vectors_evaluation_reference.py` for version 2 loading: evidence per data-model.md `Evidence.page`, `Evidence.quote`, `Evidence.grade`; refusal of a blank quote and of an item that mixes `chunk` with `page` and `quote` (data-model.md `ReferenceSet.version`); version 1 digest of `fixtures/evaluation/tagged/reference-set.yaml` unchanged; version 2 digest unchanged by order, comments, licence and provenance, changed by a page, quote or grade (FR-064)
- [ ] T004 [P] Write tests in `tests/test_duckdb_vectors_evaluation_quotes.py` (new, `wip`) for `normalize`, `matches` in both directions and partial overlap refused (FR-065, research R3), matching limited to chunks whose `source` is the evidence page, `is_stale` against a page body without front matter and a missing page (research R4), and `resolve` building one `alternatives` group per golden quote with `grades` at the highest matching grade (data-model.md "Resolved question")
- [ ] T005 Extend `Evidence`, `ReferenceQuestion.canonical()` and `ReferenceSet` in `src/duckdb_vectors/evaluation/reference.py` for version 2 per data-model.md `ReferenceSet.version`, `Evidence.chunk`, `Evidence.page`, `Evidence.quote`, `Evidence.grade`, keeping version 1 canonical as `(chunk, grade)`; make `ReferenceQuestion.golden` work for both versions; update `dump_reference_set` to write the header of contracts/questions-and-answers-format.md for version 2 (depends on T003)
- [ ] T006 Create `src/duckdb_vectors/evaluation/quotes.py` with `normalize`, `matches`, `page_body`, `stale_questions(reference, folder)` and `resolve(reference, chunks)` returning items and unreachable ids, per research R1, R3 and R4 (depends on T004, T005)

**Checkpoint**: `make test-wip` passes on T003 and T004.

---

## Phase 3: User Story 1 - One file scores any chunking (Priority: P1) 🎯 MVP

**Goal**: `evaluate-retrieval` and `evaluate-campaign` read `.questions-and-answers.yaml` by default and score quotes on any chunking.

**Independent Test**: a version 2 file in a copy of `fixtures/tagged/`, scored under two chunkings with no `validation.json` (quickstart.md, section 1).

- [ ] T007 [US1] Write the fixture `fixtures/tagged/.questions-and-answers.yaml` by hand from `fixtures/evaluation/tagged/reference-set.yaml`: same 14 questions, each golden chunk replaced by the answer-bearing sentence of its page, per contracts/questions-and-answers-format.md; check that the two refund-policy pages keep their questions apart
- [ ] T008 [P] [US1] Write tests in `tests/test_duckdb_vectors_evaluation_evaluate.py` for the question source order (option, root file, `validation.json`), `questions_from` and `excluded` in the result, and the same digest under two chunker specs (FR-067, contracts/cli.md "Where the questions come from")
- [ ] T009 [P] [US1] Write tests in `tests/test_duckdb_vectors_cli_campaign.py` for `evaluate-campaign` without `--reference-set` reading the root file, with the option winning, and exit 2 when neither exists
- [ ] T010 [US1] Add an optional `chunks` argument to `run_conditions()` in `src/duckdb_vectors/evaluation/evaluate.py`, so the folder is cut once (research R2)
- [ ] T011 [US1] In `src/duckdb_vectors/evaluation/evaluate.py`, give `evaluate_retrieval()` a `reference_set: Path | None` parameter; load the file by the order of contracts/cli.md; for version 2, chunk the folder, call `quotes.resolve`, and record `questions_from: {path, version, digest}` and `excluded: {stale, unreachable}` in the report (depends on T006, T010)
- [ ] T012 [US1] In `src/duckdb_vectors/evaluation/campaign.py`, resolve version 2 sets in `run_campaign()` the same way and add `questions_from` and `excluded` to `campaign.json` (depends on T006, T010)
- [ ] T013 [US1] Add `--reference-set` to `evaluate-retrieval` in `src/duckdb_vectors/cli/evaluate.py`, and make it optional with the root-file default in `evaluate-campaign` in `src/duckdb_vectors/cli/campaign.py`; print the stale and unreachable counts (depends on T011, T012)
- [ ] T014 [US1] Bind the steps of `features/one-file-scores-any-chunking.feature` in `tests/test_features_questions_and_answers.py`, including the version 1 and "never indexed" scenarios (FR-078, FR-079)

**Checkpoint**: quickstart.md section 1, first block, passes; `make test-wip` is green.

---

## Phase 4: User Story 2 - Existing judged questions become quotes (Priority: P1)

**Goal**: a one-off script converts a version 1 set or a work folder into the file, with no model.

**Independent Test**: convert `fixtures/evaluation/tagged/reference-set.yaml` against a copy of `fixtures/tagged/` and compare with T007.

- [ ] T015 [P] [US2] Write tests in `tests/test_scripts_convert_questions_and_answers.py` (new, `wip`) for sentence splitting and best-run choice, the fallback to the first sentences, a candidate absent from the page skipped (research R5), a chunk id that does not resolve stopping with exit 2, `--force`, `--dry-run`, identical output on two runs, and the summary keys of data-model.md "Conversion summary"
- [ ] T016 [US2] Create `scripts/convert_questions_and_answers.py` with `--manifest`, `--from`, `--to`, `--licence`, `--force`, `--dry-run` per contracts/cli.md; read a version 1 file with `load_reference_set` or a work folder with `load_set` and `from_validation`; resolve chunk ids with `chunk_folder`; choose quotes per research R5; drop grade-0 evidence; set data-model.md `ReferenceSet.provenance` `quoted_from`; write with `dump_reference_set`; print the summary, stale questions measured with `quotes.stale_questions` against the folder of `--to` (depends on T006, T015)
- [ ] T017 [US2] Bind the steps of `features/existing-judged-questions-become-quotes.feature` in `tests/test_features_questions_and_answers.py`
- [ ] T018 [US2] Run the script on a copy of `fixtures/tagged/` and compare its output with `fixtures/tagged/.questions-and-answers.yaml` from T007; adjust the fixture or research R5 where they differ

**Checkpoint**: the fixture is reproduced by the script.

---

## Phase 5: User Story 3 - Edited pages show up as stale questions (Priority: P1)

**Goal**: stale and unreachable questions are reported and left out; `check-questions-and-answers` gives an exit status.

**Independent Test**: edit a quoted sentence in a copy of `fixtures/tagged/`, then run the check and the evaluation (quickstart.md, section 1).

- [ ] T019 [P] [US3] Write tests in `tests/test_duckdb_vectors_cli_reference.py` for `check-questions-and-answers`: exit 0 on a fresh file, exit 1 naming the question and the missing quote after an edit or a removed page, exit 2 on a version 1 file, nothing indexed
- [ ] T020 [US3] Add `check-questions-and-answers [FILE]` to `src/duckdb_vectors/cli/campaign.py` per contracts/cli.md, using `quotes.stale_questions`, with `--output text|json`
- [ ] T021 [US3] In `src/duckdb_vectors/evaluation/evaluate.py`, refuse an empty split with exit 2 and a message naming the stale and unreachable counts (FR-074, edge case "every question of a split is stale")
- [ ] T022 [US3] Bind the steps of `features/edited-pages-show-up-as-stale-questions.feature` in `tests/test_features_questions_and_answers.py`, with a custom chunker spec whose window cuts through one quote for the unreachable scenario

**Checkpoint**: every scenario of the three feature files passes under `make test-wip`.

---

## Phase 6: User Story 4 - HSVH and engineering-brain carry their questions (Priority: P2)

**Goal**: the two stores get their file (FR-077). These tasks write outside the repository.

**Independent Test**: quickstart.md, sections 2 and 3.

- [ ] T023 [US4] Run the script with `--dry-run` on HSVH: `--manifest ~/Public/pot42/fixtures/knowledge/HSVH-3.0.2/.duckdb-vectors.yaml --from ~/Public/pot42/fixtures/questions/HSVH-3.0.2/reference-set.yaml`; confirm every chunk id resolves (chunking with `footnotes: keep`) and 528 questions convert
- [ ] T024 [US4] Run the same command without `--dry-run`, writing `~/Public/pot42/fixtures/knowledge/HSVH-3.0.2/.questions-and-answers.yaml`; run `check-questions-and-answers` there and expect exit 0; read the fallback quotes listed in the summary
- [ ] T025 [US4] Score the HSVH baseline from the file under two chunkings, and compare each Pass@20 with the chunk-id results in `~/Public/pot42/fixtures/questions/HSVH-3.0.2/<chunking>/results/` (SC-003); record the figures in `specs/117-questions-and-answers/quickstart.md` under section 2
- [ ] T026 [US4] Ask the user for the licence of the engineering-brain questions, then run the script with `--manifest tmp/kb/engineering-brain/chunking/baseline-none.yaml --from tmp/kb/engineering-brain --to ~/Public/engineering-brain/documentation/.questions-and-answers.yaml`; confirm 617 questions
- [ ] T027 [US4] Run `check-questions-and-answers` in `~/Public/engineering-brain` and report the number of stale questions to the user (SC-004)

---

## Phase 7: Polish

- [ ] T028 [P] Update `fixtures/evaluation/reference-set.template.yaml` to describe version 2 next to version 1
- [ ] T029 [P] Update `documentation/evaluation-workbook.md` ("What is a reference set?") and `documentation/evaluate-retrieval-procedure.md` (where questions live, stale and unreachable questions, the conversion script)
- [ ] T030 [P] Add `check-questions-and-answers` and the `--reference-set` changes to `documentation/cli-reference.md`
- [ ] T031 Record the change under `## Unreleased` in `CHANGES.md`, citing #117
- [ ] T032 Run `make build-documentation`, then `make lint` and `make test-wip`
- [ ] T033 Run `speckit.agent-bdd.verify` and confirm that only FR-064 (covered by unit tests T003), FR-077 (manual, T023 to T027) and none other are left without a scenario
- [ ] T034 Remove every `wip` mark from `tests/`, then run `make test`

---

## Dependencies

- Phase 1 → Phase 2 → stories.
- US1 (Phase 3) needs T005 and T006. US2 needs T006 and the fixture of T007 for its comparison (T018). US3 needs T006 and the evaluation wiring of T011.
- US4 needs US2 (the script) and US3 (the check).
- Polish runs last; T029 to T031 can start once the command names are final (after T020).

```text
T001 ─ T002
T003 ─ T005 ─┐
T004 ────────┴ T006 ─┬─ US1: T007, T008, T009 → T010 → T011, T012 → T013 → T014
                     ├─ US2: T015 → T016 → T017 → T018
                     └─ US3: T019 → T020 → T021 → T022
US2 + US3 ─ US4: T023 → T024 → T025 ; T026 → T027
```

## Parallel examples

- Phase 2: T003 and T004 (two test modules).
- US1: T007, T008 and T009 (fixture and two test modules).
- After T006: US2's T015 and US3's T019 can be written while US1 is implemented.
- Polish: T028, T029 and T030.

## Implementation strategy

1. **MVP**: Phases 1 to 3. A hand-written version 2 fixture is scored on any chunking, and the evaluation commands read the file by default.
2. **Increment**: Phase 4, so that existing questions are migrated rather than rewritten.
3. **Increment**: Phase 5, so that no score silently counts a changed page.
4. **Delivery**: Phase 6 on the two real stores, then Phase 7 and the gate.
