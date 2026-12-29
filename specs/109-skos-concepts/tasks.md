# Tasks: SKOS concepts in the knowledge base

**Input**: Design documents from `specs/109-skos-concepts/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md)

**Tests**: The spec has acceptance scenarios, so each story has its feature file, bound in `tests/test_features_skos_concepts.py`, next to the module tests.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1 to US5)

---

## Phase 1: Setup

**Purpose**: Dependency, fixtures and feature files shared by the five stories

- [x] T001 Add the optional extra `skos = ["rdflib>=7"]`, add `rdflib` to `dev`, and register FR-016 to FR-035 in `pyproject.toml`
- [x] T002 [P] Write the fixture knowledge base `fixtures/skos/`: `skos.ttl`, `skos.yaml`, `.duckdb-vectors.yaml` and five Markdown pages covering a synonym, a broader hit, a narrower hit, a shared label, a hidden label, a page-level subject and a front matter subject
- [x] T003 [P] Write the expected subjects of `fixtures/skos/` in `fixtures/skos-expected/subjects.yaml`
- [x] T004 [P] Write `fixtures/skos/invalid/syntax.ttl`, `cycle.ttl`, `no-label.ttl` and `two-labels.ttl`
- [x] T005 [P] Write the scenario manifests `fixtures/skos/skos-labels.yaml` and `fixtures/skos/skos-hierarchy.yaml`
- [x] T006 Draft one feature file per user story in `features/`, tagged `@FR-xxx`

---

## Phase 2: Foundational

**Purpose**: One model of the scheme, read by every story

- [x] T007 Implement `Policy`, `Concept`, `Scheme`, `load_scheme`, prefixed names, label choice, one-hop expansion and the matcher in `src/duckdb_vectors/skos.py`
- [x] T008 Add `SkosConfig` to `src/duckdb_vectors/manifest.py` and `skos_scheme` to `src/duckdb_vectors/config.py`
- [x] T009 [P] Test parsing, prefixed names, labels, expansion, matching and the missing extra in `tests/test_duckdb_vectors_skos.py`

**Checkpoint**: a scheme loads from the manifest and matches labels in text

---

## Phase 3: User Story 1 - A knowledge base starts a concept scheme (Priority: P1)

- [x] T010 [US1] Add the scheme and policy templates to `src/duckdb_vectors/skos.py`
- [x] T011 [US1] Add `init-skos` and `--skos-scheme` in `src/duckdb_vectors/cli/manage.py` and `src/duckdb_vectors/cli/_common.py`
- [x] T012 [P] [US1] Test `init-skos`, the refusal, the manifest edit and the precedence in `tests/test_duckdb_vectors_cli.py` and `tests/test_duckdb_vectors_config.py`

---

## Phase 4: User Story 2 - Pages are annotated with concepts (Priority: P1)

- [x] T013 [US2] Implement `section_subjects`, `pdf_subjects`, `apply_subjects` and `stale_subjects` in `src/duckdb_vectors/annotation/skos.py`
- [x] T014 [US2] Refresh subjects in `annotate` and `apply_pack` in `src/duckdb_vectors/annotation/annotate.py`, and in `annotate --check` in `src/duckdb_vectors/cli/annotate.py`
- [x] T015 [P] [US2] Test matching per section and per PDF page, shared labels, front matter ownership, idempotence and the check in `tests/test_duckdb_vectors_annotation_skos.py`

---

## Phase 5: User Story 3 - Concepts are projected into the embedded text (Priority: P1)

- [x] T016 [US3] Add `union_subjects` to `src/duckdb_vectors/chunkers/sidematter.py`, call it in `src/duckdb_vectors/chunkers/markdown.py` and `src/duckdb_vectors/chunkers/pdf.py`, and let `reserve` take lists in `src/duckdb_vectors/chunkers/filesystem.py`
- [x] T017 [US3] Resolve the reserved `skos` mapping before etags in `src/duckdb_vectors/indexer.py`
- [x] T018 [P] [US3] Test the union, the resolution, the projection and the partial re-embedding in `tests/test_duckdb_vectors_chunkers_sidematter_slugs.py`, `tests/test_duckdb_vectors_tagging.py` and `tests/test_duckdb_vectors_indexer.py`

---

## Phase 6: User Story 4 - The knowledge base is a graph (Priority: P2)

- [x] T019 [US4] Write and refresh `concepts`, `concept_edges` and `chunk_subjects` in `src/duckdb_vectors/store.py`, called from `src/duckdb_vectors/indexer.py`
- [x] T020 [US4] Add `graph --format mermaid|turtle` in `src/duckdb_vectors/cli/knowledge.py`
- [x] T021 [P] [US4] Test the tables, the recursive query, the pruning and both exports in `tests/test_duckdb_vectors_store.py` and `tests/test_duckdb_vectors_cli.py`

---

## Phase 7: User Story 5 - A broken scheme does not reach the embeddings (Priority: P2)

- [x] T022 [US5] Implement the policy check in `src/duckdb_vectors/skos.py`
- [x] T023 [US5] Add `init-skos --check`, and report the scheme in `status`, in `src/duckdb_vectors/cli/manage.py` and `src/duckdb_vectors/cli/knowledge.py`
- [x] T024 [P] [US5] Test every finding, the exit codes and the parse error in `tests/test_duckdb_vectors_skos.py` and `tests/test_duckdb_vectors_cli.py`

---

## Phase 8: Polish and cross-cutting concerns

- [x] T025 Bind the feature files in `tests/test_features_skos_concepts.py`, then verify that every requirement has a scenario
- [x] T026 Extend `tests/test_duckdb_vectors_cli_workflow.py`: `init-skos`, `annotate`, `index` with `skos-hierarchy.yaml`, then `search "database"`
- [x] T027 [P] Update `documentation/tags-reference.md`, `documentation/manifest-reference.md`, `documentation/configuration-reference.md`, `documentation/cli-reference.md` and `documentation/inspect-knowledge-base-procedure.md`
- [x] T028 [P] Write `documentation/organize-concepts-with-skos-procedure.md` and add it to `documentation/.vitepress/sidebar.json`
- [x] T029 Record the feature and the `skos` extra in `CHANGES.md`
- [x] T030 Pass `make lint`, `make test` and `make build-documentation`
- [x] T031 Run the end-to-end check on a copy of `fixtures/skos/`: `init-skos --check`, `annotate`, `index`, `search "database"`, a label edit, and `graph --format mermaid`
- [ ] T032 Measure the labels and hierarchy scenarios with `evaluate-retrieval` on one corpus, and report the result in `specs/64-tagged-retrieval/tagged-retrieval-results-workbook.md`
