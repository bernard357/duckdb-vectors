# Tasks: Retrieval annotations federation

**Input**: Design documents from `specs/110-annotations-federation/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md)

**Tests**: The spec has acceptance scenarios, so each story has its feature file, bound in `tests/test_features_annotations_federation.py`, next to the module tests.

**Retrofit**: The tasks were written after the code, from the commits of the issue, and are all checked. The open items of the issue that need data or a person are listed last, unchecked.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1 to US8)

---

## Phase 1: Setup

**Purpose**: Fixtures, markers and feature files shared by the eight stories

- [x] T001 Register FR-036 to FR-061 in `pyproject.toml`
- [x] T002 [P] Write the assessment fixture `fixtures/assessment/`: three pages, `expected.topics.yaml` and `expected.skos.ttl`
- [x] T003 [P] Write the replayable topics fixture `fixtures/topics/`: a manifest, `pages/.topics.yaml`, two pages and `expected.txt`
- [x] T004 [P] Write the reference set `fixtures/evaluation/tagged/reference-set.yaml` and the template `fixtures/evaluation/reference-set.template.yaml`
- [x] T005 [P] Add the scenarios `context`, `notes`, `skos-labels`, `skos-hierarchy`, `topics` and `breadcrumbs-notes-context` to `fixtures/scenarios/`
- [x] T006 Draft one feature file per user story in `features/`, tagged `@FR-xxx`

---

## Phase 2: Foundational

**Purpose**: Vocabularies as dot files at the root of the pages

- [x] T007 Make `.skos.ttl` and `.skos.yaml` the default of `skos.scheme`, read the legacy names with a warning, and add `topics.scheme` in `src/duckdb_vectors/manifest.py`
- [x] T008 Confirm that no chunker pattern in `src/duckdb_vectors/chunkers/filesystem.py` and no page list in `src/duckdb_vectors/annotation/documents.py` matches `.ttl` or `.yaml`, so the vocabulary files need no filter of their own
- [x] T009 [P] Test that no vocabulary file is indexed, listed, counted as a documentation page or linted in `tests/test_duckdb_vectors_vocabulary_files.py`, with `make print-markdown-files`

**Checkpoint**: a vocabulary file sits next to the pages and never becomes one

---

## Phase 3: User Story 1 - A collection proposes its own vocabulary (Priority: P1)

- [x] T010 [US1] Implement the candidates, the kind weights, the furniture share, the folding of variants and the bound in `src/duckdb_vectors/annotation/assessment.py`
- [x] T011 [US1] Add `assess-skos` and `assess-topics` with `--max-topics`, `--check`, `--force` and `--dry-run` in `src/duckdb_vectors/cli/assess.py`, and keep `init-skos` as a deprecated alias in `src/duckdb_vectors/cli/manage.py`
- [x] T012 [US1] Add `make assess-skos`, `make assess-topics`, `make lint-skos` and `make lint-topics`, and commit the curated vocabularies of `documentation/`
- [x] T013 [P] [US1] Test the proposal, the bound, the refusal and the check in `tests/test_duckdb_vectors_assessment.py` and `tests/test_duckdb_vectors_cli_assess.py`

---

## Phase 4: User Story 2 - Sections carry the topics of the collection (Priority: P1)

- [x] T014 [US2] Implement `load_topics`, `validate_topics`, the matcher, `apply_topics` and `stale_topics` in `src/duckdb_vectors/annotation/topics.py`
- [x] T015 [US2] Put the topics of the page and of its section on every chunk under the reserved `topics` key in `src/duckdb_vectors/chunkers/sidematter.py`
- [x] T016 [US2] Fix the topics scenario to project `$.topics[*]`, not the JSON list, in `fixtures/scenarios/topics.yaml`
- [x] T017 [P] [US2] Test matching, front matter ownership, the projection of the fixture and the check in `tests/test_duckdb_vectors_annotation_topics.py`

---

## Phase 5: User Story 3 - Free annotations need no model (Priority: P1)

- [x] T018 [US3] Add `apply_derived`, `stale_derived` and `annotate_derived` in `src/duckdb_vectors/annotation/annotate.py`
- [x] T019 [US3] Run `annotate` without `annotation.model`, add `--no-context`, and expect a `crc` in `--check` only when contexts are in use, in `src/duckdb_vectors/cli/annotate.py`
- [x] T020 [P] [US3] Test the free annotations, `--no-context`, the dry run and the refusals in `tests/test_duckdb_vectors_cli_workflow.py`

---

## Phase 6: User Story 4 - Verified questions travel with the corpus (Priority: P1)

- [x] T021 [US4] Implement `ReferenceSet`, its checks, its digest, `to_validation` and `from_validation` in `src/duckdb_vectors/evaluation/reference.py`
- [x] T022 [US4] Add `export-reference-set` and `import-reference-set` in `src/duckdb_vectors/cli/evaluate.py`
- [x] T023 [P] [US4] Test the round trip, the digest, the refusals and `--force` in `tests/test_duckdb_vectors_evaluation_reference.py` and `tests/test_duckdb_vectors_cli_reference.py`

---

## Phase 7: User Story 5 - A campaign measures every projection at once (Priority: P1)

- [x] T024 [US5] Implement the scenario checks, the single baseline, the Holm correction and `campaign.json` in `src/duckdb_vectors/evaluation/campaign.py`
- [x] T025 [US5] Record the digests of `.skos.ttl`, `.skos.yaml` and `.topics.yaml` in `campaign.json` with `vocabulary_digests`
- [x] T026 [US5] Add `evaluate-campaign` in `src/duckdb_vectors/cli/evaluate.py`
- [x] T027 [P] [US5] Test the campaign, the refusal, the result files and the vocabularies in `tests/test_duckdb_vectors_cli_campaign.py`

---

## Phase 8: User Story 6 - One page says which annotation to try (Priority: P2)

- [x] T028 [US6] Write `documentation/annotations-workbook.md`, the five method pages and `documentation/evaluation-workbook.md`
- [x] T029 [US6] Add the group "Prepare retrieval annotations" to `documentation/.vitepress/sidebar.json`, and link the existing procedures to it

---

## Phase 9: User Story 7 - Agents annotate and evaluate with skills (Priority: P2)

- [x] T030 [US7] Write `skills/annotate-duckdb-vectors/` with `assess_collection.py`, `inspect_annotations.py` and `write_scenarios.py`
- [x] T031 [US7] Write `skills/evaluate-duckdb-vectors/` with `validate_reference_set.py`, `run_campaign.py` and `summarize_campaign.py`
- [x] T032 [US7] Lint `skills/` in `make lint`, and point `skills/search-duckdb-vectors/SKILL.md` to both skills
- [x] T033 [P] [US7] Run every script as an agent does in `tests/test_skills_scripts.py`

---

## Phase 10: User Story 8 - A benchmark repeats the campaign over a matrix (Priority: P3)

- [x] T034 [US8] Write `scripts/benchmark_annotations.py`: the matrix, one campaign per model and one table
- [x] T035 [P] [US8] Test the matrix, the dry run, two models and a broken reference set in `tests/test_scripts_benchmark_annotations.py`

---

## Phase 11: Polish and cross-cutting concerns

- [x] T036 Fix the input window of `local:` and `huggingface:` models in `src/duckdb_vectors/tag_stats.py`
- [x] T037 Bind the feature files in `tests/test_features_annotations_federation.py`, then verify that every requirement has a scenario
- [x] T038 [P] Update `documentation/cli-reference.md`, `documentation/manifest-reference.md`, `documentation/tags-reference.md` and the procedures that link to the new pages
- [x] T039 Record the changes in `CHANGES.md`
- [x] T040 Pass `make lint`, `make test` and `make build-documentation`
- [x] T041 Run the end-to-end check on a copy of `fixtures/topics/`: `assess-topics --check`, `annotate`, `index`, and `search "return label"`
- [ ] T042 Run a campaign of the annotation scenarios on a public corpus with a verified reference set, and report it in the method pages
- [ ] T043 Report the outcome of the #109 measurement in issue #109
