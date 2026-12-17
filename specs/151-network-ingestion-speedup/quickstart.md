# Quickstart: validating fast network ingestion

A run guide, not a test suite: the commands a reviewer runs to see the feature work
end to end. The invariants are in
[contracts/index-pipeline.md](contracts/index-pipeline.md) and the surfaces in
[contracts/index-surfaces.md](contracts/index-surfaces.md).

## Prerequisites

- The repository set up (`make setup`) and a mounted SMB or NFS share with a
  documentation folder. A local folder works for every correctness check.
- A scratch database path, for example `tmp/network.duckdb`, so the share is
  never written to.

## 1. Walk and sniff once

```shell
UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_indexing.py \
    tests/test_duckdb_vectors_chunkers.py
```

Expected: the tests that count directory scans, the listing calls and the
content opens pass: one directory read per directory, one file list per run,
one sniff per candidate.

## 2. Row identity across worker counts

```shell
UV_NO_SYNC=1 uv run duckdb-vectors index /mnt/share/docs --db tmp/w1.duckdb --workers 1
UV_NO_SYNC=1 uv run duckdb-vectors index /mnt/share/docs --db tmp/w16.duckdb --workers 16
```

Expected: the two reports are equal and the two databases hold the same rows
(same sources, positions, chunk ids, etags). The order of the work changes; the
result does not.

## 3. Hooks and the bound

```shell
UV_NO_SYNC=1 uv run pytest tests/test_duckdb_vectors_chunkers.py -k "pipeline or hooks or bound"
```

Expected: hooks fire once each, in order, on the main thread; at most
`workers` files are in flight; an unsafe chunker runs serially; a worker error
is counted unreadable and the run continues.

## 4. End to end on the share

```shell
UV_NO_SYNC=1 uv run duckdb-vectors index /mnt/share/docs --db tmp/network.duckdb
UV_NO_SYNC=1 uv run duckdb-vectors search "the query" --db tmp/network.duckdb
```

Expected: the index completes and a search returns results. No timing claim is
made or checked in this issue.

## 5. Automated checks

```shell
make test-wip     # while the new tests carry the wip mark
make lint
make test
```

Expected: all pass, and no `wip` mark is left before committing.

## 6. Documentation

```shell
make build-documentation
```

Expected: the CLI reference matches the code and the link check passes.

## Deliberately not checked here

- No network benchmark and no before/after timing: dropped from this issue.
- No file cache: dropped from this issue; the second index still re-reads the
  share.
