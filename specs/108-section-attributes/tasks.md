# Tasks: Section attributes

**Input**: Design documents from `specs/108-section-attributes/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md)

**Tests**: The spec has acceptance scenarios, so each story has its feature file, bound in `tests/test_features_section_attributes.py`, next to the module tests.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1 to US4)

---

## Phase 1: Setup

**Purpose**: Fixtures and scenarios shared by the four stories

- [x] T001 [P] Write a page with nested headings, heading calls, nested notes, an undefined call, an uncalled note and a fenced call in `fixtures/markdown/breadcrumbs-notes.md`
- [x] T002 [P] Write a page whose front matter owns the breadcrumbs of one section, with a stale sidematter, in `tests/fixtures/sidematter/breadcrumbs-notes.md`
- [x] T003 Draft the feature files `features/breadcrumbs-follow-the-section-boundary.feature`, `features/attributes-are-placed-before-or-after-the-chunk.feature`, `features/old-settings-name-their-replacement.feature` and `features/a-scenario-is-a-manifest.feature`, rewrite `features/a-footnote-travels-with-its-call.feature` and `features/one-chunking-setting-everywhere.feature`, and register FR-012 to FR-015 in `pyproject.toml`

---

## Phase 2: Foundational

**Purpose**: One section boundary for the chunker and `annotate`

- [x] T004 Add `Section` and `outline()`, and derive `sections()` from it, in `src/duckdb_vectors/chunkers/markdown.py`
- [x] T005 Remove the `footnotes` and `note_words` options, the trailer and `section.headings` from `src/duckdb_vectors/chunkers/markdown.py`, with `REMOVED_OPTIONS` messages

**Checkpoint**: chunks keep their footnotes where written, and the outline gives the breadcrumbs

---

## Phase 3: User Story 1 - Breadcrumbs and notes are written per section (Priority: P1) 🎯 MVP

- [x] T006 [US1] Implement `section_attributes`, `page_attributes`, `merge_attributes`, `apply_attributes` and `stale_attributes` in `src/duckdb_vectors/annotation/sections.py`
- [x] T007 [US1] Refresh attributes on every `annotate` run and on `--from-pack` in `src/duckdb_vectors/annotation/annotate.py`
- [x] T008 [US1] Add stale attributes to `annotate --check` in `src/duckdb_vectors/cli/annotate.py`
- [x] T009 [P] [US1] Test derivation, merge, ownership and the check in `tests/test_duckdb_vectors_annotation_sections.py`

---

## Phase 4: User Story 2 - Attributes are placed before or after the chunk (Priority: P1)

- [x] T010 [US2] Add `project_placed`, multi-line `render_block` and `projected_text` in `src/duckdb_vectors/tagging.py`
- [x] T011 [US2] Add `prefix_fields`, `suffix_fields` and `bm25` with flag, environment and manifest precedence in `src/duckdb_vectors/config.py` and `src/duckdb_vectors/manifest.py`
- [x] T012 [US2] Embed both blocks and write them to the `tags` column in `src/duckdb_vectors/store.py`
- [x] T013 [US2] Add `--prefix-field`, `--suffix-field` and `--bm25` to `index`, `tags`, `pool-passages` and `status` in `src/duckdb_vectors/cli/`
- [x] T014 [US2] Write the prefix and suffix blocks in `init` from the reserved keys of existing sidematter in `src/duckdb_vectors/cli/manage.py`
- [x] T015 [P] [US2] Test placement, precedence, re-embedding and the old flags in `tests/test_duckdb_vectors_tagging.py`, `tests/test_duckdb_vectors_config.py` and `tests/test_duckdb_vectors_cli.py`

---

## Phase 5: User Story 3 - Old settings fail with their replacement (Priority: P2)

- [x] T016 [US3] Add `REMOVED_KEYS` for `tags`, `chunking.footnotes` and `chunking.note_words` in `src/duckdb_vectors/manifest.py`
- [x] T017 [P] [US3] Test the messages in `tests/test_duckdb_vectors_manifest.py` and `tests/test_duckdb_vectors_chunkers.py`

---

## Phase 6: User Story 4 - A scenario is a manifest (Priority: P2)

- [x] T018 [US4] Replace tag sets with `Scenario` and the `baseline` and `scenario` conditions in `src/duckdb_vectors/evaluation/evaluate.py`
- [x] T019 [US4] Add the projection options and the scenario name to `evaluate-retrieval`, and remove `--tags`, `--free-tags` and `--placements`, in `src/duckdb_vectors/cli/evaluate.py`
- [x] T020 [US4] Fix `compare_results` for a stratum named `all` in `src/duckdb_vectors/evaluation/evaluate.py`
- [x] T021 [P] [US4] Test two scenario manifests and the workflow in `tests/test_duckdb_vectors_evaluation_evaluate.py` and `tests/test_duckdb_vectors_cli_workflow.py`

---

## Phase 7: Polish and cross-cutting concerns

- [x] T022 [P] Port `scripts/benchmark_chunking_strategies.py`, `scripts/make_chunking_manifests.py` and `scripts/benchmark_tagged.py` to the new settings
- [x] T023 [P] Update the manifest, configuration, tags, chunkers and CLI references, the procedures and the quickstart in `documentation/`, with a historical note on the results workbooks
- [x] T024 Record the breaking change in `CHANGES.md`
- [x] T025 Pass `make lint`, `make test` and `make build-documentation`
- [x] T026 Run the end-to-end check: annotate, index and search the fixture page, then `annotate --check` after a change of `max_depth`
- [x] T027 [P] [US4] Add the ready-made scenarios `fixtures/scenarios/title.yaml`, `breadcrumbs.yaml` and `path.yaml`, and document them in `documentation/evaluate-retrieval-procedure.md`
- [x] T028 [US4] Drive `scripts/benchmark_tagged.py` by scenario manifests with `--scenario`, drop the `tags_bm25` condition and `--tag-field`, and test it in `tests/test_scripts_benchmark_tagged.py`
