# Research: MCP data surface for agents

Measurements come from the spike of 2026-12-22 on a private corpus (213 documents, 4,866 chunks) and from a synthetic database of 10,000 documents, 200,000 chunks and 1.4 million attribute rows.

## R1. Precompute or query live

**Decision**: every figure is computed live from `chunks`, `chunk_attributes` and the graph tables. No new table. `kb_attribute_stats` and `kb_vocabulary` stay for the SQL users, and the new tools do not read them.

**Rationale**: figures must follow the filter of the call, which precomputed statistics cannot do. Best of three runs on the synthetic database:

| Query | Time |
| --- | --- |
| `count_documents`, two constraints | 11 ms |
| `list_documents`, first page | 8 ms |
| `list_values`, whole index | 23 ms |
| `describe_attributes`, all names | 38 ms |
| Level of one attribute, document or section | 54 ms |
| `list_chunks`, first page | 7 ms |

**Alternatives considered**: more columns in the statistics tables. Rejected: a second source of truth, a slower indexing, and no support for filters.

## R2. Matching whole documents

**Decision**: the filter compiler gets a `unit`, `chunk` (default, as today) or `document`. For `document`, each attribute becomes its own predicate over `locator`:

- positive operators of one attribute, together: `locator IN (SELECT locator FROM chunks WHERE <predicates>)`;
- `all`: one such predicate per value, so that different sections may carry the values;
- `ne` and `nin`: the attribute is present in the document, and `locator NOT IN` the documents that have the value;
- `exists: false`: `locator NOT IN` the documents that have the attribute.

**Rationale**: the spike showed that chunk semantics return a document "without topic" when only one of its sections has none.

**Alternatives considered**: aggregating the attributes of each document in a table. Rejected by R1.

## R3. Built-in fields

**Decision**: `locator`, `title`, `position` and `indexed_at` compile to columns of `chunks`, only when the caller asks for it with `fields=True`. The MCP tools do; the SDK and the command line do not. `$.title` always means the attribute.

`indexed_at` takes ISO 8601. A value with an offset is converted to UTC, and a value without one is read as UTC. Operators that make no sense for a column are refused with the valid ones: `position` is a number, `indexed_at` a time, `exists` and `type` apply to attributes only.

**Rationale**: an SDK caller may filter today on a front matter attribute named `title`; its results must not change.

**Alternatives considered**: prefixed names such as `@title`. Rejected: agents copy field names from results, and FR-007 asks that they work as is.

## R4. Concept ids and `under`

**Decision**: tools give and take the compact form, such as `kb:database`, which the chunks already store. The indexer records the prefixes of the scheme in `index_state` under `graph_prefixes`, and includes them in the fingerprint of the graph, so that the next indexing writes them on an older database. A full IRI is accepted as input too.

`under` applies to `skos.subject`. It expands the concept with a recursive query over `concept_edges`, with `UNION` and not `UNION ALL`, then matches `chunk_subjects`.

**Rationale**: today `vocabulary` returns IRIs while chunks store compact names, so a filter copied from it returns nothing, silently. The recursive query was run on a scheme with a cycle and a concept with two parents: it ends, and counts each chunk once.

**Alternatives considered**: a new column in `concepts`. Rejected: it changes a table that the SQL reference documents. Opening the scheme file in the server: rejected, since the file may be absent or newer than the index.

**Limit**: on a database written by an earlier release, `list_concepts` and `under` answer that a new indexing is needed.

## R5. Paging

**Decision**: one page function for the three lists, with an offset in an opaque cursor. The cursor also carries the tool, the order, the hash of the arguments and the identity of the index. The identity adds the number of chunks and the latest `stamped_at` to the current one.

**Rationale**: a cursor is refused as soon as the index changes, so an offset is exact, and the keyset conditions that caused the paging defect of `find` disappear. The current identity only follows the statistics, which are rebuilt at the end of a job: chunks written during a job would shift the pages unseen.

**Alternatives considered**: keep keyset paging. Rejected: four hand-written conditions for a gain that does not show at this scale.

## R6. Structured content and annotations

**Decision**: tools return `dict[str, Any]`, and declare `ToolAnnotations`. The shapes live in the [contract](contracts/mcp-tools.md) and in the tests.

**Rationale**: checked with the installed SDK, on a one-tool server:

| Return type | Structured content | Definition |
| --- | --- | --- |
| `dict` | no | 38 tokens |
| `dict[str, Any]` | yes | 52 tokens |
| Pydantic model | yes | 241 tokens |

Models for eleven tools would use most of the budget of SC-007.

## R7. Indexing time in UTC

**Decision**: the store writes `stamped_at` as a naive UTC time. The tools return it as `indexed_at`, with a `Z`.

**Rationale**: the column is a `TIMESTAMP`. DuckDB converts an aware Python time to the local zone when it writes it: 21:46 UTC was stored as 22:46 in Paris. A time without zone, taken in UTC, is stored as is. Changing the type of the column would need a migration and break SQL users.

**Limit**: rows of earlier releases keep a local time until they are indexed again. The upgrade reference says so.

## R8. Where the code goes

**Decision**: a new module `catalog.py` holds the read-only queries, as functions that take a connection and return plain data. `mcp_server.py` keeps the tools: arguments, descriptions, errors.

**Rationale**: `mcp_server.py` has 1,555 lines and mixes SQL with descriptions. Separate queries can be tested without a server, and the second increment can use them.

## R9. Replacing the tools

**Decision**: the new tools are added beside the old ones, then the old ones are removed in one step with the documentation, the packaged tool lists and the smoke script. Both steps ship in the same release.

**Rationale**: every intermediate commit passes the gate, and no user sees two surfaces.

**Files that name the removed tools**: the MCP, filters, settings, SQL, command line and upgrade references; the clustering and performance workbooks; the coding agents and docker-agent guides; two Windows procedures; `src/windows_installer/mcpb/manifest.json`; `fixtures/docker-agent`; `fixtures/hol-guard`; `scripts/smoke_mcp_bundle.py`; three feature files.

## R10. Measuring SC-001 and SC-008

**Decision**: a manual comparison before the release, described in the [quickstart](quickstart.md), with the current surface taken from the last released version. The token sizes and SC-007 are checked by tests.

**Rationale**: the test suite runs without network or model, so it cannot run an agent.
