# Research: typed MCP retrieval surface

## 1. Where the filter contract lives

**Decision**: Put the filter models, validation, error messages and SQL predicate compiler in a new `src/duckdb_vectors/filters.py`, and have `search`, `find` and `count` all call it. `_metadata_clause()` in `store.py:735` becomes a compatibility adapter or is removed.

**Rationale**: `VectorStore.query()` already accepts a `filter` dict and `_metadata_clause()` AND-combines `json_extract_string(metadata, $.key) = value` over both ranking paths (`store.py:766-822`). That is the right starting point but is not a public contract: it stringifies all values, cannot match an element of an array such as `topics`, and has no error messages for bad paths or operators. A shared module gives three tools one semantics and makes the count/find invariant testable.

**Alternatives considered**: keep per-tool ad hoc filters (rejected — divergent semantics); grow `store.py` (rejected — couples the contract to storage and leaves a private helper); use a full `and`/`or`/`not` AST as QMD does (deferred — more surface than needed and no top-level OR requirement).

## 2. How filtered retrieval executes

**Decision**: Materialize metadata leaves into `chunk_attributes(chunk_id, path, value, type)` with indexes on `(path, value)` and `chunk_id`, and compile filters against that table. Keep the existing BM25 and vector indexes.

**Rationale**: Plain indexes on a JSON column do not accelerate `json_extract_string`. A normalized table gives typed equality, `in`, `exists`, grouping and coverage from the same rows, and fixes array elements by storing one row per element. The store already has a pattern for derived tables: graph tables `concepts`, `concept_edges`, `chunk_subjects` with a fingerprint in `index_state` (`store.py:77-81`, `664-712`).

**Alternatives considered**: keep the current JSON extraction (rejected — arrays and typed values fail); add an index on `metadata` (rejected — no effect on extracted values); post-filter ranked results (rejected — can return almost nothing under a selective filter).

**Write paths to keep in sync** (`store.py`): `put_vectors` :443-465 and `_write_rows` :510-543 / `_write_sub_batch` :562-595, `add_texts` :597-618, `delete_vectors` :648-662, and the indexer's `_delete_chunks` :464-473 and `_purge_all` :491-496. All already mark the store stale through `_mark_stale()` :303-319; the derived attribute rows belong in the same transactions.

## 3. Where to derive statistics and vocabulary

**Decision**: Rebuild attribute statistics and vocabulary at the end of an indexing job, next to the existing `store.refresh_graph(...)` call in `indexer.py:313-331`, and store them in dedicated tables with a version, generation time and index stamp.

**Rationale**: These are discovery calls an agent makes often; making them table reads avoids `json_tree` scans on every call. The indexer already has a single `stamp = datetime.now(UTC)` at :220 and a fingerprint-gated derived-table pattern. Recomputing wholesale at the end of the job is O(n) once and avoids incorrect incremental merges when documents are removed or types change.

**Alternatives considered**: compute on demand from `kb_annotations` (rejected — repeated cost and stale-prone); incremental merge (rejected — hard to keep correct for arrays, removals and type changes).

## 4. Vocabulary source and wire format

**Decision**: Parse the configured SKOS Turtle with the existing `load_scheme()` (`skos.py:527-604`) during indexing, store concepts with chunk counts in `kb_vocabulary`, record the scheme path and fingerprint via `Scheme.fingerprint()` (`skos.py:395-404`), and return JSON with validation findings from `Scheme.check()` (`skos.py:406-475`).

**Rationale**: `skos.py` already resolves `broader`/`narrower` inverses, levels, labels and policy validation, and `config.py:215-216, 259-268` resolves `skos_scheme`/`topics_scheme` with `.skos.ttl` fallback. At index time `indexer.resolve_concepts` :418-440 already writes `skos.subject` into chunk metadata, so counts come from `kb_subjects`. `rdflib` is an optional `skos` extra (`pyproject.toml:67`), so the tool degrades to unavailable instead of failing the server.

**Alternatives considered**: raw Turtle over MCP (rejected — JSON is more reliably consumed by agents); parsing on each call (rejected — cost and optional dependency); deriving from topics only (rejected — loses hierarchy and validation).

## 5. Paging and ordering

**Decision**: `find` pages with a keyset cursor over `(stamped_at DESC, chunk_id ASC)`, carrying order, filter hash and index identity. `search` returns one set and no cursor.

**Rationale**: `stamped_at` is written once per batch from the indexer's UTC stamp and preserved for unchanged rows, so it is a real change time. Keyset paging is stable under inserts and deletes, whereas offset paging skips or repeats rows. Ranked search has a `top_k` contract and `fetch = max(top_k * 4, top_k)` (`store.py:875`), so a selective filter legitimately returns fewer hits; paging a ranked list would mostly return lower-relevance chunks.

**Alternatives considered**: offset paging (rejected — unstable under a changing index); cursors on `search` (rejected — dilutes the discovery contract); client-side filtering (rejected — no guarantee and more context cost).

## 6. Agent-facing tool surface

**Decision**: MCP exposes `search`, `find`, `count`, `schema`, `stat`, `vocabulary`, `report` and `index`. `sql` is removed from MCP only; `cli/sql.py`, its `--check`/`--list`/`--init` options and the `kb_*` views stay unchanged.

**Rationale**: `schema` currently returns `views` and `statements` from `VIEWS` and `available(sql_folder)` (`mcp_server.py:528-574`), and `sql` runs arbitrary read-only statements (:576-647). Once `stat` and `count` cover discovery and aggregation, those two tools are the only part of the surface that requires an agent to learn SQL. The CLI already serves power users and CI, so nothing is lost.

**Alternatives considered**: keep `sql` as an escape hatch (rejected — the issue chose a smaller typed surface); deprecate behind a flag (deferred — more surface during transition); remove the CLI too (rejected — quality gates and power users need it).

## 7. Documentation and verification impact

**Decision**: Update the MCP reference and the pages that name the MCP tools; keep the CLI SQL pages unchanged; rebuild documentation and run the end-to-end MCP check.

**Rationale**: `git grep` found MCP tool descriptions in `documentation/_include-mcp-entry.md` (included by seven guides), `communication-kit.md:106`, `concepts-workbook.md:44`, `docker-agent-guide.md:36`, `mcp-reference.md`, three setup procedures, `sql-reference.md:113,121`, plus the server description/instructions (`mcp_server.py:51-77`), MCP tests (:492-645), `tests/test_features_query_tool.py`, `features/the-agent-queries-the-knowledge-base.feature` and a store docstring (`test_duckdb_vectors_store.py:316`). `mcp-reference.md` is at 2403 of a 2500-word budget, so the `sql` section must be replaced, not appended to.

**Alternatives considered**: leave old descriptions until release (rejected — agents would be told to call a tool that no longer exists); add a new documentation page (rejected — the conventions prefer editing existing references).
