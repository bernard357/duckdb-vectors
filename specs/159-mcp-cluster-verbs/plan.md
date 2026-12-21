# Implementation Plan: MCP cluster verbs and cluster state

**Branch**: `159-mcp-cluster-verbs` | **Date**: 2026-12-21 | **Spec**: `specs/159-mcp-cluster-verbs/spec.md`

**Input**: Feature specification from `specs/159-mcp-cluster-verbs/spec.md`, from GitHub issue #159.

## Summary

Expose clustering to MCP-only agents: a `cluster` write verb (same contract as
`dv cluster`), a `clusters` read verb (state, latest parameters, groups, members
of one group), a versioned `clusters` record in `index_state`, and an explicit
invalidation hook in the indexer. Add the `clusters` block to `dv status`.

## Technical Context

**Language/Version**: Python 3.12+

**Primary Dependencies**: DuckDB, pydantic v2, `mcp` SDK (all existing)

**Storage**: one local DuckDB file; `index_state` holds the `clusters` record; `kb_clusters` is a view over `chunks` metadata

**Testing**: pytest (`tests/test_duckdb_vectors_clustering.py`, `tests/test_duckdb_vectors_mcp_server.py`), `wip` marks while iterating

**Target Platform**: library, CLI and MCP server (stdio/HTTP)

**Project Type**: single project

**Performance Goals**: `clusters` reads the `kb_clusters` view and one state row; no page read, no embedding

**Constraints**: no new runtime dependency; no change to the clustering algorithm, attribute names or default threshold

**Scale/Scope**: 5 source files (`clustering.py`, `indexer.py`, `mcp_server.py`, `cli/knowledge.py`, `views.py` unchanged), 2 test modules, 3 documentation pages

## Constitution Check

- Frugal and embeddable: no new dependency. Pass.
- Retrieval quality: the cluster attributes stay out of the embedding and keyword index. Pass.
- House conventions: pydantic v2 models, `X | None`, 88 columns, ruff/mypy. Pass.
- Verification gate: `make lint`, `make test`, an end-to-end MCP check, `make build-documentation`. Pass.
- Tag-driven releases: no version string; `CHANGES.md` untouched. Pass.
- Documentation discipline: `llms.txt` regenerated, never hand-edited. Pass.

## Project Structure

### Documentation (this feature)

```text
specs/159-mcp-cluster-verbs/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── clustering.py     # state record, invalidate(), pinned rule
├── indexer.py        # invalidation hook before the statistics rebuild
├── mcp_server.py     # cluster and clusters tools
└── cli/knowledge.py  # clusters block of dv status

tests/
├── test_duckdb_vectors_clustering.py
└── test_duckdb_vectors_mcp_server.py

features/document-clustering.feature   # migrated from #149
documentation/document-clustering-workbook.md
documentation/mcp-reference.md
documentation/cli-reference.md
documentation/duckdb-vectors-guide.md
```

**Structure Decision**: single project, flat `src/duckdb_vectors/` layout, kept.

## Design Decisions

- `cluster` is always exposed: every MCP call opens the store writable, and only `index` needs a folder. `clusters` opens the database read-only for one call, like `find`.
- Invalidation is an explicit `clustering.invalidate(store)`, called by the indexer before its final `rebuild_stats`, idempotent, and it only deletes a value equal to the assignment of the latest run. Without a run record nothing is deleted, so a hand-set value is never lost.
- The state record is one versioned JSON object under `clusters`: `version`, `state`, `parameters`, `invalidated_at`, `assignments`. `assignments` survives invalidation.
- `clusters` reads groups from `kb_clusters` and state from the record; a group is pinned when its id is absent from `assignments`.
- A missing or legacy record reads as `unknown`, with the groups still listed.

## Complexity Tracking

No constitution violation to justify.
