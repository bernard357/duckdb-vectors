# Implementation Plan: Typed MCP retrieval surface

**Branch**: `main` (no feature branch, per AGENTS.md) | **Date**: 2026-12-12 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/129-typed-mcp-retrieval/spec.md` and issue [#129](https://github.com/bernard357/duckdb-vectors/issues/129).

## Summary

Replace the MCP split between free-text `search` and general `sql` with a typed toolkit: one filter grammar shared by `search`, `find` and `count`; `schema` and `stat` as self-description read from indexing-time statistics; `vocabulary` as JSON derived from the SKOS scheme; and keyset paging on `find`. Keep `sql` on the CLI for power users and CI, and leave the SDK and `kb_*` views unchanged.

## Technical Context

**Language/Version**: Python >=3.12, packaged with hatch-vcs; version comes from a `vYYMMDD` tag.

**Primary Dependencies**: `duckdb>=2.0,<3`, `mcp>=2.3`, pydantic v2 (already used), `rdflib>=7` behind the optional `skos` extra, `pytest`, `pytest-bdd`, `pytest-agent-bdd`, `hypothesis`.

**Storage**: One local DuckDB file holding chunks, vectors, FTS index, `index_state`, `kb_*` views, plus the new attribute-stat, chunk-attribute and vocabulary tables created at indexing time.

**Testing**: pytest via `make test` (`UV_NO_SYNC=1 uv run pytest`), `make test-wip` for work in progress, pytest-bdd scenarios in `features/`, hypothesis for property tests, moto where AWS code is involved.

**Target Platform**: Linux, macOS and Windows; tools run over MCP stdio and are driven through `make`.

**Project Type**: Embeddable Python library with a CLI and an MCP-over-stdio server.

**Performance Goals**: `schema`, `stat` and `vocabulary` are table reads rather than corpus scans; filtered retrieval and grouping use a materialized attribute table with indexes; ranked `search` keeps its current hybrid vector + BM25 behaviour.

**Constraints**: Frugal local file with no external vector database; no new runtime dependency needed; Pydantic v2 models, `X | None`, 88-character lines, ruff and mypy clean; new tests start with a `wip` mark and no mark survives a commit; `CHANGES.md` is not edited during feature work; user-facing text changes require `make build-documentation`.

**Scale/Scope**: Small-to-medium local knowledge bases; a hard page/response cap on every new tool; SKOS scheme optional.

## Constitution Check

| Principle | Gate | Result |
| --- | --- | --- |
| I. Frugal and embeddable | No new service or runtime dependency; data stays in the local DuckDB file | Pass — `rdflib` already exists as an optional extra |
| II. Retrieval quality is a measured ladder | Project metadata drives filtering; retrieval tests use the hashing embedder | Pass — stats are derived from existing metadata, no new model |
| III. House code conventions | Flat `src/duckdb_vectors/` layout, Pydantic v2, type and line rules | Pass — new modules stay flat and use Pydantic models |
| IV. Verification gate | `make lint`, `make test`, end-to-end check, docs rebuild | Pass — recorded in the Definition of done |
| V. Tag-driven releases with a trace | No version string, no `CHANGES.md` edit in feature work, `wip` marks removed before commit | Pass — breaking change goes in the commit body |
| VI. Documentation discipline | Flat pages, description, sidebar, word budget; generated `llms.txt` untouched | Pass — existing pages updated, no new page needed |

Multi-file and cross-cutting work normally calls for a review loop; the issue has already had a structured review and the agent-facing contract is fixed there, so no extra review loop is opened at planning time.

## Project Structure

### Documentation (this feature)

```text
specs/129-typed-mcp-retrieval/
├── plan.md              # this file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   └── mcp-tools.md     # tool names, arguments, result shapes and errors
├── checklists/
│   └── requirements.md  # spec quality checklist
└── tasks.md             # Phase 2 output, created by /speckit.tasks
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── filters.py             # new: pydantic filter grammar, errors and SQL compiler
├── attribute_stats.py     # new: derive attribute and vocabulary tables
├── store.py               # tables, indexes, query entry points, sync on write
├── indexer.py             # end-of-job stats and vocabulary rebuild
├── skos.py                # existing Turtle parsing and validation
├── mcp_server.py          # tool surface: search, find, count, schema, stat, vocabulary, report, index
├── views.py               # unchanged CLI/CI SQL views
└── cli/sql.py             # unchanged CLI SQL and quality gates

tests/
├── test_duckdb_vectors_filters.py    # new
├── test_duckdb_vectors_stats.py      # new
├── test_duckdb_vectors_mcp_server.py # updated
├── test_features_query_tool.py       # rewritten
└── test_duckdb_vectors_store.py      # docstring touched

features/
└── the-agent-queries-the-knowledge-base.feature # rewritten

fixtures/                  # passive Markdown data only
documentation/             # flat existing pages updated, no new page
```

**Structure Decision**: Keep the flat `src/duckdb_vectors/` layout. Put the filter grammar and the statistics derivation in two new modules, keep storage concerns in `store.py`, and keep all tool definitions in `mcp_server.py` so the agent-facing contract has one home. `tag_stats.py` stays focused on tags, `views.py` stays the CLI/CI contract and `cli/sql.py` stays untouched.

## Complexity Tracking

No constitution violation. The two new modules are justified by separation of a shared contract from storage: putting filters in `store.py` would couple three tools to a private helper, and putting them in `tag_stats.py` would conflate tags with all metadata.
