# Tasks: The cycle of managed documentation

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md)

"Test, then write" means a failing test first, which cites its requirement with `@pytest.mark.requirement("190-managed-documentation", "FR-xxx")`.

## Phase 1: Status (User Stories 1 and 2)

- [X] T001 Add the corpus with known defects in `fixtures/cycle/`, with a README that lists them
- [X] T002 Test, then write `freshness.py` and its record in `indexer.py` (FR-002, FR-003)
- [X] T003 Test, then write `cycle.py` (FR-001, FR-004, FR-005, FR-006, FR-007)
- [X] T004 Test, then write the new answer of `status` (FR-001 to FR-008)
- [X] T005 Measure `status` on 5,000 documents (SC-007)

## Phase 2: Gaps (User Story 3)

- [X] T006 Test, then write `gaps.py` and the command `gaps` (FR-012 to FR-015)

## Phase 3: Labels and vocabulary (User Story 4)

- [X] T007 Test, then write the command `assign-labels` (FR-021)
- [X] T008 Test, then write the clusters as evidence, and drop the anchors of headings (FR-018 to FR-020)

## Phase 4: Profile (User Story 5)

- [X] T009 Test, then write `corpus_profile.py`, on the three surfaces (FR-016, FR-017)

## Phase 5: Transcoding (User Story 6)

- [X] T010 Test, then write the script of the skill, and update the skill and its procedure (FR-009 to FR-011)

## Phase 6: One cycle for all

- [X] T011 Prompt `organise_knowledge_base` and the three skills (FR-022, FR-023, FR-025)
- [X] T012 `build-knowledge-base-procedure.md`, then the pages and references named in the ticket (FR-024)
- [X] T013 Check that no command was removed or renamed (FR-026)
- [X] T014 **Paid**: record again the journeys, and one with delegation, in `features/` (SC-005). Recorded on 2026-12-31: every journey, and the delegation with how to undo the labels in 5 reports of 5. The prompt with a delegation: at least 5 questions searched before any name, and again after the index, in 5 runs of 5
- [X] T015 Two turns on a real corpus, written in the ticket (SC-006)
