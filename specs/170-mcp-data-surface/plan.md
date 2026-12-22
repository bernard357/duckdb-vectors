# Implementation Plan: MCP data surface for agents

**Branch**: `main` (no branch created for features) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/170-mcp-data-surface/spec.md`, first increment of GitHub issue #170.

## Summary

Replace eight MCP tools with eleven that expose the knowledge base as data: describe, list, count, search and read, with one filter grammar. The filter compiler learns to match whole documents, built-in fields and SKOS branches. A new module, `catalog.py`, holds the queries, computed live; the server keeps the arguments and the descriptions. The manifest gets a title and a description.

## Technical Context

**Language/Version**: Python 3.12+

**Primary Dependencies**: DuckDB, Pydantic v2, `mcp` SDK, all existing; `rdflib` stays optional

**Storage**: the local DuckDB file, without new table or column; one new `index_state` key

**Testing**: pytest with the `hashing` embedder; `wip` marks while iterating

**Target Platform**: library, command line and MCP server (stdio and HTTP), on Linux, macOS and Windows

**Project Type**: single project

**Performance Goals**: every tool that lists, counts or describes answers in less than one second on 10,000 documents and 200,000 chunks. The queries measured take 1 to 54 ms.

**Constraints**: no new runtime dependency; SDK, command line and SQL views unchanged; definitions of the eleven tools within 3,000 tokens; reading tools work on a read-only database

**Scale/Scope**: 1 new module, 5 changed modules, about 12 documentation pages, 3 packaged tool lists

No clarification is open: see [research.md](research.md).

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Pass: no dependency, no table |
| II. Retrieval quality | Pass | Pass: the ranking of `search` does not change, and a test compares it |
| III. House conventions | Pass | Pass: flat layout; `catalog.py` returns plain data and defines no data class outside Pydantic |
| IV. Verification gate | Pass | Pass: gate at each step, end-to-end check in the quickstart |
| V. Tag-driven releases | Pass | Pass: `CHANGES.md` untouched; the removed tools are named in the commit body |
| VI. Documentation discipline | Pass | Pass: references rewritten within their budgets, `llms.txt` generated |

No violation to justify.

## Project Structure

### Documentation (this feature)

```text
specs/170-mcp-data-surface/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/mcp-tools.md
├── checklists/requirements.md
└── tasks.md                    # /speckit.tasks
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── catalog.py            # new: read-only queries, page function, cursor
├── filters.py            # unit, built-in fields, `under`, closest names in errors
├── manifest.py           # title, description
├── store.py              # UTC stamps, graph_prefixes, fields option of query()
├── indexer.py            # pass the prefixes of the scheme
└── mcp_server.py         # eleven tools, instructions; eight tools removed

src/windows_installer/mcpb/manifest.json    # tool list
fixtures/docker-agent/, fixtures/hol-guard/ # tool lists
scripts/smoke_mcp_bundle.py                 # report -> describe_database

tests/
├── test_duckdb_vectors_catalog.py          # new
├── test_duckdb_vectors_filters.py
├── test_duckdb_vectors_manifest.py
├── test_duckdb_vectors_store.py
├── test_duckdb_vectors_mcp_server.py
└── test_features_*.py                      # scenarios of the spec

documentation/
├── mcp-reference.md, filters-reference.md  # rewritten
├── settings-reference.md                   # title, description
├── upgrade-reference.md                    # removed tools, UTC times
└── guides and workbooks that name a removed tool
```

**Structure Decision**: single project, flat package. The queries leave `mcp_server.py` so that they can be tested without a server, and used by the second increment.

## Order of work

Each step is test first and passes the gate alone.

1. **Foundations**: UTC stamps, manifest keys, `graph_prefixes`, then the filter compiler. No tool changes. Covers FR-002 to FR-009, FR-024.
2. **Documents and attributes**, stories 1 to 3: `catalog.py` with the page function, then `describe_database`, `count_documents`, `list_documents`, `describe_attributes`, `list_values`. This is the first useful state.
3. **Reading and concepts**, stories 4 and 6: `describe_documents`, `list_chunks`, `list_concepts`.
4. **Switch**, stories 5 and 7: align `search`, rename `get`, remove the old tools, update the descriptions of `index`, `cluster` and `clusters`, the packaged lists, the smoke script and the documentation, in one commit.
5. **Checks**: definition budget, sizes, end-to-end run, comparison with an agent.

## Risks

| Risk | Answer |
| --- | --- |
| An SDK caller sees other results | Built-in fields and document matching are opt-in; the existing filter tests stay unchanged |
| An agent mistakes document and chunk matching | One sentence in the descriptions concerned, and a scenario with a document whose sections differ |
| Users lose tools they had scripted | Table in the upgrade reference and in the commit body; no release between steps 2 and 4 |
| Definitions grow past the budget | A test on the size, from step 2 |
| Times of earlier releases are local | Documented; corrected when a document is indexed again |

## Complexity Tracking

Nothing to justify.
