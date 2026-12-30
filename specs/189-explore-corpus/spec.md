# Feature Specification: One way to explore a corpus

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-30

**Status**: Draft

**Input**: GitHub issue [#189](https://github.com/bernard357/duckdb-vectors/issues/189): k-means on chunks, with a number of clusters that follows the size of the corpus, for the CLI, MCP and Python.

**Ticket**: #189 (synced 2026-12-30)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See what a corpus contains (Priority: P1)

A person who discovers a corpus runs one command, with no parameter, and reads the list of its subjects.

**Why this priority**: it is the reason of the ticket. The command that exists puts a whole corpus in one group.

**Independent Test**: index a folder, run `dv explore`, and read one line per cluster.

**Acceptance Scenarios**:

1. **Given** an indexed corpus, **When** the person runs `dv explore`, **Then** every cluster is printed on one line, with its id, its numbers of chunks and documents, and its distinctive terms.
2. **Given** a list of clusters, **When** the person runs `dv explore corpus/3`, **Then** the evidence of this cluster is printed: headings, passages and main documents.
3. **Given** the option `--dry-run`, **When** the person explores, **Then** the same clusters are printed and nothing is written.
4. **Given** a generation model in the manifest, **When** the person explores, **Then** this model is not called.

---

### User Story 2 - Share the clusters between surfaces (Priority: P1)

An agent or a program continues from the clusters that a person saw, and the other way round.

**Why this priority**: one concept is useful only when its three surfaces agree.

**Independent Test**: make the clusters on each surface, and compare them.

**Acceptance Scenarios**:

1. **Given** one index, **When** the CLI, MCP and Python cluster it, **Then** the clusters are the same.
2. **Given** clusters made on one surface, **When** another one reads them or filters on them, **Then** it finds the same chunks.

---

### User Story 3 - Explore a corpus of any size (Priority: P2)

The number of clusters stays readable from one hundred to one hundred thousand chunks.

**Why this priority**: a newcomer cannot choose this number.

**Independent Test**: compute the default number for several sizes.

**Acceptance Scenarios**:

1. **Given** 100, 1,000, 10,000 and 100,000 chunks, **When** no number is asked, **Then** 10, 20, 30 and 40 clusters are looked for.
2. **Given** a corpus of one document, **When** it is explored, **Then** it has clusters too.

### Edge Cases

- One chunk, or chunks that are all the same: one cluster.
- Fewer distinct chunks than the number of clusters: fewer clusters.
- A database with drafts of an earlier release: they are ignored by readers, and deleted by the first writer.
- A database with the attributes that `dv cluster` wrote: the next index removes them, and keeps a `cluster` set in front matter.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Clusters MUST be made of chunks, by k-means, after subtraction of the mean of the scope. A document can be in several clusters.
- **FR-002**: Every chunk of the scope MUST be in one cluster. No cluster is dissolved for its size.
- **FR-003**: By default, the number of clusters MUST be `10 × log10(chunks) − 10`, rounded, at least 2 and at most the number of chunks. A request MAY set another number, from 2 to 100.
- **FR-004**: The same index and the same request MUST give the same clusters and ids on the CLI, MCP and Python.
- **FR-005**: The result MUST be saved in the tables `cluster_drafts` and `cluster_members` of the database, and nowhere else. A dry run MUST write nothing.
- **FR-006**: `cluster_chunks` MUST replace `cluster_documents` on MCP and Python, without the argument `kind` and without alias. The default name of a draft MUST be `corpus`.
- **FR-007**: The filter `cluster_group` MUST select the chunks of a cluster, and not the other chunks of their documents.
- **FR-008**: `dv explore` MUST print all the clusters, and the evidence of one cluster when its id is given.
- **FR-009**: No surface may call a generation model to make, describe or name clusters.
- **FR-010**: `dv cluster`, the attributes `$.cluster` and `$.cluster_label` that it wrote, and the view `kb_clusters` MUST be removed. An attribute `cluster` that comes from a document MUST be kept.
- **FR-011**: Drafts of earlier releases MUST be ignored by readers, and deleted by the first writer.
- **FR-012**: `assign_labels` MUST keep working with the sections of the chunks of a cluster, with the strongest quarter by default.
- **FR-013**: `dv status` MUST list the drafts with their state, and suggest `dv explore` when there is none.

### Replaced requirements

- In [170-knowledge-loop](../170-knowledge-loop/spec.md): FR-001 and FR-003 (kinds of grouping), FR-027 (name of the tool) and FR-028 (`dv cluster` keeps working). FR-005 stands, without the kind.
- In [159-mcp-cluster-verbs](../159-mcp-cluster-verbs/spec.md): what remained of it, which was the state of `dv cluster`.

## Success Criteria *(mandatory)*

- **SC-001**: On the reference corpus of 4,890 chunks, no cluster holds more than 10% of the chunks.
- **SC-002**: 100,000 chunks of 256 dimensions, the size of the default model, are explored in less than two minutes on a laptop.
- **SC-003**: A person who does not know a corpus names five of its subjects after one command.

## Assumptions

- Naming clusters, approving the names and writing labels are for follow-up tickets.
- An older release that reads a newer file fails only when it reads the drafts, so `SCHEMA_VERSION` does not change.
