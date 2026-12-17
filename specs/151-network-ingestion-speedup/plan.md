# Implementation Plan: Fast network ingestion

**Branch**: `151-network-ingestion-speedup` (trunk-based, no branch is created) | **Date**: 2026-12-17 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/151-network-ingestion-speedup/spec.md`

## Summary

Indexing over SMB/NFS is slow because the tree is walked several times per run, every candidate is `stat`-ed and sniffed more than once, and files are read one at a time while the network waits. The plan is: compute the handled-file list once per run with `os.scandir`, sniff each candidate once, and overlap file reads with chunking through a bounded, order-preserving worker pool (default 16). No cache and no network benchmark in this issue: the acceptance is correctness, boundedness and fewer operations.

## Technical Context

**Language/Version**: Python >= 3.12 (the project requirement), typed, ruff and mypy clean

**Primary Dependencies**: existing `duckdb`, `pydantic` v2, `typer`, `mcp`; the concurrency uses the stdlib `concurrent.futures` and `os.scandir`, so no new dependency

**Storage**: the DuckDB index file, unchanged schema and unchanged report contract

**Testing**: `pytest` with the project fixtures; BDD feature files bound by `tests/test_features_*.py`; `make test-wip` while iterating; no network and no model download in tests (the `hashing` embedder)

**Target Platform**: cross-platform CLI and MCP server (macOS, Linux, Windows) reading network shares through the OS mount

**Project Type**: library + CLI + MCP server (single project, flat `src/duckdb_vectors/` layout)

**Performance Goals**: one directory read per directory, one sniff per candidate, and at most `workers` files in flight; no measured claim is made in this issue

**Constraints**: identical results and hook order with any worker count; bounded memory; no mandatory runtime dependency; local-disk indexing unchanged

**Scale/Scope**: repository-scale corpora, hundreds to tens of thousands of files

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Verdict |
| --- | --- | --- |
| I. Frugal and embeddable | stdlib `concurrent.futures` and `os.scandir`; no new runtime dependency | pass |
| II. Retrieval quality | No change to chunking, embedding or retrieval; concurrency preserves the chunk stream | pass |
| III. House conventions | Pydantic v2 models for records, `X \| None`, 88 columns, ruff/mypy | pass |
| IV. Verification gate | Unit and BDD tests, end-to-end double index, `make lint` + `make test` | pass |
| V. Tag-driven releases | No version string, no `CHANGES.md` edit, `wip` marks removed before commit | pass |
| VI. Documentation discipline | CLI reference and user guide updated; `make build-documentation` | pass |

No violation, so no entry in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/151-network-ingestion-speedup/
├── plan.md              # this file
├── research.md          # Phase 0: decisions, rationale, alternatives
├── data-model.md        # Phase 1: in-memory structures, unchanged records
├── quickstart.md        # Phase 1: end-to-end validation guide
├── contracts/           # Phase 1: durable interfaces
│   ├── index-pipeline.md
│   └── index-surfaces.md
└── checklists/
    └── requirements.md
```

`tasks.md` is produced later by `/speckit.tasks`, not by this plan.

### Source Code (repository root)

```text
src/duckdb_vectors/
├── indexer.py              # index_folder: one file list, worker option, report
├── indexing.py             # RepositoryWalk: scandir listing, one walk
├── chunkers/filesystem.py  # chunk_folder: ordered bounded pipeline, hooks
├── chunkers/base.py        # Chunker protocol: parallel safety declaration
├── chunkers/composite.py   # resolves the per-file safety
├── mcp_server.py           # index tool worker option
└── cli/knowledge.py        # index --workers

tests/test_duckdb_vectors_indexer.py
tests/test_duckdb_vectors_indexing.py
tests/test_duckdb_vectors_chunkers.py
tests/test_duckdb_vectors_cli.py
tests/test_features_*.py
features/                    # acceptance scenarios, tagged @FR-xxx
```

**Structure Decision**: single project, the existing flat `src/duckdb_vectors/` layout is kept. The walk stays in `indexing.py`, the pipeline in `chunkers/filesystem.py`, and the CLI/MCP only pass the worker count.

## Phases

- **Phase A - one pass**: compute the handled-file list once in `index_folder`, reuse one `RepositoryWalk`, list with `os.scandir`, sniff once, and fold the orphan scan into the same traversal. (research D1-D3)
- **Phase B - overlap**: an ordered, bounded pipeline around file reads and chunking, with a per-chunker safety declaration; hooks stay on the main thread. (D4-D6)
- **Phase C - surfaces**: `--workers` on the CLI and the MCP `index` tool, default 16, minimum 1. (D7)
- **Phase D - verify and document**: unit and BDD tests, CLI reference and user guide, `make build-documentation`, `make lint`, `make test`. (D8-D9)

## Complexity Tracking

No constitution violation. The pipeline adds one moving part (an ordered bounded window), justified by network latency; a chunker that is not declared safe still runs serially, so no chunker is forced into it.
