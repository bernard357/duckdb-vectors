# Implementation Plan: Agentic memory, phase 1: notes with attributes

**Branch**: `main` (no branch created for features) | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/176-agentic-memory/spec.md`, GitHub issue #176.

## Summary

Add a `Memory` class that writes, corrects and finds notes in a folder of the knowledge base. A note is a Markdown file with a sidematter file, and it gives one chunk. Its attributes go before the embedded text and into a keyword column of its own, so that the answers on documents do not change. A lock file and a last step in the full run protect the notes from other writers. Nothing generates text.

## Technical Context

**Language/Version**: Python 3.12+. TypeScript only for the replay of the conformance set

**Primary Dependencies**: those of today: DuckDB, Pydantic v2, PyYAML. Nothing new

**Storage**: Markdown and YAML files are the truth. DuckDB is the index, with one more column and the same schema version

**Testing**: pytest with the `hashing` embedder, and the conformance set for TypeScript

**Target Platform**: Linux, macOS and Windows, on local disks

**Project Type**: library

**Performance Goals**: one note written and found in less than 0.5 s among 1,000; 0.23 s measured with today's functions, without a model

**Constraints**: no generation model; no call to git; same answers on documents; one lock file, held for a short time

**Scale/Scope**: a few thousand notes. 4 new modules, 8 changed ones, 1 new corpus of conformance, 4 documentation pages

No clarification is open: see [research.md](research.md).

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Pass: no new dependency, no service. The lock uses the standard library |
| II. Retrieval quality is measured | Pass | Pass: attributes were measured by the pilot, and SC-006 checks that the feature gives the same gain. `memory` is defined once, in the tags reference |
| III. House conventions | Pass | Pass: flat layout, Pydantic models, and no change in the TypeScript code |
| IV. Verification gate | Pass | Pass: a change of what the search answers comes with its case in the conformance set |
| V. Tag-driven releases | Pass | Pass: the commit body tells about the new column and the new section of the manifest |
| VI. Documentation discipline | Pass | Pass: existing pages change, within their budgets |

No violation is left to justify.

## Project Structure

### Documentation (this feature)

```text
specs/176-agentic-memory/
├── roadmap.md                  # all the phases, and the pilot
├── spec.md, plan.md, research.md, data-model.md, quickstart.md
├── contracts/memory-api.md
├── checklists/requirements.md
└── tasks.md                    # /speckit.tasks
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── notes.py                # new: form of a note, checks, files to note and back, version
├── memory.py               # new: Memory, write, correct, get, search, refusals
├── locks.py                # new: lock file between processes
├── chunkers/notes.py       # new: one note, one chunk
├── chunkers/composite.py   # gives the files of the memory folder to it
├── indexer.py              # index_files, and the last step of a full run
├── indexing.py             # reason `invalid_note`
├── store.py                # column note_tags, fields of notes, keyword fields
├── manifest.py, config.py  # section `memory`
├── cli/doctor.py           # version control, invalid notes, ids, replacements
└── __init__.py             # public names

tests/test_duckdb_vectors_{notes,memory,locks,chunkers_notes}.py   # new
tests/test_duckdb_vectors_{indexer,store,manifest,…}.py             # cases added
scripts/make_conformance_set.py                                     # corpus with a memory
documentation/tags-reference.md                                     # key `memory`
documentation/{settings,python-api,upgrade}-reference.md             # section, class, column
```

**Structure Decision**: `notes.py` knows the form and no database, so it is tested alone. `memory.py` joins files, lock and index. The full run and the write of one note share the same chunker and the same function to write rows, so both give the same row. The roadmap planned a `links.py`: following links is not in this phase, so it waits.

## Order of work

Each step is test first and passes the gate alone.

1. **Form of a note**: models, checks, files, version. Covers FR-001 to FR-007, FR-020 and the rules of FR-014, FR-017 and FR-018.
2. **Notes in the index**: chunker, fields in the vector, column `note_tags`, section of the manifest, invalid files, conformance set. A folder of notes written by hand can be searched. Covers FR-021, FR-026 to FR-029 and FR-032. This step has the main risk, so it comes before any writing.
3. **Write one note and find it**, stories 1 and 2: `index_files`, `Memory.write`, permission, limits of the folder, trial mode, same text. Covers FR-008 to FR-013, FR-023, FR-025 and FR-031. This is the first useful state.
4. **Correct**, stories 3 and 4: versions, status, replacement, changes by people. Covers FR-014 to FR-019 and FR-022.
5. **Several writers**, story 5: lock file, last step of the full run, test with processes on the three systems. Covers FR-030. Until this step, the feature is not released.
6. **Doctor, documentation and checks by hand**: FR-024, the pages, SC-001 and SC-006. SC-007 waits for the approval of its cost.

## Risks

| Risk | Answer |
| --- | --- |
| The new column changes the answers on documents | Measured as identical up to 50,000 chunks. Step 2 keeps a test on it |
| The last step of the full run touches a sensitive part of the indexer | It does nothing without a memory. The tests of today must pass unchanged |
| A lock that behaves in another way on Windows | A test with two processes runs in the workflow, on Windows too |
| The first search after a note is slow in a large knowledge base | 1 to 2 s with 50,000 chunks. Documented, with the advice of a separate memory |
| Attributes that a model invents | SC-007, before phase 2 |
| Notes compete with documents in the search | A filter leaves them out. Measured in phase 4 |
