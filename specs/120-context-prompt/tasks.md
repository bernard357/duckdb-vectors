---

description: "Tasks for section contexts under context, with a tunable prompt"
---

# Tasks: Section contexts under `context`, with a tunable prompt

**Input**: Design documents from `specs/120-context-prompt/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md)

**Tests**: Included. Tests enter with `pytestmark = pytest.mark.wip`, iterate with `make test-wip`, and every `wip` mark is removed before the commit.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story of the task (US1 to US3)

---

## Phase 1: Setup

- [X] T001 Register the markers `FR-106` to `FR-113` as "requirement N of specs/120-context-prompt/spec.md" in `pyproject.toml`
- [X] T002 Run `speckit.agent-bdd.scaffold` on the three feature files of this spec, writing step stubs to `tests/test_features_context_prompt.py`

---

## Phase 2: Foundational

- [X] T003 [P] Write tests in `tests/test_duckdb_vectors_generation.py` for `custom_prompt`: text, file in both formats, text equal to the default, missing placeholders, wrong order, unknown placeholders
- [X] T004 Add `parse_prompt`, `is_prompt_text`, `check_prompt`, `custom_prompt`, `Prompt.digest`, `Prompt.label` and `Prompt.cache_parts` to `src/duckdb_vectors/generation/prompts.py` (depends on T003)

---

## Phase 3: User Story 1 - Contexts sit at `context` (Priority: P1)

- [X] T005 [US1] Update the merge and legacy tests in `tests/test_duckdb_vectors_annotation_annotate.py` to the `context` key; add migration tests for both write targets and for PDF files, with a model that refuses every call (FR-106, FR-107)
- [X] T006 [US1] Write `context` in `merge_sections` and read it with `entry_context` in `src/duckdb_vectors/annotation/annotate.py`; add `migrate_contexts`, `legacy_documents`, and the migration step of `apply_derived` (FR-106, FR-107)
- [X] T007 [US1] List legacy pages in `stale_derived` and update the `--check` message in `src/duckdb_vectors/cli/annotate.py` (FR-108)
- [X] T008 [US1] Replace `$.retrieval.context` with `$.context` in tests, fixtures, scripts, the annotation skill and the documentation
- [X] T009 [US1] Bind `features/contexts-sit-at-context.feature`

---

## Phase 4: User Story 2 - The manifest tunes the prompt (Priority: P1)

- [X] T010 [P] [US2] Write tests in `tests/test_duckdb_vectors_manifest.py` for `prompts` as text, as a file, absent, wrong, and unknown (FR-109, FR-110)
- [X] T011 [US2] Add `PromptsConfig` and `_resolve_prompts` to `src/duckdb_vectors/manifest.py` (FR-109, FR-110)
- [X] T012 [US2] Pass the prompt through `blocks_for`, the cache key and the report in `src/duckdb_vectors/annotation/annotate.py`, and from the manifest in `src/duckdb_vectors/cli/annotate.py` (FR-111, FR-112)
- [X] T013 [US2] Bind `features/the-manifest-tunes-the-context-prompt.feature`

---

## Phase 5: User Story 3 - `init` shows the prompt (Priority: P2)

- [X] T014 [US3] Write tests in `tests/test_duckdb_vectors_cli.py` for the `prompts` section and the `context: $.context` proposal (FR-113)
- [X] T015 [US3] Render the prompt and propose the new key in `src/duckdb_vectors/cli/manage.py` (FR-113)
- [X] T016 [US3] Bind `features/init-shows-the-context-prompt.feature`

---

## Phase 6: Polish

- [X] T017 Update the manifest, CLI and tags references, the model-context workbook and the generation procedure; run `make build-documentation`
- [X] T018 Record the change in `CHANGES.md` with upgrade notes
- [X] T019 Run `make lint`, `make test` and the end-to-end check on a copy of `fixtures/tagged/`
- [X] T020 Run `speckit.agent-bdd.verify` and confirm FR-106 to FR-113 each have a scenario
