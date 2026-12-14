# Tasks: Index a repository as a corpus

**Input**: [plan.md](./plan.md), [spec.md](./spec.md), issue #141.

## Phase 1 - Fixture and expected lists

- [x] T001 Add `fixtures/repository/` (sources in several languages including `matlab/analysis.m`, `vendor/`, `node_modules/`, a lockfile, `.env`, `keys/server.pem`, an oversized file, a binary file named `.txt`, a nested `.gitignore`) with a README stating it is never executed.
- [x] T002 Write the expected include and exclude lists for the fixture in the issue and in the fixture README.

## Phase 2 - Manifest

- [x] T003 Add `IndexingConfig` to `src/duckdb_vectors/manifest.py`: `text_extensions`, `ignore`, `include`, `secrets`, `max_file_bytes` (at least 1), with the defaults of issue #141; add `indexing: IndexingConfig` to `Manifest`.
- [x] T004 Test the defaults and one override per key in `tests/test_duckdb_vectors_manifest.py`.

## Phase 3 - Walk rules

- [x] T005 Add `src/duckdb_vectors/indexing.py`: a gitignore-subset matcher over `fnmatch` (`#`, `!`, trailing `/`, anchoring, `*`, `**`, `?`, classes), `SkipReason`, and a `WalkRules` model built from `IndexingConfig`.
- [x] T006 Test the matcher and the precedence (`.gitignore` > secrets > include > ignore) in `tests/test_duckdb_vectors_indexing.py`.

## Phase 4 - Chunker protocol and walk

- [x] T007 Add a no-op `configure(rules)` hook to `src/duckdb_vectors/chunkers/base.py` and fan it out in `CompositeChunker`.
- [x] T008 Extend `TextChunker.handles` to claim the configured suffixes (including `.m`) and the classic filenames, keeping the MIME claims.
- [x] T009 Apply the rules in `FilesystemChunker.files()`: nested `.gitignore` first and silently, then secrets, include, ignore; skip files over the cap before reading; NUL sniff on the first 8 KiB; count skips per reason.
- [x] T010 Test the walk in `tests/test_duckdb_vectors_chunkers.py` and `tests/test_duckdb_vectors_chunkers_text.py`.

## Phase 5 - Reporting and callers

- [x] T011 Add the per-reason skip counts to `IndexReport` in `src/duckdb_vectors/indexer.py` and pass the rules from `index` in `src/duckdb_vectors/cli/knowledge.py`.
- [x] T012 Pass the manifest rules in the MCP indexing job and honor `manifest.recursive` in `build_server`.

## Phase 6 - MCP surface

- [x] T013 Add the `files` tool and test and document `filters: {"document.path": ...}` in `src/duckdb_vectors/mcp_server.py` and `tests/test_duckdb_vectors_mcp_server.py`.

## Phase 7 - Features and docs

- [x] T014 Draft `features/a-repository-indexes-its-code.feature` and `features/a-repository-index-skips-vendored-and-secret-files.feature`; scaffold the steps in `tests/test_features_repository_indexing.py`.
- [x] T015 Update `documentation/manifest-reference.md`, `documentation/chunkers-reference.md` and `documentation/mcp-reference.md`.

## Phase 8 - Verification

- [x] T016 Run `make lint`, `make test` and `make build-documentation`.
- [ ] T017 Index the fixture and record the files indexed and the files skipped by reason in issue #141; run the symbol query set and record pass@k; exercise one MCP session.
- [ ] T018 Decide whether #139 is re-engaged or closed.
