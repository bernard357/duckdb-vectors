# Feature Specification: Agentic memory, phase 1: notes with attributes

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-27

**Status**: Draft

**Input**: GitHub issue [#176](https://github.com/bernard357/duckdb-vectors/issues/176): a memory that an agent writes and searches, kept as Markdown notes in the knowledge base. This specification covers phase 1 of the [roadmap](roadmap.md): the notes, their files, their revisions, the permission to write, and the indexing of one note at a time. The [pilot](roadmap.md#pilot-results) decided the order: attributes first, links stored but not followed, no evolution by default.

**Ticket**: #176 (synced 2026-12-27)

## User Scenarios & Testing *(mandatory)*

In this phase, the user is the developer who gives a memory to an agent, from an application. The tools for coding agents come in phase 2, on the same rules.

### User Story 1 - Keep a note and find it again (Priority: P1)

During its work, an agent learns something worth keeping: a decision, a fact, a way to do something. It writes a note with keywords, tags and a one-sentence context. Later, a question asked in other words finds the note.

**Why this priority**: it is the memory itself. The pilot shows that the attributes are what makes a note easier to find.

**Independent Test**: write notes in an empty memory, then ask questions that use only words of their attributes, and check that the notes come back.

**Acceptance Scenarios**:

1. **Given** a memory that accepts writing, **When** the agent writes a note, **Then** it gets the id of the note, and the next search can return it.
2. **Given** a note whose context has a word that its text does not have, **When** a question uses this word, **Then** the note is found.
3. **Given** a note that was found, **When** the agent reads the result, **Then** it gets the text, the attributes, the dates, the status, the revision and a reference to cite.
4. **Given** notes and documents in the same knowledge base, **When** the agent searches, **Then** it can limit the search to notes, to one kind of note, to a tag or to a period.
5. **Given** a note without context, with too many keywords or with too long a text, **When** the agent writes it, **Then** it is refused, with a message that says what to correct, and nothing is written.

---

### User Story 2 - Let the agent write without approval, inside limits (Priority: P1)

The owner of the knowledge base wants the agent to write notes all day without a question for each one. The owner also wants to be sure that nothing else can be changed this way.

**Why this priority**: writing without approval is acceptable only if its limits hold from the first version.

**Independent Test**: try to write with each combination of settings, and with ids and titles that aim outside the folder, then compare the files before and after.

**Acceptance Scenarios**:

1. **Given** a knowledge base where no memory is configured, or where writing is not allowed, **When** the agent writes a note, **Then** it is refused, with the setting to change, and no file changes.
2. **Given** a memory that accepts writing, **When** the agent writes a note, **Then** no approval is asked, and files change only in the memory folder.
3. **Given** a title, an id or a link of folder that leads outside the memory folder, **When** the agent writes, **Then** it is refused.
4. **Given** permission to write notes only, **When** the agent tries to label a document or to change the vocabulary, **Then** it is refused as today.

---

### User Story 3 - Correct a note without losing what happened (Priority: P2)

A tag was wrong, or a fact has changed. The agent corrects the attributes of a note, or writes a new note that supersedes the old one. The text of a note never changes.

**Why this priority**: a memory that cannot be corrected becomes wrong with time. It comes after writing and finding, which give value alone.

**Independent Test**: correct a note from two copies of the same revision, then supersede it, and check the files and a search limited to active notes.

**Acceptance Scenarios**:

1. **Given** a note at revision 1, **When** the agent corrects its tags, **Then** the note is at revision 2, its text is identical, and the search uses the new tags.
2. **Given** two agents that read the same revision, **When** both correct the note, **Then** the first one succeeds, and the second one is refused and gets the current state.
3. **Given** a fact that changed, **When** the agent writes a note that supersedes the old one, **Then** the old note is marked as superseded, both notes can be read, and a search limited to active notes returns only the new one.
4. **Given** a note that is no longer useful, **When** the agent retires it, **Then** it leaves the active notes and its file remains.
5. **Given** an attempt to change the text, the id or the dates of a note, **When** the agent sends it, **Then** it is refused, with the advice to write a new note.

---

### User Story 4 - Read, correct and rebuild the memory as files (Priority: P2)

A person opens the memory folder, reads the notes, corrects one in an editor, and reviews the changes with git. If the database is lost, the notes are not.

**Why this priority**: people trust a memory that they can read and correct. It also makes the database disposable, as for documents.

**Independent Test**: delete the database, index the folder again, and compare the answers. Then correct a note by hand and index again.

**Acceptance Scenarios**:

1. **Given** a memory with notes, **When** the database is deleted and the folder is indexed again, **Then** the same questions give the same notes, with the same attributes.
2. **Given** a person who corrected the attributes of a note in its file, **When** the folder is indexed, **Then** the search uses the correction, and an agent that holds the previous copy is refused.
3. **Given** a file of the memory folder that is not a valid note, **When** the folder is indexed, **Then** a warning names the file and the reason, and the other notes are indexed.

---

### User Story 5 - Write while the knowledge base is being indexed (Priority: P2)

Notes arrive at any time, also when a full indexing runs or when two applications share the folder.

**Why this priority**: a note that disappears without a message destroys the trust in the memory.

**Independent Test**: write notes during a full indexing, and from two processes at once, then count the notes in the folder and in the search.

**Acceptance Scenarios**:

1. **Given** a full indexing that runs, **When** the agent writes a note, **Then** the note can still be found when the indexing ends.
2. **Given** two processes that write different notes at the same time, **When** both have finished, **Then** all the notes are in the folder and can be found.
3. **Given** a note that was written but could not be indexed, **When** the agent gets the answer, **Then** it says that the note is kept and not yet searchable, and the next indexing finds it.

### Edge Cases

- **Same text twice**: when an active note has exactly the same text, no second note is written, and the answer gives the id of the first one.
- **Same title on the same day**: the two notes get different ids.
- **Title without a usable letter**, such as an emoji: the id still is valid and unique.
- **Tags in other forms**: `Billing Policy` and `billing-policy` are the same tag.
- **Link to an unknown note**: the write is refused, with the closest ids.
- **Loop of replacement**: a note cannot supersede itself, nor a note that supersedes it.
- **Superseding a note that is already superseded**: accepted, and the older note keeps both successors.
- **Interrupted write**: after a crash, a note is complete or absent, never half written.
- **Note moved in the folder by a person**: its id and the links to it remain valid.
- **Same id in two files**: a warning names both files, and writing on this id is refused until a person corrects it.
- **Text that looks like front matter or like a heading**: it stays part of the text of the note, and changes neither its attributes nor its division.
- **Text that gives instructions to the agent**: it is kept as text. The origin of the note tells where it comes from.

## Requirements *(mandatory)*

### Functional Requirements

**Form of a note**

- **FR-001**: A note MUST hold one text of 1 to 300 words, and of 2,400 characters at most for the languages without spaces, a title, a kind, keywords, tags, a context, an id and a date of creation. It MUST give one passage in the search.
- **FR-002**: The kind MUST be `episodic` (an event), `semantic` (a fact) or `procedural` (a way to do something).
- **FR-003**: A note MUST have 3 to 7 keywords, 1 to 5 tags and a context of one sentence, given by the agent. The system MUST NOT write or complete them.
- **FR-004**: Tags MUST be kept in one form: lower case, with hyphens. Dates MUST be in UTC, in one form.
- **FR-005**: A note MAY tell when the fact was observed, if it differs from the date of writing, and where it comes from: documents, or a session.
- **FR-006**: The system MUST give each note an id that is unique in the memory, readable, and that never changes.
- **FR-007**: A note that breaks a rule MUST be refused as a whole, with every problem and how to correct it, and nothing written.

**Writing**

- **FR-008**: Writing MUST be off by default. The owner allows it in the settings of the knowledge base, with a permission separate from the one for labels.
- **FR-009**: When writing is allowed, the system MUST NOT ask for the approval of each note.
- **FR-010**: Writing notes MUST change no document, setting or vocabulary, and no file outside the memory folder except the database and the work files of the system. This holds also when a title, an id or a symbolic link leads elsewhere.
- **FR-011**: Writing several notes in one call MUST be all or nothing.
- **FR-012**: A trial mode MUST check a call and show what it would write, without writing.
- **FR-013**: An active note with exactly the same text MUST NOT be written twice.

**Correcting**

- **FR-014**: The text, title, kind, id, dates and origin of a note MUST NOT change after it is written.
- **FR-015**: Keywords, tags, context, status and links MAY be corrected. Each correction MUST increase the revision, and record when it was made and by whom: an agent or a person.
- **FR-016**: A correction MUST give the revision that it is based on. If the note has changed since, it MUST be refused, and the current state returned.
- **FR-017**: The status MUST be `active`, `superseded` or `retired`. The system MUST NOT delete a note.
- **FR-018**: A note MAY link to others, with the type `related`, `supports`, `refines`, `contradicts` or `supersedes`. A target MUST exist.
- **FR-019**: A link `supersedes`, given in a new note or in a correction, MUST mark its target as superseded, in the same operation.

**Files**

- **FR-020**: Each note MUST be a file that a person can read. What is written once and what can be corrected MUST be in separate files.
- **FR-021**: The files MUST be enough to rebuild the search, with the same notes, attributes, links and revisions.
- **FR-022**: Changes made by a person in the files MUST be used at the next indexing. A correction made by an agent on an older copy MUST be refused, even if the person did not change the revision number.
- **FR-023**: A write that is interrupted MUST NOT leave a note half written.
- **FR-024**: The system MUST NOT commit to git. It MUST warn the owner when a memory that accepts writing is not under version control.

**Searching**

- **FR-025**: A note MUST be searchable as soon as its writing succeeds, without indexing the other documents.
- **FR-026**: Keywords, tags and context MUST count in the search of notes, without another setting.
- **FR-027**: Search MUST be able to filter notes by kind, tag, status, date and link. It MUST NOT follow links by itself.
- **FR-028**: As long as it has no note, a knowledge base with a memory MUST give the same answers as before.
- **FR-029**: The TypeScript SDK MUST find, filter and read notes like Python does. It MUST NOT write them.
- **FR-030**: A full indexing that runs at the same time, or another process that writes, MUST NOT lose a note or a correction.
- **FR-031**: If a note is written and cannot be indexed, the answer MUST say it, and the next indexing MUST include the note.
- **FR-032**: A file of the memory folder that is not a valid note MUST be reported with its reason, and MUST NOT stop the indexing.

### Key Entities *(include if feature involves data)*

- **Memory**: a folder of the knowledge base that holds notes, with its own permission to write.
- **Note**: one idea. One part records what happened and is written once: text, title, kind, id, dates, origin. The other part records what is understood and can be corrected: attributes, status, links, revision.
- **Attributes**: the keywords, tags and context of a note. They make it easier to find.
- **Link**: a relation of one type, from a note to another. It is written on the first one only.
- **Revision**: the number of a state of a note. It detects two corrections made from the same copy.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a memory of 1,000 notes, a new note is written and can be found in less than 0.5 second, without the time of the embedding model.
- **SC-002**: After the loss of the database, 100% of the notes come back, and a fixed set of 20 questions gives the same notes in the same order.
- **SC-003**: With two processes that write 100 notes each while a full indexing runs, the 200 notes are in the folder and in the search.
- **SC-004**: When two agents correct the same revision, exactly one succeeds, in 100 trials of 100.
- **SC-005**: In the tests of the limits, no file changes outside the memory folder, except the database and the work files.
- **SC-006**: On the data of the pilot, notes written by the feature find at least the share of evidence that the pilot found with attributes: 0.687 within 500 tokens.
- **SC-007**: On a random sample of 60 notes written by a model, at most 5% of the contexts say something that the notes shown to the model do not support. A person reads the refused ones. If the limit is not held, the advice given to agents is corrected before phase 2.

## Assumptions

- **Decided on 2026-12-27**: agents write notes without approval, inside the memory folder only, and only when the settings allow it.
- The tools for coding agents, the review of the memory and the advice on what deserves a note are for phases 2 and 3. Following links, rewriting neighbours and writing attributes with a model are not part of this phase.
- One knowledge base has at most one memory. A private memory is another knowledge base.
- The advised use is one machine and a few agents, as for the rest of the package. Folders shared over a network are not covered.
- The memory holds a few thousand notes. Phase 1 is checked with 1,000.
- Notes are as private as their folder. The system does not detect secrets: the skills of phase 3 tell agents not to write them.
- The permission stops the calls of this feature. It cannot stop an agent that can edit files by other means.
- SC-006 needs the data of the pilot, whose licence excludes commercial use. The data stays outside the repository, and this check is not part of the usual tests.
- SC-007 needs paid calls to a model. The owner approves the cost before the run.
- The exact-word ranking used by the pilot is a setting of a whole knowledge base. The plan has to reconcile FR-026 and FR-028 when the knowledge base also holds documents.
