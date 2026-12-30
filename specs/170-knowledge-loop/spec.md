# Feature Specification: Knowledge loop over MCP

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-23

**Status**: Draft. FR-001, FR-003, FR-027 and FR-028 are [replaced](../189-explore-corpus/spec.md#replaced-requirements)

**Input**: GitHub issue [#170](https://github.com/bernard357/duckdb-vectors/issues/170), second increment: from groups to labels, vocabulary and sidematter, so that an agent turns what clustering finds into lasting knowledge. The first increment, the [data surface](../170-mcp-data-surface/spec.md), is a prerequisite.

**Ticket**: #170 (synced 2026-12-23)

## User Scenarios & Testing *(mandatory)*

A person asks an agent: "find the recurring subjects in my documentation and organise them". The server groups and writes, the agent names the groups, and the person approves the labels. Groups are a phase of exploration; the labels are the result.

### User Story 1 - Group documents or sections into a named draft (Priority: P1)

An agent splits the knowledge base, or a part of it, into groups of a useful size. Today one call covers the whole archive, with a distance that the agent has to guess, and puts 210 of 213 documents of the reference corpus in one group. The agent asks for a kind of grouping and, if it wants, a number of groups. The result is saved under a name.

**Why this priority**: every other step starts from groups that make sense, and it is useful alone, as a map of the archive.

**Independent Test**: index a corpus with known families and known recurring subjects, group it by `categories` then by `facets`, and compare the groups with the known answer.

**Acceptance Scenarios**:

1. **Given** documents of several known families, **When** the agent asks for `categories`, **Then** each document is in one group at most, and the families are in distinct groups.
2. **Given** a subject treated in one section of many documents, **When** the agent asks for `facets`, **Then** a group gathers these sections across the documents.
3. **Given** several versions of the same document, **When** the agent asks for `revisions`, **Then** the versions are in one group, and documents that only share a theme are not.
4. **Given** a filter, **When** the agent groups, **Then** only the matching documents are grouped, and the drafts saved under other names are unchanged.
5. **Given** a requested number of groups, **When** the agent groups, **Then** it gets at most this number, and the answer says how many documents or sections are in no group.
6. **Given** a request for a preview, **When** the agent groups, **Then** it gets the same groups and nothing is saved.
7. **Given** the same index and the same request, **When** the agent groups twice, **Then** the groups and their identifiers are the same.

---

### User Story 2 - Understand a group well enough to name it (Priority: P1)

An agent reads, for each group, the evidence that is needed to propose a name: frequent headings, central passages, distinctive terms, members, and the topics and concepts that the members already have.

**Why this priority**: a group without evidence gets a vague name, and reading every member costs too much.

**Independent Test**: save a draft with known groups, describe it, and check each piece of evidence against the documents.

**Acceptance Scenarios**:

1. **Given** a saved draft, **When** the agent describes it, **Then** each group has its size, frequent headings, central passages, distinctive terms, and existing labels with their share of the members.
2. **Given** a draft with many groups, **When** the agent describes it, **Then** the answer stays bounded and says what it left out, and the agent can ask for chosen groups.
3. **Given** a group, **When** the agent selects its members with the listing, counting or search tools, **Then** it gets exactly these members.
4. **Given** a draft made before the last change of the index, **When** the agent describes it, **Then** it is marked as outdated and can still be read.
5. **Given** several drafts, **When** the agent asks which ones exist, **Then** it gets their names, kinds, dates and states.

---

### User Story 3 - Assign approved labels to documents (Priority: P1)

The person approved a label for a group. The agent writes it to the members, except those that the person excluded. The label is kept next to the documents, and survives the next indexing and the next automatic annotation.

**Why this priority**: it is what makes the work last. Without it the groups disappear at the next change.

**Independent Test**: on a writable knowledge base, assign an existing topic to a group and an existing concept to chosen sections, index again, run the automatic annotation, and select the documents by these labels.

**Acceptance Scenarios**:

1. **Given** a group of documents and an approved topic, **When** the agent assigns it and the index is refreshed, **Then** a filter on this topic returns the members.
2. **Given** a group of sections and an approved concept, **When** the agent assigns it and the index is refreshed, **Then** only these sections carry the concept, beside those that they had.
3. **Given** excluded members, **When** the agent assigns the label, **Then** the excluded members do not get it.
4. **Given** assigned labels, **When** the automatic annotation runs, or checks that it is up to date, **Then** the labels are unchanged and nothing is reported about them.
5. **Given** a request for a preview, **When** the agent assigns a label, **Then** it gets the list of files that would change, and no file changes.
6. **Given** a label that is not in the vocabulary, **When** the agent assigns it, **Then** the request is refused, no file changes, and the answer names the closest labels.
7. **Given** an assigned label, **When** the agent removes it from the same targets, **Then** the documents lose it, and keep the labels that people or the automatic annotation gave them.

---

### User Story 4 - Extend the vocabulary (Priority: P2)

No existing label fits a group. The agent proposes a new topic, a new concept with its place in the hierarchy, or another name for an existing one. After approval, it adds them to the vocabulary, which is checked before anything is written.

**Why this priority**: a knowledge base that already has a vocabulary can use story 3 without it.

**Independent Test**: add a topic, a concept and an alias to a vocabulary with comments; check the result, the kept comments, and that wrong changes are refused.

**Acceptance Scenarios**:

1. **Given** an approved concept with a parent, **When** the agent adds it, **Then** it appears under its parent in `list_concepts`, after the refresh of the index.
2. **Given** a vocabulary with comments and an order of its own, **When** the agent adds entries, **Then** every existing line is unchanged.
3. **Given** a change that breaks a rule of the vocabulary, such as a name already used, an unknown parent, a cycle or too many topics, **When** the agent submits it, **Then** the whole request is refused with the reasons, and no file changes.
4. **Given** a knowledge base without a vocabulary, **When** the agent adds a first topic or concept, **Then** the vocabulary is created.
5. **Given** a request for a preview, **When** the agent submits changes, **Then** it gets the result of the checks and the text to be added, and no file changes.

---

### User Story 5 - Keep control of what agents write (Priority: P1)

The owner of a knowledge base decides whether agents may write next to the documents. Today no MCP tool does, and this stays the default.

**Why this priority**: stories 3 and 4 cannot be released without it.

**Independent Test**: serve the same folder with and without the permission, and with a read-only database; try each writing tool, with paths outside the folder too.

**Acceptance Scenarios**:

1. **Given** a manifest that does not mention the permission, **When** an agent connects, **Then** the tools that write files are absent, and grouping still works.
2. **Given** the permission, **When** an agent connects, **Then** the tools that write files are present and declare that they write.
3. **Given** the permission, **When** a request targets a document outside the served folder, or a document that is not a file, **Then** it is refused and nothing is written.
4. **Given** a failure in the middle of an assignment, **When** the agent reads the answer, **Then** it knows which files changed and which did not, and no file is half written.
5. **Given** a file edited by a person since the preview, **When** the agent assigns a label, **Then** the edit is kept.

---

### User Story 6 - Follow a guided recipe (Priority: P2)

A person starts "organise this knowledge base" from their client. The agent follows the whole loop, and stops to ask for approval before it writes labels or vocabulary.

**Why this priority**: the tools work without it, but the order of the steps and the moment of approval are not obvious.

**Independent Test**: run the recipe with an agent on a public corpus, with a person who approves, renames, merges and drops groups.

**Acceptance Scenarios**:

1. **Given** a connected client, **When** the person lists the prompts of the server, **Then** the recipe is there, with an optional subject to limit its scope.
2. **Given** the recipe, **When** the agent has described the groups, **Then** it proposes for each one an existing label, another name, a new entry, or no label, and waits for the answer of the person.
3. **Given** a server without the permission to write, **When** the recipe runs, **Then** it ends with the proposals and says how the owner can allow the next steps.

### Edge Cases

- The knowledge base is empty, has one document, or is being indexed for the first time.
- The filter matches fewer documents than the number of groups requested.
- The knowledge base is larger than what can be grouped in a reasonable time: the answer gives the limit, and suggests a filter.
- Every document looks the same, or none looks like another: one group, or no group at all, is a valid answer.
- A draft name is used again: the new draft replaces the old one, and the answer says so.
- A member of a draft was removed or renamed, or a section was renamed, since the draft was made: it is skipped and reported.
- A document has the label already, from a person or from the automatic annotation: it is not written twice.
- A label was assigned, then removed or renamed in the vocabulary by hand: the check of the vocabulary reports it.
- The sidematter of a document cannot be read, or the folder cannot be written: the file is left as it is and reported.
- An indexing job runs during an assignment, or two agents write at the same time.
- The optional support for concepts is not installed: topics work, and the answer about concepts says what to install.
- A PDF document: labels go to its pages, as in the current sidematter.

## Requirements *(mandatory)*

### Functional Requirements

**Groups**

- **FR-001**: Agents MUST be able to group documents by `revisions` or `categories`, and sections, or pages of a PDF, by `facets`.
- **FR-002**: Agents MUST be able to limit a grouping with the filters of the data surface, and to ask for a number of groups.
- **FR-003**: `categories` MUST NOT chain unrelated documents through intermediate ones, and `facets` MUST group what recurs across documents rather than the sections of one document.
- **FR-004**: Grouping MUST be repeatable: the same index and the same request give the same groups and identifiers.
- **FR-005**: The system MUST save each grouping as a draft with a name, a kind, its request and its date, without changing the other drafts, the text of the chunks or their attributes.
- **FR-006**: Drafts MUST survive an indexing, and MUST be marked as outdated when the text of their scope changed, or when documents entered or left it. A new label alone does not make a draft outdated.
- **FR-007**: The system MUST refuse a grouping above its size limit, before computing, with the limit and the size found.
- **FR-008**: Agents MUST be able to list the drafts, and to delete one by name.

**Evidence**

- **FR-009**: The system MUST describe each group with its size, frequent headings, central passages, distinctive terms, and the topics and concepts of its members with their shares.
- **FR-010**: Descriptions MUST be bounded, and MUST say what they leave out.
- **FR-011**: The members of a group MUST be selectable in the filters of the data surface, for documents and for passages.

**Labels**

- **FR-012**: Agents MUST be able to assign a topic or a concept of the vocabulary to a group or to chosen documents and sections, with exclusions, and to remove an assigned label.
- **FR-013**: Assigned labels MUST be kept in the sidematter, apart from the labels written by people and by the automatic annotation. None of the three may erase another.
- **FR-014**: After an indexing, filters, counts and lists MUST treat an assigned label as any other topic or concept.
- **FR-015**: The system MUST refuse a label that is not in the vocabulary, and name the closest ones.
- **FR-016**: The same assignment done twice MUST leave the files unchanged the second time.
- **FR-031**: For a group of sections, an assignment MUST give the label by default to the quarter of the sections that fit it best, by their closeness to the centre of the group and to the name and description of the label. It MUST say how many sections it leaves out, and accept another share. Taking a label away MUST apply to the whole group. Added on 2026-12-23, after a [trial](quickstart.md#trial).
- **FR-032**: The preview of such an assignment MUST show sections taken at regular intervals, from the best to the weakest that would get the label, so that a person sees more than the best ones.
- **FR-033**: For groups of sections, the recipe MUST lead the agent to read the sections, to propose those that fit, and to label these sections only. It MUST keep the default selection of the best sections for groups that are too large to read. Added on 2026-12-23, after a [second trial](quickstart.md#second-trial).

**Vocabulary**

- **FR-017**: Agents MUST be able to add topics, concepts with a parent, and other names for both.
- **FR-018**: Additions MUST leave every existing line of the vocabulary unchanged, except the list of other names of a topic that receives one. Renaming, moving and deleting entries stay with people.
- **FR-019**: The system MUST check the vocabulary that results from the additions before writing, with the rules of the existing checks, and write all of them or none.

**Control**

- **FR-020**: Writing files MUST be off by default, and allowed by one setting of the manifest. The tools that write files MUST be absent when it is off.
- **FR-021**: Every tool that writes MUST offer a preview that changes nothing, and MUST report what it changed.
- **FR-022**: The system MUST write only sidematter and vocabulary files of the served folder, never a document itself.
- **FR-023**: No file may be left half written, and an edit made by a person MUST NOT be lost.
- **FR-024**: Every tool MUST declare whether it writes, and whether it can destroy something.
- **FR-025**: Answers MUST say that an indexing is needed for new labels to appear in filters, and MUST NOT start it.

**Recipe, compatibility and documentation**

- **FR-026**: The server MUST offer a prompt that guides the whole loop, with the approval of a person before any label or vocabulary is written.
- **FR-027**: `cluster_documents` and `describe_clusters` MUST replace the MCP tools `cluster` and `clusters`, without aliases.
- **FR-028**: The clustering command, its options, its results, the attributes that it writes and the `kb_*` views MUST keep working as they do.
- **FR-029**: The upgrade notes MUST map the two removed tools to their replacements, and the pages on clustering, tags, concepts and the manifest MUST describe the loop.
- **FR-030**: The skill that labels documents over MCP MUST follow the same loop and the same rules of approval. It is `duckdb-vectors` since #184, and was `annotate-duckdb-vectors` before.

### Key Entities

- **Draft**: a saved grouping, with a name, a kind, a scope, a date and a state, current or outdated.
- **Group**: a set of members of one draft, with a stable identifier and its evidence.
- **Member**: a document, a section, or a page of a PDF.
- **Label**: a topic or a concept of the vocabulary, given to documents or sections.
- **Topic**: an entry of a flat and short list. It suits the families of documents.
- **Concept**: an entry of the hierarchy of the scheme. It suits the subjects that recur across documents.
- **Vocabulary**: the topics and the concept scheme of a knowledge base, owned by people.
- **Assigned label**: a label written by this loop, distinct from those written by people or by the automatic annotation.
- **Recipe**: the prompt that guides an agent and a person through the loop.

## Success Criteria *(mandatory)*

### Measurable Outcomes

Sizes are in tokens, estimated as characters divided by four. The reference corpus is the one of the first increment: 213 documents, 4,866 chunks.

- **SC-001**: With `categories` on the reference corpus, no group holds more than a quarter of the documents, and at least half of the pairs of documents of a same group share a topic. Today one group holds 210 of 213 documents, and the share is 0.26.
- **SC-002**: With `facets` on the reference corpus, the median group covers at least 50 documents, and no document provides more than 10% of it.
- **SC-003**: SC-001 is also measured on a second corpus that contains PDF files, and with a second embedding model. The results are recorded, good or bad, before the release.
- **SC-004**: Grouping 1,000 documents takes less than 5 seconds.
- **SC-005**: Describing ten groups takes one call and at most 3,000 tokens.
- **SC-006**: After an assignment and an indexing, a filter on the label returns all the targets that got it and nothing else, for every case of the test suite.
- **SC-007**: After the automatic annotation has run three times, all the labels written by people and all the assigned labels are still there.
- **SC-008**: Without the permission, no request of the test suite changes a file of the served folder.
- **SC-009**: With the recipe, an agent and a person take a public corpus of at least 50 documents from no label to filters that work, without a command line. The person only approves, renames, merges or drops.
- **SC-010**: The definitions of all the MCP tools take at most 4,000 tokens, with the permission to write.
- **SC-011**: The ranking of the reference questions is the same before and after an assignment, when the manifest does not project labels into the text.
- **SC-012**: On a new random draw from the corpus of the trial, at least two thirds of the sections that get a label by default fit it. Without a selection, 37% did.

## Assumptions

- The person approves in the conversation with the agent. The server cannot check it: the setting of the manifest, the previews and the confirmation of the client are the protections.
- Grouping writes drafts in the database without the permission to write files, as clustering over MCP writes today. This is a decision of 2026-12-22.
- `revisions` gives a draft that can be read and used as a filter. How to write a lasting link between versions is left out: no reader of such a link exists yet. Decided on 2026-12-23.
- Topics suit `categories` and concepts suit `facets`, but both labels are accepted for both.
- The likeness of a group and a label is given as a hint at most. It found the right topic first for 8 groups out of 20.
- Agents add to the vocabulary and never rename or delete, since labels already written depend on the entries.
- Labels projected into the text change the embeddings, so they influence the next grouping. The documentation says so; correcting it is out of scope.
- The better method of grouping is for MCP. Changing the default of the clustering command is a separate decision.
- SQL stays out of the MCP surface.
- Documents that are not files, such as texts added by a program, can be grouped but not labelled.
