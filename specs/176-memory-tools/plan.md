# Implementation Plan: Agentic memory, phase 2: MCP tools

**Branch**: `main` (no branch created for features) | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/176-memory-tools/spec.md`, GitHub issue #176.

## Summary

Add four MCP tools and two prompts on top of the `Memory` class of phase 1: `recall`, `remember`, `correct_notes` and `review_memory`. The server shows close notes and lists problems with the vectors that the index already has. The agent decides. The `search` tool leaves out the notes that were superseded or retired. A knowledge base without a memory sees no difference.

## Technical Context

**Language/Version**: Python 3.12+. No change in TypeScript

**Primary Dependencies**: those of today: DuckDB, the `mcp` SDK, Pydantic v2, NumPy. Nothing new

**Storage**: the files and tables of phase 1, with one more key in the sidematter files, `memory.sources`

**Testing**: pytest with the `hashing` embedder. Two recorded journeys with a real agent

**Target Platform**: Linux, macOS and Windows, on local disks

**Project Type**: library with an MCP server

**Performance Goals**: with 1,000 notes, less than 1 s to remember a note and less than 10 s for a review, without the time of the model

**Constraints**: 1,200 tokens of definitions; no generation model; the same definitions, prompts and instructions without a memory

**Scale/Scope**: a few thousand notes. 2 new modules, 6 changed ones, 5 documentation pages

No clarification is open: see [research.md](research.md).

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Pass: no new dependency. Duplicates and tags are found without a model that generates |
| II. Retrieval quality is measured | Pass | Pass: the rule on duplicates was measured, with its limits written. `memory.sources` is defined once, in the tags reference |
| III. House conventions | Pass | Pass: flat layout, Pydantic models, tools outside of `mcp_server.py`, which has 1,237 lines |
| IV. Verification gate | Pass | Pass: `VectorStore.query` answers as before by default, so the conformance set and TypeScript do not change |
| V. Tag-driven releases | Pass | Pass: the commit body tells that `search` leaves out replaced notes |
| VI. Documentation discipline | Pass | Pass: existing pages change. The MCP reference is close to its budget of words, so its text has to be tightened or its budget raised |

No violation is left to justify.

## Project Structure

### Documentation (this feature)

```text
specs/176-memory-tools/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md
├── contracts/mcp-tools.md
├── checklists/requirements.md
└── tasks.md                    # /speckit.tasks
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── memory_tools.py         # new: the four tools, the prompts, the advice
├── memory_review.py        # new: close notes, close tags, checks of the review
├── memory.py               # correct_many, recent, close_to, review, sources
├── notes.py                # Correction, memory.sources
├── store.py                # query(current_notes=…)
├── mcp_server.py           # registration, instructions, `search`, `describe_database`
├── cli/doctor.py           # shares the check of the files with the review
└── __init__.py             # Correction

src/development/claude_code.py                       # several sessions on one base
features/the-agent-keeps-a-memory.feature            # two journeys
tests/test_duckdb_vectors_{memory_tools,memory_review}.py   # new
tests/test_duckdb_vectors_{memory,notes,store,mcp_server,doctor}.py  # cases added
documentation/{mcp,python-api,settings,tags,upgrade}-reference.md
```

**Structure Decision**: `memory_review.py` compares notes and writes nothing, so it is tested without a server. `memory_tools.py` turns the calls of an agent into calls to `Memory`, and holds no rule about notes. `mcp_server.py` only registers it.

## Order of work

Each step is test first and passes the gate alone.

1. **Recall**, stories 1 and 4: tools shown by the settings, instructions, `recall`, `search` without replaced notes, `describe_database`. A memory filled from Python can be used by an agent. Covers FR-001 to FR-006 and FR-019 to FR-023.
2. **Remember**, story 2: close notes, close tags, trial mode, `memory.sources`. Covers FR-007 to FR-010, and FR-025 to FR-027. This is the first useful state.
3. **Correct**, story 3: `correct_many`, then the tool. Covers FR-011 to FR-015 and FR-024.
4. **Review and prompts**, story 5: the six checks, then the two prompts. Covers FR-016 to FR-018 and FR-028.
5. **Documentation and checks by hand**: the pages, the quickstart, SC-004 and SC-005.
6. **Journeys**: several sessions in the adapter, then the recording of SC-002 and SC-003, once its cost is approved.

## Risks

| Risk | Answer |
| --- | --- |
| The definitions pass 1,200 tokens | 17 tokens are left. A test holds the limit from step 1 |
| The rule on duplicates was chosen on 20 pairs and one model | It is a hint and changes nothing. SC-004 uses other pairs, and the documentation gives the limit |
| Hiding replaced notes changes the answers on documents | Measured as identical without a replaced note. The option is off by default in Python |
| An agent ignores the memory, or writes too much | SC-003 for the first. The second is for the skills of phase 3 |
| Several corrections in one call touch the same note | One copy in memory for each note, and a test for each order |
| The instructions grow for every client with a memory | About 80 tokens, and none without a memory |
| Existing recordings of journeys become outdated | The definitions do not change without a memory, so they stay valid |
