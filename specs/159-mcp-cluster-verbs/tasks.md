# Tasks: MCP cluster verbs and cluster state

**Input**: `specs/159-mcp-cluster-verbs/spec.md` and `plan.md`

**Tests**: included; the project tests every behavioural change.

## Phase 1: State record (clustering.py)

- [x] T001 [US2] Add the versioned `clusters` record (`version`, `state`, `parameters`, `invalidated_at`, `assignments`) with `state_of(store)` / `write_state`, a legacy record reading as `unknown`.
- [x] T002 [US2] Write the record from `run()` with the parameters of the run, the assignments and `invalidated_at` cleared.
- [x] T003 [US2] Add `invalidate(store, scheme=None)`: delete the derived values from metadata and attributes, keep front matter, rewrite the record, rebuild the statistics, idempotent.

## Phase 2: Index hook (indexer.py)

- [x] T004 [US2] Call `invalidate` after a successful index, before the final statistics rebuild.

## Phase 3: MCP verbs (mcp_server.py)

- [x] T005 [US1] Add `cluster(threshold, min_size, force, dry_run)`, always exposed, returning `ClusterReport`, with the lifecycle rules in the docstring.
- [x] T006 [US1] Add `clusters(cluster, prefix, limit)` read-only: state, parameters, groups, pinned, members of one id, bounds, unknown id error.

## Phase 4: CLI (cli/knowledge.py)

- [x] T007 [US1] Add the `clusters` block to `dv status`: state, parameters, times, groups, pinned.

## Phase 5: Tests

- [x] T008 [US2] `tests/test_duckdb_vectors_clustering.py`: record round-trip, legacy unknown, index invalidates, parameters replaced, front matter survives, pinned listing.
- [x] T009 [US1] `tests/test_duckdb_vectors_mcp_server.py`: cluster tool, clusters tool (bounds, prefix, members, unknown id), status block.

## Phase 6: Documentation and acceptance

- [x] T010 Update `documentation/document-clustering-workbook.md`, `mcp-reference.md`, `cli-reference.md`, and the "without a new tool" statements in `duckdb-vectors-guide.md`.
- [x] T011 Draft `features/document-clustering.feature` with @FR tags and scaffold the steps.
- [x] T012 Regenerate `documentation/public/llms.txt` with `make build-documentation`.
- [x] T013 Run `make lint` and `make test`; verify in an MCP session (index, clusters invalidated, cluster, clusters current, find).
