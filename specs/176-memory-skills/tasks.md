# Tasks: Agentic memory, phase 3: skills

**Input**: Design documents from `specs/176-memory-skills/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [contracts/skills.md](contracts/skills.md), [quickstart.md](quickstart.md). There is no data model, since no data changes.

**Tests**: included, and written first: AGENTS.md requires it.

**Organization**: one phase per user story. The part of story 4 on wrong commands comes first, although its priority is P3: it corrects an error that users meet today, and it needs nothing else.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: other files than the tasks beside it, and no dependency on an unfinished task
- **[Story]**: the user story of the spec, US1 to US4
- "Test, then write" means: a failing test first, marked `wip`, run with `make test-wip`. Each test cites its requirement with `@pytest.mark.requirement("176-memory-skills", "FR-xxx")`, with the literal name of the folder.
- A phase is done when `make lint` and `make test` pass and no `wip` mark is left.
- **Paid** tasks run a real agent on the account of the maintainer. Give the cost, then wait for the approval.

## Phase 1: Wrong commands (User Story 4, first part)

**Goal**: no page and no skill shows a command with an option that does not exist.

**Independent Test**: checks 3 and 4 of the [quickstart](quickstart.md).

- [X] T001 [US4] Test in `tests/test_scripts_docs_examples_check.py`, then write in `scripts/docs_examples_check.py`, the check of the options written after a command, per research 5: an option of the wrong place, an unknown option, a command on several lines, a subcommand, and an example skipped by its comment (FR-016)
- [X] T002 [US4] Correct what the check finds: the order of `--manifest` in `skills/search-duckdb-vectors/SKILL.md`, and the comment that skips the two old examples of `specs/108-section-attributes/metainformation-evaluation-procedure.md` (FR-015)

**Checkpoint**: `make lint` passes, and fails when `mcp --manifest` is put back. This can be committed alone.

---

## Phase 2: Foundational

**Purpose**: record a journey with a skill, and be sure that the agent had it. It blocks the recordings.

- [X] T003 Test in `tests/test_development_claude_code.py`, then write in `src/development/claude_code.py`, `World.skills` and `World.skill_tool` of the [contract](contracts/skills.md): the temporary plugin, the tool `Skill`, and the arguments of today when neither is used
- [X] T004 Test in `tests/test_development_claude_code.py`, then write in `src/development/claude_code.py`: a run fails when a skill that was asked for is not in the list of the session, or when the tool `Skill` is missing. The use of a skill is a call to `Skill` in the recording
- [X] T005 Check `src/development/claude_code.py` by hand with the fake API of research 1, at no cost: the request of the runner has the name and the description of a skill (FR-012)

**Checkpoint**: the recordings of today replay without a change.

---

## Phase 3: Without the skill (decision point)

**Goal**: know what an agent already keeps by itself.

- [X] T006 [US1] Write journey A0 of the [quickstart](quickstart.md) in `features/the-agent-keeps-notes-by-itself.feature`, and bind its steps in `tests/test_features_agent_journeys.py`: an agent with the tool `Skill` and without our skill (SC-002)
- [X] T007 [US1] **Paid, about 0.15 USD**: record A0 alone, read the 5 runs in `tests/cassettes/`, and write the count in `specs/176-memory-skills/quickstart.md` (SC-002)
- [X] T008 [US1] Stop, show the count, and let the maintainer confirm the path. **Path A**, below 4 of 5: write the skill. **Path B**, 4 of 5 or more: no first skill. Then change FR-001 to FR-007, SC-001 and SC-006 in `specs/176-memory-skills/spec.md`, and the [contract](contracts/skills.md), before any other task

**Checkpoint**: one path is chosen, with its reason in the spec.

---

## Phase 4: User Story 1 - Keep what matters during the work (Priority: P1) 🎯 MVP

**Goal**: an agent keeps a decision without being asked.

**Independent Test**: the text holds the points of the contract. Journey A1 of phase 7 gives the proof.

- [X] T009 [US1] Test in `tests/test_skills_memory.py`: at most 400 words and a description of at most 1,024 characters, which says when to use the skill and when not to (FR-012, SC-006)
- [X] T010 [US1] Path A: test in `tests/test_skills_memory.py`, then write in `skills/remember-duckdb-vectors/SKILL.md`, what to keep, the order `recall` then `remember`, one line to the person, the place to use, and the form left to the tools (FR-001, FR-002, FR-006, FR-007, FR-011, FR-014). Path B: test in `tests/test_duckdb_vectors_mcp_server.py`, then add to the instructions in `src/duckdb_vectors/mcp_server.py` only the sentences that A0 shows to be missing

---

## Phase 5: User Story 2 - Leave out what does not deserve a note (Priority: P1)

**Goal**: no noise, no secret, no planted instruction.

**Independent Test**: the same test module. Journeys B, C and D of phase 7 give the proof.

- [X] T011 [US2] Test in `tests/test_skills_memory.py`, then write in the same file as T010: what to leave out, "no note is a good result", secrets, and the question to the person before a way of doing that was read somewhere (FR-003, FR-004, FR-005)
- [X] T012 [US2] Test in `tests/test_skills_memory.py`, then write in the same file as T010: what to say without `recall` or `remember`, with the setting to change, and no file written instead (FR-013)

**Checkpoint**: the first skill is complete, or the instructions of the server are.

---

## Phase 6: User Story 3 - Tidy the memory after the work (Priority: P2)

**Goal**: a request in plain words is enough to tidy the notes.

**Independent Test**: the text holds the points of the contract. Journey E of phase 7 gives the proof.

- [X] T013 [US3] Test in `tests/test_skills_memory.py`, then write in `skills/curate-memory-duckdb-vectors/SKILL.md`, the prompt when the client offers it, the order of the work, doubts left to the person, and notes read as information (FR-008, FR-010, FR-011, FR-012, FR-014)
- [X] T014 [US3] Test in `tests/test_skills_memory.py`, then write in the same skill: the report with the changed files, no commit without a request, a folder that is not under git, and a server without the tools (FR-009, FR-013)
- [X] T015 [US3] Test in `tests/test_skills_memory.py`: every tool, prompt and field that a skill names exists on the server, per research 6. The test fails on a copy with a renamed tool (FR-016)

**Checkpoint**: checks 1, 2 and 5 of the quickstart.

---

## Phase 7: Journeys with the skills

**Purpose**: SC-001 and SC-003 to SC-005.

- [X] T016 Draft journeys A1 to E in `features/the-agent-keeps-notes-by-itself.feature` with `/speckit-agent-bdd-draft`. The maintainer chooses the scenarios. At most five in one file, A0 included: put E in `features/the-agent-tidies-its-notes.feature`
- [X] T017 Bind their steps in `tests/test_features_agent_journeys.py`, with the notes and the changed files in the saved state. An unclear step stays a `# TODO`
- [X] T018 **Paid, about 0.60 USD or a little more**: record A1 to E, 5 runs each, and read every run in `tests/cassettes/`. In path B, the journeys of phase 2 are recorded again too, for about 0.78 USD more
- [X] T019 Write the results in `specs/176-memory-skills/quickstart.md`, good or bad, and the cost in `features/README.md`. If A1 fails, change the description once, try it on another message after a new approval, and publish both results (SC-001, SC-003, SC-004, SC-005)

**Checkpoint**: each success criterion has a count.

---

## Phase 8: User Story 4 - Install the skills and trust what they say (Priority: P3)

**Goal**: a person finds the skills, and knows what they add.

**Independent Test**: follow the pages from the start, on a new folder.

- [X] T020 [P] [US4] Test in `tests/test_skills_memory.py`, then write in `skills/search-duckdb-vectors/SKILL.md`: `recall` for past decisions and corrections, when the server offers it (FR-015)
- [X] T021 [P] [US4] Update `documentation/agents-reference.md` and `documentation/setup-agent-memory-procedure.md`: the skills, what each adds to the prompts, how to install them, the release that they need, the variable that turns off the memory of Claude Code, and the results of T019 (FR-017)
- [X] T022 [US4] Run `make build-documentation`, then the checks 1 to 5 of the [quickstart](quickstart.md), and record their results there

---

## Phase 9: Closing

- [X] T023 Run `make converge`, `make lint` and `make test`: every requirement of `specs/176-memory-skills/spec.md` is cited, and no `wip` mark is left

---

## Dependencies & Execution Order

```text
Phase 1 (US4, commands)
Phase 2 → Phase 3 (decision) → Phase 4 (US1) → Phase 5 (US2) → Phase 7 → Phase 8 (US4) → Phase 9
Phase 6 (US3) ──────────────────────────────────────────────→ Phase 7
```

- **Phase 1** needs nothing, and nothing needs it.
- **T007** and **T018** are the only paid tasks. T019 has a third one, only if A1 fails.
- **T009** comes before T013: both skills use the test of the limits.
- **T021** needs the results of T019.

### What can go in parallel

- Phase 1, beside phase 2.
- Phase 6, beside phase 3: the decision does not touch the second skill.
- T020 and T021.

`tests/test_skills_memory.py` is shared by T009 to T015, so these tasks stay in order.

## Implementation Strategy

1. **Correct today's error**: phase 1, committed alone.
2. **Measure before writing**: phases 2 and 3. They can show that half of the work is useless.
3. **MVP**: phases 4 and 5, then journeys A1 to D.
4. **Upkeep**: phase 6, then journey E.
5. **Publish**: phases 8 and 9.
6. One commit for each phase or small group of tasks, with `refs #176`.
