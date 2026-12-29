# Implementation Plan: Agentic memory, phase 3: skills

**Branch**: `main` (no branch created for features) | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/176-memory-skills/spec.md`, GitHub issue #176.

## Summary

Write two skills: one that makes an agent keep notes during its work, one that tidies them on a request in plain words. Measure first what an agent does without the first skill, since the server already tells it to keep decisions. Correct the search skill, and make lint find a command with a wrong option.

## Technical Context

**Language/Version**: Markdown for the skills. Python 3.12+ for the tests and the runner. No change in TypeScript

**Primary Dependencies**: none new. Claude Code only to record the journeys

**Storage**: N/A. The skills use the notes of phase 1, through the tools of phase 2

**Testing**: pytest without a network, and up to six recorded journeys

**Target Platform**: any agent that reads skills and speaks MCP

**Project Type**: texts shipped in the repository, not in the Python package

**Performance Goals**: N/A

**Constraints**: 400 words for each skill, 1,024 characters for its description; no script in the skills; no generation model in the package

**Scale/Scope**: 2 new skills, 1 corrected, 1 check extended, 1 feature file, 3 documentation pages

No clarification is open: see [research.md](research.md). There is no data model, since no data changes.

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Pass: no dependency, no script, and the first skill is dropped if it adds nothing |
| II. Retrieval quality is measured | Pass | Pass: search does not change |
| III. House conventions | Pass | Pass: the runner stays in `src/development/`, the check in `scripts/` |
| IV. Verification gate | Pass | Pass: unit tests for the texts, recorded journeys for what an agent does. No answer of the package changes, so the conformance set does not either |
| V. Tag-driven releases | Pass | Pass: the skills need a release later than v261227, and they say so |
| VI. Documentation discipline | Pass | Pass: existing pages change, none is added |

No violation is left to justify.

## Project Structure

### Documentation (this feature)

```text
specs/176-memory-skills/
├── spec.md, plan.md, research.md, quickstart.md
├── contracts/skills.md
├── checklists/requirements.md
└── tasks.md                    # /speckit.tasks
```

### Source Code (repository root)

```text
skills/
├── remember-duckdb-vectors/SKILL.md        # new, if A0 is below 4 of 5
├── curate-memory-duckdb-vectors/SKILL.md   # new
└── search-duckdb-vectors/SKILL.md          # recall, and the order of --manifest

src/development/claude_code.py              # loads skills
scripts/docs_examples_check.py              # options of the commands
features/the-agent-keeps-notes-by-itself.feature   # new
tests/test_skills_memory.py                 # new
tests/test_development_claude_code.py, tests/test_scripts_docs_examples_check.py
tests/test_features_agent_journeys.py       # steps of the new journeys
documentation/agents-reference.md, setup-agent-memory-procedure.md
specs/108-section-attributes/metainformation-evaluation-procedure.md   # two examples skipped
```

**Structure Decision**: a skill is one file, without references or scripts, since it has 400 words at most. The skills are not in the Python package, as today: a person copies them from the repository.

## Order of work

Each step is test first and passes the gate alone.

1. **Wrong commands**, story 4: the check of the options, then the search skill. It is useful even if everything else stops. Covers FR-015, and FR-016 for commands.
2. **Runner**: loads a skill, and fails when it is not in the session. Checked with the fake API, at no cost.
3. **Without the skill**: record A0 alone, about 0.15 USD, after approval. **Decision point**: at 4 of 5 or more, the first skill is not written.
4. **Keep during the work**, stories 1 and 2: the skill or the sentences of the server, with the unit tests of the contract. Covers FR-001 to FR-007.
5. **Tidy after the work**, story 3: the second skill. Covers FR-008 to FR-010.
6. **Journeys A1 to E**: 25 sessions, about 0.60 USD, more if the agent opens the skill in one more turn. After approval.
7. **Documentation**: the list of skills, how to install them, the variable that turns off the memory of Claude Code, and the results, good or bad. Covers FR-017.

## Risks

| Risk | Answer |
| --- | --- |
| The agent does not open the skill, since the task is not about memory | It is what A1 measures. The description says "without being asked". If A1 fails, one change of the description is tried, on another message, and both results are published |
| The skill makes the agent write too much | Journey B, and "no note is a good result" in the text |
| The journey tests nothing, because the skill was not loaded | The runner fails in this case |
| Five runs are few | Counts are published, with no claim on a small difference |
| The sentences move to the server, and change its instructions | Existing recordings are replayed without them. The journeys of phase 2 are then recorded again, about 0.78 USD, after approval |
| An installed skill is older than the server | It names few tools and leaves the form of a note to them |
| Journeys with tools on files behave otherwise | Written as a limit in [research 7](research.md#7-what-the-journeys-cannot-show) |
