# Feature Specification: Typed MCP retrieval surface

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-12

**Status**: Draft

**Input**: GitHub issue [#129](https://github.com/bernard357/duckdb-vectors/issues/129), from a research session on MCP knowledge bases that expose structured query and meta-information to agents.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Discover what can be filtered (Priority: P1)

An agent connecting to a knowledge base needs to know which attributes exist, their type and shape, how widely they are populated, and which values are valid before it writes a constraint. Today it must learn SQL view and column names and guess at values. The new `schema` and `stat` tools give it a compact attribute map and detail on selected attributes, so it can construct a valid filter on the first attempt.

**Why this priority**: Every other story depends on valid filters; without attribute discovery, constrained retrieval returns empty results and the agent cannot tell whether the corpus is empty or its guess was wrong.

**Independent Test**: Index a small corpus with scalar, array, numeric, boolean, dated and missing attributes, then ask for the attribute list and detail for two attributes; confirm every reported type, coverage and sample value matches the indexed documents.

**Acceptance Scenarios**:

1. **Given** an indexed knowledge base, **When** the agent requests the attribute list, **Then** each attribute is returned once with its path, kind (scalar or array), type, coverage, filterability, origin (core or projected) and applicable operators, in a bounded response.
2. **Given** the attribute list, **When** the agent requests detail for a selected attribute, **Then** it receives distinct count, top values with counts, a distribution shape, sample values and one valid example filter.
3. **Given** a knowledge base indexed by an older version without statistics, **When** the agent requests the attribute list, **Then** it receives an explicit unavailable signal rather than empty or invented statistics.

---

### User Story 2 - Retrieve relevant chunks under constraints (Priority: P1)

An agent asking a focused question needs ranked retrieval constrained by what it learned from `schema` and `stat`, such as only staff-audience chunks about SQL. `search` accepts the same filter grammar as the other tools and still returns one ranked set of chunks, with a clear signal when fewer than requested are found.

**Why this priority**: Ranked retrieval is the primary way an agent grounds an answer, and metadata filtering is the documented way to raise retrieval precision.

**Independent Test**: Index a small corpus, call `search` with a filter that excludes every matching chunk, then call it with a filter that includes them; confirm all returned chunks satisfy the filter and that the first call reports a smaller count rather than inventing hits.

**Acceptance Scenarios**:

1. **Given** an indexed knowledge base, **When** the agent searches with a plain question and no filter, **Then** it receives up to `top_k` ranked chunks with content, source, title and metadata.
2. **Given** an indexed knowledge base, **When** the agent searches with a filter, **Then** every returned chunk satisfies the filter, including when the filter applies to an array attribute.
3. **Given** a selective filter, **When** the fewer eligible chunks are ranked, **Then** the response reports the number actually returned and contains no cursor and no promise of a next page.

---

### User Story 3 - Enumerate every matching chunk (Priority: P2)

An agent that needs all chunks matching a constraint, for example to review every open incident, cannot use a ranked top-k tool. `find` returns full chunk content in a fixed, stable order and lets the agent request the next page with an opaque cursor.

**Why this priority**: Exhaustive enumeration is a distinct need from discovery and is the second half of the shared filter contract.

**Independent Test**: Index a corpus with several chunks sharing the same timestamp, page through them with a small limit, and confirm every matching chunk appears exactly once and in stable order.

**Acceptance Scenarios**:

1. **Given** an indexed knowledge base, **When** the agent calls `find` with a filter and a limit, **Then** it receives that many full chunks ordered by most recent change first, with stable tie-breaking, plus a next cursor when more remain.
2. **Given** a cursor from a previous page, **When** the agent requests the next page with the same filter and an unchanged index, **Then** it receives the next chunks with no repeats or omissions.
3. **Given** a cursor from a previous page, **When** the filter or the index changed since the cursor was issued, **Then** the request is rejected with a message explaining that the cursor is stale.

---

### User Story 4 - Count and group matching chunks (Priority: P2)

An agent often needs a number, not the chunks: how many staff chunks mention SQL, or how many per topic. `count` accepts the same filters as `find`, returns a scalar count, and optionally groups by one attribute.

**Why this priority**: This replaces the most common aggregation queries without giving the agent an unbounded query language.

**Independent Test**: Index a corpus, count with a filter, then page `find` with the same filter; confirm the count equals the number of distinct chunks found. Group the same filter by an array attribute and confirm overlapping groups are explained.

**Acceptance Scenarios**:

1. **Given** an indexed knowledge base, **When** the agent counts with a filter, **Then** it receives a single integer that matches the number of chunks `find` would return for the same filter.
2. **Given** an indexed knowledge base, **When** the agent counts with a filter and one grouping attribute, **Then** it receives typed group values with counts, a bounded number of groups, an `other` count and a truncation signal.
3. **Given** a grouping attribute whose values are arrays, **When** the agent counts grouped results, **Then** the response states that a chunk contributes to each of its values and group counts may exceed the total.

---

### User Story 5 - Use the right vocabulary (Priority: P2)

An agent chooses query terms and filter values from free-text guesses. `vocabulary` returns the controlled concepts actually used in the corpus, with labels, hierarchy, chunk counts and validation findings, so the agent can pick canonical terms.

**Why this priority**: Vocabulary discovery is the meta-information that makes the filter grammar usable on corpora with SKOS subject schemes.

**Independent Test**: Index a corpus with a small SKOS scheme where one concept is used by several chunks and one concept lacks a preferred label; confirm the used concept has a count, the hierarchy resolves, and the validation finding is reported.

**Acceptance Scenarios**:

1. **Given** a configured SKOS scheme and an indexed corpus, **When** the agent requests the vocabulary, **Then** it receives JSON concepts with preferred labels, level, broader and narrower relations and a chunk count, bounded by the requested root, depth and limit.
2. **Given** a scheme with a concept missing a preferred label or a cycle, **When** the agent requests the vocabulary, **Then** the validation finding is surfaced alongside the concepts.
3. **Given** no scheme or an unavailable parser, **When** the agent requests the vocabulary, **Then** the tool reports that the vocabulary is unavailable without failing the other tools.

---

### User Story 6 - Keep advanced SQL off the agent surface (Priority: P3)

The agent-facing tool set currently includes a general SQL tool whose schema it cannot safely explore. The new tools cover retrieval, enumeration and aggregation, so the agent surface drops `sql`; power users and CI still have it on the command line and the SQL views remain unchanged.

**Why this priority**: A smaller, typed surface reduces wrong tool choices and removes an unbounded query language from agent context, while preserving an escape hatch for humans.

**Independent Test**: List the tools exposed by the server, confirm `sql` is absent and the six new or changed tools are present, then run the CLI SQL command and confirm it still works.

**Acceptance Scenarios**:

1. **Given** the new server, **When** the agent lists the available tools, **Then** `sql` is absent and `search`, `find`, `count`, `schema`, `stat`, `vocabulary`, `report` and `index` are present as applicable.
2. **Given** the MCP tool is removed, **When** a power user runs the CLI SQL command, **Then** the named statements and read-only queries work as before.

### Edge Cases

- An array attribute such as `topics` must match on any element for `eq` and `in`, and require all values for `all`; a plain string comparison over the JSON text is not acceptable.
- A missing attribute never matches `ne` or `nin`, and absence is expressed by `exists: false`.
- Values are typed and exact: a number does not match the same text as a string, and a type mismatch is an error or a non-match under a documented rule, never silent coercion.
- Unknown attribute paths and unknown operators return a corrective message naming valid alternatives.
- Attribute paths are dotted and validated; no user string is interpolated unchecked into a query.
- A cursor from a different filter, order or index version is rejected rather than silently returning inconsistent chunks.
- `find` with no constraint either requires an explicit match-all flag or is rejected; it never silently starts an unbounded scan.
- `count` groups are bounded and report an `other` bucket; array groups can overlap and sum above the total.
- `search` may return fewer chunks than `top_k`; this is reported, not padded with non-matching chunks.
- Statistics generated by an older index version are marked unavailable rather than trusted.
- A knowledge base with no SKOS scheme reports `vocabulary` as unavailable and keeps all other tools working.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The agent surface MUST expose `search` with a text query, an optional `filters` argument and a `top_k` cap.
- **FR-002**: `search` MUST return one ranked set only, with no cursor, and MUST report the number of chunks returned.
- **FR-003**: Every chunk returned by `search`, `find` and `count` MUST satisfy the supplied filters.
- **FR-004**: The agent surface MUST expose `find` with filters, a bounded limit and an opaque continuation cursor.
- **FR-005**: `find` MUST order chunks by most recent change first with a stable tiebreaker, and MUST NOT repeat or omit chunks across consecutive pages with an unchanged index.
- **FR-006**: `find` MUST reject a cursor when the filter, order or index identity differs from the one that issued it.
- **FR-007**: `find` MUST return full chunk content and the same identity and metadata fields as `search`.
- **FR-008**: Filters MUST be an AND-combination of attribute constraints, each constraint operator-driven, with `in` and `nin` expressing an OR over values.
- **FR-009**: The filter grammar MUST support `eq`, `ne`, `in`, `nin`, `all`, `exists`, `gt`, `gte`, `lt`, `lte`, `prefix`, `contains` and `type`, with `exists: false` expressing absence.
- **FR-010**: Filtering MUST be typed and exact, MUST treat array attributes as sets, and MUST NOT coerce between strings, numbers and booleans.
- **FR-011**: Unknown attributes and operators MUST return an error that names valid alternatives.
- **FR-012**: The same filter definition and evaluation MUST be used by `search`, `find` and `count`.
- **FR-013**: The agent surface MUST expose `schema` returning a bounded list of attributes with path, scalar or array kind, type, coverage, filterability, origin and applicable operators, and MUST NOT expose SQL views or statements there.
- **FR-014**: The agent surface MUST expose `stat` accepting a bounded list of attributes and returning KB-wide distinct counts, top values with counts, distribution shape, sample values and a valid example filter per attribute.
- **FR-015**: Attribute statistics MUST be produced during indexing, stored in the knowledge base file, versioned, and read directly by `schema` and `stat`.
- **FR-016**: Missing or stale statistics MUST be reported as unavailable rather than silently returned as empty results.
- **FR-017**: The agent surface MUST expose `count` accepting filters and an optional single grouping attribute, returning a scalar count and, when grouped, typed group values with counts, an `other` bucket and a truncation signal.
- **FR-018**: `count(filters)` MUST agree with the number of chunks `find(filters)` returns.
- **FR-019**: The agent surface MUST expose `vocabulary` returning JSON concepts with preferred labels, hierarchy, chunk counts, roots, validation findings and source identity, bounded by root, depth, prefix and limit.
- **FR-020**: Vocabulary data MUST be derived from the configured SKOS scheme during indexing and stored in the knowledge base file, with the source identity recorded for drift detection.
- **FR-021**: `vocabulary` MUST report validation findings such as missing preferred labels and cycles, and MUST degrade to unavailable when no scheme or parser is present.
- **FR-022**: The general SQL tool MUST be removed from the agent surface while the CLI SQL command, its quality checks and the SQL views remain available unchanged.
- **FR-023**: Tool descriptions and server instructions MUST state which tool to use for discovery, ranked retrieval, enumeration and counting, and MUST stop pointing the agent at SQL.

### Key Entities *(include if feature involves data)*

- **Chunk**: the retrievable unit, with stable identity, content, source, title, last-change time and a metadata mapping.
- **Attribute**: a metadata path, with a scalar or array kind, one or more value types, coverage across chunks, filterability, a core or projected origin, and a set of applicable operators.
- **Filter**: an AND-combination of attribute constraints, each with an operator and typed values; used unchanged by `search`, `find` and `count`.
- **Cursor**: an opaque continuation token carrying the order, last sort tuple, filter identity and index identity.
- **Attribute statistics**: indexing-time aggregate for an attribute, with coverage, distinct count, bounded top values, distribution shape and sample values.
- **Vocabulary concept**: a SKOS concept with preferred label, hierarchy relations, chunk count and validation findings.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An agent can construct a valid filter from the attribute list and detail on the first attempt in at least 9 out of 10 trial questions, without reading SQL schemas or guessing values.
- **SC-002**: For every filter used in testing, the count returned by `count` equals the number of distinct chunks returned by paging `find` to exhaustion.
- **SC-003**: Paging `find` over a corpus of at least 100 chunks with a page size of 10 returns every matching chunk exactly once and in stable order.
- **SC-004**: Every chunk returned by filtered `search` satisfies its filter, verified over a test set including array, numeric, boolean, absent and dotted-path attributes.
- **SC-005**: An agent can answer “how many”, “which” and “what values exist” questions for a corpus without issuing a single SQL statement or reading raw JSON.
- **SC-006**: The agent tool list contains no general SQL tool, and all of the CLI SQL commands used by CI still work unchanged.

## Assumptions

- The last-change timestamp of a chunk is preserved when its content does not change during re-indexing, so it is a meaningful ordering key.
- The SKOS scheme, when present, is configured for the knowledge base; `rdflib` is optional and its absence makes `vocabulary` unavailable, not the server unusable.
- Default bounds are provisional: `find` returns at most 100 chunks per page, `count` reports at most 20 groups, `schema` at most 100 attributes, `stat` 1 to 10 attributes and `vocabulary` depth 1 by default with a maximum of 3.
- `find` with an empty filter object is rejected in v1; an explicit match-all flag can be added later.
- Ordering stays a fixed `stamp DESC` enum in v1; a future `order` parameter requires a cursor version bump.
- `count` grouping uses a bounded top-N plus `other` rather than a cursor in v1.
- Module names, table names and tool argument names are those recorded in issue #129 and are treated as provisional until exploration confirms them.
- Removing `sql` from the MCP surface is a breaking change for MCP clients; the CLI and SDK are unaffected.
