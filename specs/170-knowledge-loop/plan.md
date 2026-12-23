# Implementation Plan: Knowledge loop over MCP

**Branch**: `main` (no branch created for features) | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/170-knowledge-loop/spec.md`, second increment of GitHub issue #170.

## Summary

Replace `cluster` and `clusters` with a loop: group into named drafts, describe the groups, extend the vocabulary, assign labels. Drafts live in two new tables. Labels live under one key of the sidematter, which indexing merges for every format. Writing files needs one manifest setting. Grouping uses a repeatable k-means, better than what issue #170 proposed.

## Technical Context

**Language/Version**: Python 3.12+

**Primary Dependencies**: DuckDB, Pydantic v2, `mcp` SDK, PyYAML, existing; `numpy`, already installed, becomes a direct dependency; `rdflib` stays optional

**Storage**: the local DuckDB file, with two tables created by the first draft; sidematter and vocabulary files

**Testing**: pytest with the `hashing` embedder; `wip` marks while iterating

**Target Platform**: Linux, macOS and Windows

**Project Type**: single project

**Performance Goals**: 1,000 documents grouped in less than 5 s; a description in less than 1 s

**Constraints**: command line, `$.cluster` attributes and `kb_*` views unchanged; no document ever written; definitions within 4,000 tokens

**Scale/Scope**: 3 new modules, 6 changed modules, about 8 documentation pages

No clarification is open: see [research.md](research.md).

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Pass: `numpy` is installed already, and justified in the commit body |
| II. Retrieval quality | Pass | Pass: the ranking does not change unless the manifest projects labels, and a test compares it |
| III. House conventions | Pass | Pass: flat layout, Pydantic models |
| IV. Verification gate | Pass | Pass: gate at each phase, end-to-end check in the quickstart |
| V. Tag-driven releases | Pass | Pass: `CHANGES.md` untouched |
| VI. Documentation discipline | Pass | Pass: `assigned` is defined once, in the tags reference |

No violation to justify.

## Project Structure

### Source Code (repository root)

```text
src/duckdb_vectors/
├── grouping.py              # new: vectors, k-means, linkage, evidence
├── drafts.py                # new: tables, fingerprint, description
├── edits.py                 # new: edits of YAML files in place
├── labels.py                # new: assigned labels
├── vocabulary.py            # new: additions to the vocabulary
├── chunkers/sidematter.py   # merge of `assigned`
├── chunkers/filesystem.py   # applies it to every format
├── filters.py               # `cluster_group`
├── catalog.py               # state of the drafts in the overview
├── manifest.py              # `mcp.write`
└── mcp_server.py            # four tools, one prompt; two tools removed

tests/
├── test_duckdb_vectors_{grouping,drafts,labels}.py    # new
├── test_features_knowledge_loop.py                    # new
└── tests of the changed modules

documentation/               # clustering, tags, SKOS, manifest, filters, MCP, upgrade
```

**Structure Decision**: single project, flat package. `clustering.py` stays as it is for the command.

## Order of work

Each step is test first and passes the gate alone.

1. **Foundations**: `numpy`, `mcp.write`, the merge of `assigned`.
2. **Groups**, stories 1 and 2: `grouping.py`, `drafts.py`, `cluster_group`, the two tools, in place of the old ones.
3. **Labels**, stories 3 and 5: `assign_labels`, with the permission.
4. **Vocabulary**, story 4: `update_vocabulary`.
5. **Recipe and documentation**, story 6: the prompt, the skill, the pages, the tool lists.
6. **Checks**: quickstart, measures, budget.

A release is possible after step 2, 3, 4 or 5, provided that the documentation follows.

## Risks

| Risk | Answer |
| --- | --- |
| A label written by mistake to many files | Preview, exclusions, `remove`, and files kept in git by most owners |
| An agent writes without approval | Off by default; the prompt and the descriptions ask for it; clients confirm the calls |
| The method is worse on other corpora | SC-003, before the release |
| Two servers write the same file | Read again just before an atomic rename; the last one wins on `assigned` only |
| Definitions grow | A test on the size |

## Complexity Tracking

Nothing to justify.
