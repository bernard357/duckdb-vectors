# Feature Specification: Index a repository as a corpus

**Feature Branch**: `main`

**Created**: 2026-12-14

**Status**: Draft

**Input**: GitHub issue #141, "feat(indexing): index a complete repository as a corpus", reviewed with the maintainer's answers on 2026-12-14.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Index a repository and find its code (Priority: P1)

An agent points duckdb-vectors at a repository root and asks it to index. Source and configuration files become searchable, while the repository's own `.gitignore`, the vendored trees, lockfiles, secrets, huge files and binaries stay out of the index. A search returns a passage with its file path.

**Why this priority**: Without this, the only searchable part of a repository is its Markdown, and the product is a docs index rather than a repository memory.

**Independent Test**: Index the fixture repository and run a query whose answer sits in a source file; every expected source file is indexed, and every expected skipped file is absent, with its reason reported.

**Acceptance Scenarios**:

1. **Given** a repository with a `.duckdb-vectors.yaml` at its root, **When** the user runs `duckdb-vectors index` with no folder, **Then** the repository folder is indexed and a search for a function name returns a chunk whose source is the file that defines it.
2. **Given** the same repository, **When** the index runs, **Then** paths matched by `.gitignore`, by the default ignore list, by the secret list, by the size cap or by the binary sniff are not indexed, and the report counts them per reason.
3. **Given** a repository with a MATLAB `.m` file, **When** the index runs, **Then** the `.m` file is indexed as text with no extra configuration.

---

### User Story 2 - Tune what a collection indexes from the manifest (Priority: P2)

A maintainer changes `indexing.text_extensions`, `ignore`, `include`, `secrets` or `max_file_bytes` in `.duckdb-vectors.yaml` to suit a collection, without changing code.

**Why this priority**: The right extension list, ignore list and size cap differ per collection; the defaults must be useful, and every one must be overridable.

**Independent Test**: With a manifest that sets each key, the indexed and skipped sets change exactly as the value says; with no manifest, the documented defaults apply.

**Acceptance Scenarios**:

1. **Given** a manifest that adds `.json` to `indexing.text_extensions`, **When** the index runs, **Then** JSON files are indexed; without that key, they are not.
2. **Given** a manifest whose `indexing.ignore` holds `!vendor`, **When** the index runs, **Then** the vendored files are indexed, unless `.gitignore` also ignores them.
3. **Given** a path that both `indexing.include` and `.gitignore` match, **When** the index runs, **Then** the path stays skipped.
4. **Given** a path that both `indexing.include` and `indexing.secrets` match, **When** the index runs, **Then** the path stays skipped and a warning names it.
5. **Given** a file larger than `indexing.max_file_bytes`, **When** the index runs, **Then** it is skipped before being read, and counted as too large.

---

### User Story 3 - Navigate an indexed repository from an agent (Priority: P3)

An agent lists the indexed files with their chunk counts and filters search hits by path.

**Why this priority**: Agents navigate by path; a path filter is more useful than raising the number of hits.

**Independent Test**: In one MCP session, call `files` on the fixture index and run a `search` with a `document.path` filter; the list matches the index and every hit is under the filtered path.

**Acceptance Scenarios**:

1. **Given** an indexed repository, **When** the agent calls `files`, **Then** it receives each indexed path with its chunk count.
2. **Given** the same index, **When** the agent searches with `filters: {"document.path": "src"}`-style constraint, **Then** every returned hit is under that path.

### Edge Cases

- A file with a text suffix but a NUL byte in its first 8 KiB is skipped as binary; UTF-16 text falls in this case in the first step.
- `.m` is both MATLAB and Objective-C; both index as text, as the text chunker is language-agnostic.
- A re-included file under an ignored directory stays skipped, as in git, unless the directory itself is re-included.
- An extensionless file with a classic name (`Dockerfile`, `Makefile`, `LICENSE`, `.gitignore`) indexes; other extensionless files do not.
- The manifest, the work folder and the database are never indexed, even when they sit under the repository root.
- A missing or malformed `indexing` key fails with the key path and the manifest path, like every other manifest key.
- A `max_file_bytes` below 1 is rejected.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST treat the folder holding `.duckdb-vectors.yaml` as the repository and the only indexed folder; the MCP `index` tool MUST NOT take another folder.
- **FR-002**: The system MUST use one database per repository, resolved beside the manifest.
- **FR-003**: The system MUST index as text the suffixes in `indexing.text_extensions` and the classic extensionless filenames, and MUST keep the existing `text/plain` and `text/csv` claims.
- **FR-004**: The default `indexing.text_extensions` MUST include MATLAB `.m`; `.json` MUST NOT be in the default list.
- **FR-005**: The system MUST always apply the `.gitignore` files of the tree first and silently, including nested ones relative to their folder.
- **FR-006**: The system MUST apply the documented built-in list, then the patterns of `indexing.ignore`, after `.gitignore`. A pattern of `indexing.ignore` adds to the built-in list, and `!pattern` drops one of its patterns (#187).
- **FR-007**: The system MUST let `indexing.include` re-include a path skipped by `indexing.ignore` or by the rule on dot names, and MUST NOT let it override `.gitignore` or `indexing.secrets`.
- **FR-008**: The system MUST never index a path matched by `indexing.secrets`, even when explicitly included, and MUST warn when an include asks for one.
- **FR-009**: The system MUST skip a file larger than `indexing.max_file_bytes` (default 524288 bytes) before reading it.
- **FR-010**: The system MUST skip a file whose first 8 KiB hold a NUL byte, as binary.
- **FR-011**: The system MUST count skipped files per reason (`gitignored`, `ignored`, `hidden`, `secret`, `too_large`, `binary`) and expose them in the index report.
- **FR-012**: The MCP server MUST honor the manifest's `recursive` value instead of a hard-coded false.
- **FR-013**: The MCP surface MUST offer a `files` tool listing indexed paths with chunk counts, and `search` MUST support filtering on `document.path`.
- **FR-014**: Every `indexing` key MUST be optional and MUST have a documented default; `max_file_bytes` MUST be at least 1.
- **FR-015**: The default documentation-only workflow MUST keep working: a folder of Markdown and PDF pages indexes as before.
- **FR-016**: The system MUST skip a file or a folder whose name starts with a dot, at any depth under the indexed folder, unless `indexing.include` names it or it is the memory folder of the manifest, and MUST count it as `hidden` without naming it (#187).
- **FR-017**: `annotate` and the checks of annotations MUST read the Markdown and PDF files that the index keeps, by the same rules. The evaluation commands MUST read every file that the index keeps, and no other (#187).

### Key Entities

- **Indexing settings**: the `indexing` section of the manifest: text extensions, ignore patterns, include patterns, secret patterns, maximum file bytes.
- **Walk rules**: the compiled selection applied to each candidate file: gitignore matcher, pattern lists, size cap, binary sniff.
- **Skip report**: counts per reason, carried by the index report.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the fixture repository, 100% of the expected include list is indexed and 0 of the expected exclude list is indexed.
- **SC-002**: Every excluded file is attributed to exactly one reason, and the sum of the reasons equals the number of files skipped.
- **SC-003**: A `.m` MATLAB file is searchable with the default configuration, with no manifest key.
- **SC-004**: Changing one `indexing` key changes the indexed set accordingly, with no code change.
- **SC-005**: A path matched by both `.gitignore` and `include` is never indexed (0 occurrences in the tests).
- **SC-006**: The files over 512 KiB and the binary files of the fixture are never embedded.
- **SC-007**: An MCP client can list the indexed files and restrict a search to one path.

## Assumptions

- The manifest sits at the repository root; `pages` defaults to `.` and `recursive` defaults to `true`.
- `.gitignore` is the repository owner's source of truth and outranks every manifest key; global git excludes and `.git/info/exclude` are out of scope.
- The ignore matcher implements the common gitignore subset with the standard library, with no new runtime dependency.
- Secret exclusion is path-based; content scanning is out of scope.
- AST chunking, symbol graphs and cross-file resolution are out of scope (#139).
