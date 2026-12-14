# Implementation Plan: Index a repository as a corpus

**Branch**: `main` (no feature branch, per AGENTS.md) | **Date**: 2026-12-14 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/141-repository-as-corpus/spec.md` and issue [#141](https://github.com/bernard357/duckdb-vectors/issues/141).

## Summary

Make a repository indexable as text without leaking secrets or dependency trees. The `indexing` section of the manifest carries the text extensions (MATLAB `.m` included), the ignore list, the include list, the secret list and the 512 KiB size cap. A new walk-rules module applies `.gitignore` first and silently, then the rules, and counts every skipped file by reason. The chunker protocol gains a `configure(rules)` hook so the walk applies the rules before a file is read; the MCP server honors the manifest's `recursive` value and gains a `files` tool.

## Technical Context

**Language/Version**: Python >=3.12, packaged with hatch-vcs.

**Primary Dependencies**: `duckdb`, `mcp`, pydantic v2, `pyyaml`; no new runtime dependency.

**Storage**: One local DuckDB file per repository, resolved beside the manifest.

**Testing**: pytest via `make test`, `make test-wip` for work in progress, pytest-bdd scenarios in `features/`, the hashing embedder for offline tests.

**Target Platform**: Linux, macOS and Windows.

**Project Type**: Embeddable Python library with a CLI and an MCP-over-stdio server.

**Constraints**: Pydantic v2, `X | None`, 88-character lines, ruff and mypy clean; new tests start with a `wip` mark and no mark survives a commit; `CHANGES.md` is not edited during feature work; user-facing text changes require `make build-documentation`.

**Scale/Scope**: Local repositories of ordinary size; the walk is a full scan with etag reuse, as today.

## Constitution Check

| Principle | Gate | Result |
| --- | --- | --- |
| I. Frugal and embeddable | No new service or runtime dependency | Pass — stdlib gitignore matcher, no new dependency |
| II. Retrieval quality is a measured ladder | Settings live once in the manifest | Pass — all five keys in `indexing`, evaluated on a fixture |
| III. House code conventions | Flat layout, Pydantic v2, type and line rules | Pass — one new flat module, `IndexingConfig` is a BaseModel |
| IV. Verification gate | `make lint`, `make test`, end-to-end check, docs rebuild | Pass — recorded in tasks.md |
| V. Tag-driven releases with a trace | No version string, no `CHANGES.md` edit, no `wip` survives | Pass |
| VI. Documentation discipline | Flat pages, description, sidebar, word budget | Pass — three existing pages updated, no new page |

## Project Structure

### Documentation (this feature)

```text
specs/141-repository-as-corpus/
├── spec.md
├── plan.md              # this file
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/duckdb_vectors/
├── indexing.py           # new: pattern matcher, walk rules, skip reasons
├── manifest.py           # IndexingConfig section and its defaults
├── chunkers/
│   ├── base.py           # configure(rules) hook, no-op
│   ├── composite.py      # fans configure out to members
│   ├── filesystem.py     # walk applies rules, size cap, NUL sniff
│   └── text.py           # claims configured suffixes and classic filenames
├── indexer.py            # skip counts in IndexReport
├── mcp_server.py         # manifest recursive default, files tool
└── cli/knowledge.py      # passes the manifest rules to the run

tests/
├── test_duckdb_vectors_indexing.py        # new
├── test_duckdb_vectors_manifest.py        # updated
├── test_duckdb_vectors_chunkers_text.py   # updated
├── test_duckdb_vectors_chunkers.py        # updated
├── test_duckdb_vectors_mcp_server.py      # updated
└── test_features_repository_indexing.py   # new, scaffolded steps

fixtures/repository/                      # passive fixture, never executed
features/a-repository-indexes-its-code.feature
features/a-repository-index-skips-vendored-and-secret-files.feature
documentation/{manifest,chunkers,mcp}-reference.md
```

**Structure Decision**: Keep the flat layout. The selection rules go in `indexing.py` because they are shared by the walk and the text chunker; the manifest schema stays in `manifest.py`; the walk stays in `filesystem.py`, which already owns traversal and source assignment.

## Implementation Phases

1. **Manifest**: `IndexingConfig` with the five keys, defaults and validation; `Manifest.indexing`.
2. **Rules**: `indexing.py` with the pattern matcher (gitignore subset), the default lists, `WalkRules.matches(path, root)` and the skip reasons.
3. **Protocol and walk**: `configure(rules)` on the base, fan-out in the composite, application in `FilesystemChunker.files()` with the size cap and the NUL sniff; `TextChunker.handles` reads the extension list.
4. **Reporting**: per-reason counts on the chunker and in `IndexReport`; CLI and MCP pass the manifest rules.
5. **MCP**: `recursive` from the manifest in `build_server`; `files` tool; `document.path` filter documented and tested.
6. **Fixture, features, docs**, then the verification gate and the evaluation.
