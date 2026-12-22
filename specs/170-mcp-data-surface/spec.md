# Feature Specification: MCP data surface for agents

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-22

**Status**: Draft

**Input**: GitHub issue [#170](https://github.com/bernard357/duckdb-vectors/issues/170), first increment: expose the knowledge base to agents as data, not only as a search window. The second increment, the knowledge loop from clusters to sidematter, has its own specification.

**Ticket**: #170 (synced 2026-12-22)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Decide whether a knowledge base fits the question (Priority: P1)

An agent connected to several knowledge bases must choose where to look. Today every server presents the same name and the same instructions, and the report lists every document twice. The owner of a knowledge base gives it a title and a description, and the agent reads what it covers, how large it is and how fresh it is in one short answer.

**Why this priority**: every other use starts with this choice, and an agent that picks the wrong database answers wrongly or not at all.

**Independent Test**: serve two knowledge bases with different titles and descriptions; check that the agent can tell them apart before any call, then call `describe_database` on each.

**Acceptance Scenarios**:

1. **Given** a manifest with a title and a description, **When** an agent connects, **Then** the server instructions carry both before any tool is called.
2. **Given** an indexed knowledge base, **When** the agent calls `describe_database`, **Then** it gets the title, the description, the numbers of documents and chunks, the time of the last indexing, the state of the indexing job, the folders, the most frequent topics, sample document titles, the embedding model with its dimensions, and the attributes placed before and after the text.
3. **Given** a knowledge base of any size, **When** the agent calls `describe_database`, **Then** the answer stays bounded and never lists every document.
4. **Given** a manifest without title or description, **When** the agent calls `describe_database`, **Then** the title falls back to the name of the pages folder and the description is empty.

---

### User Story 2 - Count and list documents (Priority: P1)

An agent is asked "how many documents are about security?" or "list the runbooks that have no owner". Documents are the unit of these questions, while every filter and count of today is about chunks.

**Why this priority**: it is the main gap found by the spike, and it opens classification, inventory and scoping.

**Independent Test**: index a corpus where sections of one document carry different topics; count and list documents with positive and negative filters, and compare with the known answer.

**Acceptance Scenarios**:

1. **Given** an indexed corpus, **When** the agent calls `count_documents` with a filter, **Then** it gets the number of documents that match and the number of chunks they hold.
2. **Given** a document whose sections carry topics x and y separately, **When** the agent lists the documents that have both x and y, **Then** the document is listed.
3. **Given** a document with one section tagged and another not, **When** the agent lists the documents without any topic, **Then** the document is not listed.
4. **Given** more documents than a page holds, **When** the agent follows the cursor of `list_documents`, **Then** every matching document is returned once, no other document is returned, and the total is the same on each page.
5. **Given** a list of attribute names, **When** the agent calls `list_documents`, **Then** each document carries the values of these attributes.

---

### User Story 3 - Understand the attributes and their values (Priority: P1)

Before filtering or classifying, an agent needs to know which attributes exist, what they contain, and which values are in use, for the whole knowledge base or for some documents only.

**Why this priority**: filters are guesswork without it.

**Independent Test**: index a corpus with text, number, boolean, date and list attributes, some at section level; compare the described attributes and values with the known content.

**Acceptance Scenarios**:

1. **Given** an indexed corpus, **When** the agent calls `describe_attributes` without names, **Then** it gets one short entry per attribute.
2. **Given** some attribute names, **When** the agent calls `describe_attributes`, **Then** it gets for each its type, whether it applies to documents or to sections, how many documents have it and how many do not, its shape, its most frequent values, the operators allowed and an example filter that works as given.
3. **Given** a filter, **When** the agent calls `describe_attributes` or `list_values`, **Then** the figures cover the matching documents only.
4. **Given** an attribute with many values, **When** the agent follows the cursor of `list_values`, **Then** each value is returned once, with its number of documents and chunks.

---

### User Story 4 - Read documents, for analysis or for quotes (Priority: P2)

Once documents are chosen, an agent looks at their outline, reads their content at the lowest cost, or quotes the original text exactly.

**Why this priority**: it turns a list of documents into an answer, and depends on the selection of stories 2 and 3.

**Independent Test**: on one long document, get its outline, read all its chunks, then read a passage of the source with line numbers.

**Acceptance Scenarios**:

1. **Given** up to 20 locators, **When** the agent calls `describe_documents`, **Then** it gets for each all its attributes, its size and its outline with the position of each section, without the text.
2. **Given** a locator, **When** the agent calls `list_chunks` with it as a filter and follows the cursor, **Then** it gets every chunk of the document once, in reading order.
3. **Given** a filter and any order, **When** the agent pages through `list_chunks`, **Then** every chunk of every page matches the filter.
4. **Given** a locator, a slug, a fragment or a chunk id, **When** the agent calls `read_document`, **Then** it gets the source text with line numbers, bounded, and knows where to continue.

---

### User Story 5 - Search, then refine (Priority: P2)

An agent searches as today, with the same filters as the other tools, and receives the text without paying for metadata that it did not ask for.

**Why this priority**: search exists already; this story aligns it with the rest of the surface and lowers its cost.

**Independent Test**: run the same search with and without requested attributes; the ranking is identical and the default answer has no metadata.

**Acceptance Scenarios**:

1. **Given** a question, **When** the agent calls `search` without naming attributes, **Then** hits carry their text, title, identifiers and score, and no metadata.
2. **Given** some attribute names, **When** the agent calls `search`, **Then** hits carry these attributes, and the ranking does not change.
3. **Given** a filter on `locator`, **When** the agent calls `search`, **Then** every hit belongs to the named documents.

---

### User Story 6 - Navigate the concepts (Priority: P2)

On a knowledge base with a SKOS scheme, an agent walks the hierarchy, sees how much content each concept covers, and selects everything under a concept.

**Why this priority**: it makes the knowledge graph usable; it concerns only the knowledge bases that have a scheme.

**Independent Test**: index a corpus with a three-level scheme, list a branch, then filter on its root and compare with the known documents.

**Acceptance Scenarios**:

1. **Given** a scheme, **When** the agent calls `list_concepts` with a root at any level, **Then** it gets this concept and its descendants down to the requested depth, and neither its parents nor its siblings.
2. **Given** a concept with narrower ones, **When** it is listed, **Then** its own number of documents and the number for its whole subtree are both given, each document being counted once.
3. **Given** a concept id returned by `list_concepts`, **When** the agent filters with `under` that id, **Then** it gets the documents of the concept and of everything narrower.
4. **Given** no scheme, **When** the agent calls `list_concepts`, **Then** the answer says that none is available, and the other tools are not affected.

---

### User Story 7 - Refresh and see what changed (Priority: P3)

After files were edited, an agent refreshes the index, follows the job, and lists what was indexed again.

**Why this priority**: refreshing exists already; the new part is seeing the result.

**Independent Test**: index a folder, change one file, call `index`, wait for the end of the job, then list the documents indexed since its start.

**Acceptance Scenarios**:

1. **Given** a served folder, **When** the agent calls `index`, **Then** the job starts in the background and `describe_database` shows its progress and its result.
2. **Given** one changed file, **When** the job ends, **Then** a filter on `indexed_at` from the start of the job returns that document and not the unchanged ones.
3. **Given** a job that is running, **When** the agent calls a tool that reads the index, **Then** the answer says that it may be incomplete.

### Edge Cases

- The knowledge base was never indexed: `describe_database` answers with zero documents; the other tools say that there is no index yet.
- A front matter attribute has the name of a built-in field, such as `title`: the built-in field is used, and the attribute stays reachable as `$.title`.
- An attribute, a value operator, a concept or a locator is unknown: the error names it and gives the valid ones, or the closest ones when there are many.
- A filter is empty: it is refused with a message that says to omit it.
- A filter matches nothing: the answer is an empty list with a total of zero, not an error.
- A document filter combines two positive operators on one attribute, such as a range: the same chunk must satisfy both.
- A cursor is used after the index, the filter or the order changed: it is refused with a message that says to start again.
- An attribute has several values inside one document while being a single value in each section: `list_documents` returns all of them.
- A scheme has a cycle, or a concept with two parents: the subtree is finite and each document is counted once.
- A document is much larger than one answer: `list_chunks` and `read_document` stay bounded and say how to continue.
- The source file is gone or newer than the index: `read_document` says so, as today.
- A database was written by an earlier release: reading tools work on it; `list_concepts` and `under` need a new indexing first, and say so instead of answering zero.

## Requirements *(mandatory)*

### Functional Requirements

#### Shared filters

- **FR-001**: `describe_attributes`, `list_values`, `count_documents`, `list_documents`, `list_chunks` and `search` MUST accept the same filters: an AND of attributes, with the operators available today.
- **FR-002**: Filters MUST accept the built-in fields `locator`, `title`, `position` and `indexed_at` beside the attributes of the documents. `title` is the heading of the section; the title of the document stays `document.title`.
- **FR-003**: Tools about documents MUST match whole documents: a document has the values of all its chunks, and each attribute of the filter may be matched by a different chunk.
- **FR-004**: On documents, `ne`, `nin` and `exists: false` MUST match only when no chunk of the document has the value. `ne` and `nin` MUST NOT match a document where no chunk has the attribute, as today for chunks.
- **FR-005**: `search` and `list_chunks` MUST match chunks, and MUST return only chunks that satisfy the filter, on every page and in every order.
- **FR-006**: The operator `under` MUST match a concept and all its narrower concepts, at any depth.
- **FR-007**: An identifier returned by a tool (locator, chunk id, attribute name, value, concept id) MUST be accepted as is by every tool that takes one of the same kind.
- **FR-008**: An invalid filter MUST be refused with a message that names the error and the valid alternatives.

#### Describe

- **FR-009**: The manifest MUST accept an optional title and an optional description of the knowledge base.
- **FR-010**: The server instructions MUST carry the title and the description, so that an agent can choose between servers before any call.
- **FR-011**: `describe_database` MUST return the identity, coverage, freshness and configuration listed in User Story 1, and the state of the indexing job and of the clustering. Its size MUST NOT grow with the number of documents.
- **FR-012**: `describe_attributes` MUST return one short entry per attribute without names, and the detail listed in User Story 3 with 1 to 10 names.
- **FR-013**: `describe_documents` MUST return the attributes, the size and the outline of 1 to 20 documents, without their text.

#### List and count

- **FR-014**: `count_documents` MUST return the number of matching documents and the number of chunks they hold.
- **FR-015**: `list_documents` MUST return the locator, title, number of chunks and indexing time of each matching document, with the values of the requested attributes, ordered by locator, title or indexing time.
- **FR-016**: `list_chunks` MUST return the text, title and identifiers of each matching chunk, in reading order by default or by indexing time.
- **FR-017**: `list_values` MUST return each value of an attribute with its number of documents and of chunks, the most frequent first, and MUST accept a prefix.
- **FR-018**: `list_concepts` MUST return a branch of the scheme from a root at any level, with the label, the level, the parents, the number of documents of the concept alone and of its subtree, and the validation findings of the scheme.
- **FR-019**: `list_documents`, `list_chunks` and `list_values` MUST return the number of items returned, the total and a cursor when more remain. Following the cursor MUST return every item once.
- **FR-020**: A cursor MUST be refused when the index, the filter or the order changed.

#### Read, search and refresh

- **FR-021**: `read_document` MUST keep the behaviour of the current `get`: references by locator, slug, fragment or chunk id, line numbers, bounded size, continuation, and the signals for a missing or newer source file.
- **FR-022**: `search` MUST rank as today and MUST keep its `context` format, a numbered text block with a citation instruction. Its hits, and the chunks of `list_chunks`, MUST carry metadata only for the attributes that the caller names.
- **FR-023**: `index` MUST keep its behaviour: background job, cancellation, one job at a time, present only when a folder is served.
- **FR-024**: The indexing time MUST be recorded and returned in UTC, so that it compares with the times of the indexing job.
- **FR-025**: While a job is running, every tool that reads the index MUST say that its answer may be incomplete.

#### Surface

- **FR-026**: The tools `report`, `schema`, `stat`, `find`, `get`, `count`, `documents` and `vocabulary` MUST be removed, without aliases. `cluster` and `clusters` MUST keep their names, parameters and results in this increment; only their descriptions change, to name the new tools.
- **FR-027**: Every tool MUST return structured content, and MUST declare whether it only reads. Only `index` and `cluster` write.
- **FR-028**: The surface MUST NOT include a tool that runs SQL. The command line and the SQL views MUST stay unchanged.
- **FR-029**: The upgrade reference MUST map each removed tool, with its parameters, to its replacement. The guides and skills that name a removed tool MUST be updated.

### Key Entities *(include if feature involves data)*

- **Knowledge base**: what one server exposes: a title, a description, a content and a configuration.
- **Document**: one source file or injected text, identified by its locator. It has the values of all its chunks.
- **Chunk**: one passage of a document, with a position, a section title and attributes.
- **Attribute**: a named property of documents or of sections, with a type, a shape and values.
- **Value**: one value of an attribute, with the numbers of documents and chunks that have it.
- **Concept**: an entry of the SKOS scheme, with a label, parents and narrower concepts.
- **Filter**: the selection of documents or chunks, shared by the tools.
- **Cursor**: the position in a list, valid for one filter, one order and one state of the index.

## Success Criteria *(mandatory)*

### Measurable Outcomes

Sizes are in tokens, estimated as characters divided by four. The reference corpus is the one of the spike: 213 documents, 4,866 chunks.

- **SC-001**: An agent connected to two knowledge bases picks the right one for each of ten questions, without calling a tool of the other.
- **SC-002**: Learning what a knowledge base contains takes one call and less than 1,000 tokens, for 200 or for 10,000 documents. The current report takes 3,909 tokens for 213.
- **SC-003**: "How many documents are about X?" takes one call and less than 50 tokens. The best current way takes 1,318.
- **SC-004**: Reading a whole document costs at most half of the current 11,089 tokens for the same 21 chunks.
- **SC-005**: Following cursors to the end returns exactly the matching items, for every list, order and filter of the test suite.
- **SC-006**: For every concept of the test scheme, the number of documents listed equals the number returned by a filter with the same id.
- **SC-007**: The definitions of the eleven tools of this increment take at most 3,000 tokens.
- **SC-008**: On the tasks of the spike that this increment covers, an agent succeeds at least as often as with the current tools, with fewer tokens in total.

## Assumptions

- The surface is for agents. The command line and the Python API keep their current names and behaviour; the shared filter improvements may benefit them, without changing their results.
- Removing the tool names without a transition is accepted: clients discover the tools when they connect.
- `cluster` and `clusters` stay until the second increment replaces them, so that no release leaves MCP users without clustering. The clustering method does not change here.
- Writing topics, concepts or sidematter from MCP belongs to the second increment.
- The indexing time is the time of the last write of a chunk, not of the edit of the file. A first indexing gives the same time to every document. Times written by an earlier release have no time zone and are only corrected when the document is indexed again.
- A knowledge base without a scheme, without topics or without a manifest is a normal case.
- The title and the description are written by the owner of the knowledge base, and are trusted as the rest of the manifest.
- `read_document` stays distinct from `list_chunks`: chunks lose links, code fences and formatting, so only the source is suitable for quotes.
- The paging defect of `find` is already fixed (d580b61); FR-005 and FR-019 keep it from returning.
