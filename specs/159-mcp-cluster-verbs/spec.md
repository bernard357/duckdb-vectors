# Feature Specification: MCP cluster verbs and cluster state

**Feature Branch**: `159-mcp-cluster-verbs`

**Created**: 2026-12-18

**Status**: Draft

**Input**: User description: "feat(mcp): expose index and cluster verbs and the cluster state to agents", GitHub issue #159, chained from #149.

**Ticket**: #159 (synced 2026-12-18)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Regroup the archive from an agent (Priority: P1)

An agent that only speaks MCP is asked to refresh the knowledge base and regroup it. It runs the index, runs the clustering with the parameters it chose, and lists the resulting groups, all through tools.

**Why this priority**: it is the core of the ticket: today the agent can read cluster attributes but can never create or refresh them.

**Independent Test**: from an MCP session on a served folder, call `index`, then `cluster`, then `clusters`, and check that the groups of the last run are returned.

**Acceptance Scenarios**:

1. **Given** a served folder with documents, **When** the agent indexes and clusters, **Then** `clusters` returns state `current`, the parameters of the run and at least one group.
2. **Given** a current clustering, **When** the agent clusters again with another threshold and min size, **Then** `clusters` returns only the latest parameters and the groups of that run.
3. **Given** a current clustering, **When** the agent lists one group by id, **Then** it gets the sorted member documents of that group.

---

### User Story 2 - See that indexing invalidated the groups (Priority: P1)

After any index, the groups derived from the previous embeddings no longer describe the archive. The agent must see that fact, and the parameters of the last run, instead of silently reading stale attributes.

**Why this priority**: stale groups are worse than no groups: an agent would answer from a map that no longer matches the corpus.

**Independent Test**: cluster, index, then call `clusters`: state is `invalidated`, the groups are empty, the latest parameters and the invalidation time are readable.

**Acceptance Scenarios**:

1. **Given** a clustered knowledge base, **When** the index runs, **Then** the derived cluster values are gone and `clusters` reports `available: false` with state `invalidated`.
2. **Given** the invalidation, **When** the agent clusters again, **Then** the state returns to `current`.
3. **Given** a document whose front matter sets a cluster, **When** the index runs, **Then** that value survives, is reported as pinned, and the rest is invalidated.

---

### User Story 3 - Learn the lifecycle rules from the tools (Priority: P2)

An agent discovers the rules without reading the source: index invalidates clusters, clustering must be re-run, only the latest parameters are kept, ids may change.

**Why this priority**: the behavior is only discoverable if the descriptions carry it; it prevents the most common mistake, trusting old group ids.

**Independent Test**: read the tool descriptions and check that each rule is stated once, in the tool it concerns.

**Acceptance Scenarios**:

1. **Given** the MCP tool list, **When** an agent reads the descriptions, **Then** it can state the index-invalidates rule, the re-cluster step and the latest-parameters rule without calling anything.

---

### Edge Cases

- The knowledge base was never indexed: `clusters` reports no clustering, `cluster` returns an empty report instead of failing.
- A database written before this feature has cluster attributes but no state record: `clusters` reports them as of unknown state rather than crashing.
- An index job is running when `cluster` is called: the call is refused with a message that says to wait, since one writer runs at a time.
- Clustering fails midway: the previous groups and parameters stay in place, and the error is reported.
- A server is started without a folder: `index` is absent; `cluster` is still available when the database is writable.
- A threshold outside 0 to 2, or a min size below 1: the call is refused with the valid range.
- A group becomes empty after a re-run: its id disappears from `clusters` and saved filters on it return nothing.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The MCP server MUST expose an `index` verb only when it serves a folder, and a `cluster` verb when its database is writable.
- **FR-002**: `cluster` MUST accept the threshold, the minimum group size, a force flag and a dry-run flag, with the same defaults as the `dv cluster` command.
- **FR-003**: A successful index MUST remove the derived cluster values from the knowledge base, so a filter on an old group returns nothing, and MUST record the invalidation in the database.
- **FR-004**: Cluster values that come from source documents (front matter) MUST survive an index and MUST be reported as pinned.
- **FR-005**: The database MUST record the state of the clustering (`current` or `invalidated`), the parameters of the latest run (threshold, min size, time), and the time of the last invalidation.
- **FR-006**: The MCP server MUST expose a `clusters` read verb returning the state, the latest parameters, and the groups with their id, label, medoid, document count and chunk count.
- **FR-007**: `clusters` MUST return the sorted member documents of a group when called with one id.
- **FR-008**: The descriptions of `index`, `cluster` and `clusters` MUST state the lifecycle rules: index invalidates, clustering must follow, only the latest parameters are kept, ids may change.
- **FR-009**: A second clustering run MUST replace the previous groups and parameters, and MUST NOT keep a history.
- **FR-010**: A clustering run that fails MUST leave the previous groups, parameters and state unchanged.
- **FR-011**: The `status` command MUST report the clustering state and the latest parameters.
- **FR-012**: Group counts in `clusters` MUST be document counts, and the documented difference from the chunk counts of `count` and `stat` MUST stay explicit.

### Key Entities *(include if feature involves data)*

- **Cluster record**: the persisted state of the clustering: state, latest parameters, timestamps and the assignment of each document.
- **Cluster group**: one theme: stable id, label, medoid, document count, chunk count.
- **Cluster member**: one source document of a group, identified by its path.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An agent can tell in one call whether the groups it sees are current, and when they were invalidated.
- **SC-002**: An agent goes from "regroup this archive" to a list of groups in at most three tool calls (index, cluster, clusters).
- **SC-003**: Every lifecycle rule appears in a tool description: an agent that reads the tool list needs no other source.
- **SC-004**: A parameter change is visible in the next `clusters` response, and no earlier parameter set is returned.
- **SC-005**: Filtering on a group id returns its members before and after a re-index plus re-cluster, with no stale chunk returned.

## Assumptions

- The MCP-only deployment is a supported shape: the server serves a folder and opens a writable database, as `index` already requires.
- Only the latest clustering parameters are kept; no history is required.
- Front matter is the source of truth: a cluster set there is a person's decision, not a derived value.
- Clustering stays explicit: it is never run automatically after an index.
- The clustering algorithm, the attribute names and the default threshold do not change; this feature exposes and records the existing behavior.
- `vocabulary` stays SKOS-only; cluster listing has its own verb.
