# Feature Specification: Write notes from TypeScript on Node

**Feature Branch**: `main` (no branch created for features)

**Created**: 2027-01-02

**Status**: Draft

**Input**: GitHub issue [#203](https://github.com/bernard357/duckdb-vectors/issues/203). A program on Node searches the documents, recalls the notes and writes new ones, in the files and the database of the Python package. The [specification of the memory](../176-agentic-memory/spec.md) defines a note and its rules.

**Ticket**: #203 (synced 2027-01-02)

## User Scenarios & Testing *(mandatory)*

The user is a program on Node, such as a plugin for Pi or OpenClaw (#196), which acts for an agent. The owner configures the knowledge base.

### User Story 1 - Read a knowledge base without Python (Priority: P1)

The program opens the knowledge base of a folder, and gives the agent the answers that the MCP server gives.

**Why this priority**: recall before each answer is the part of the plugins that does not depend on the model.

**Independent Test**: open a knowledge base that Python made, and compare each answer with the one of Python.

**Acceptance Scenarios**:

1. **Given** a knowledge base with documents and notes, **When** the program searches, lists passages, reads a document or recalls notes, **Then** it gets the answer of Python.
2. **Given** a note that another one supersedes, **When** the program searches, **Then** the old note is left out, unless a filter names the status.
3. **Given** a program that is between two calls, **When** Python writes to the same knowledge base, **Then** nothing holds it back.
4. **Given** a model that is not on the machine, **When** the program asks a question, **Then** it gets a clear refusal at once, and nothing is downloaded.

---

### User Story 2 - Remember something (Priority: P1)

The agent learns something worth keeping, and the program writes it.

**Why this priority**: with recall, it makes a complete memory.

**Independent Test**: write notes from Node, then recall, supersede and correct them from Python, and the other way around.

**Acceptance Scenarios**:

1. **Given** a memory that accepts writing, **When** the program remembers a note, **Then** Python recalls it, and its next indexing changes nothing.
2. **Given** an invalid note among several, **When** the program sends them, **Then** nothing is written, and every problem is listed.
3. **Given** a note that supersedes another, **When** it is written, **Then** the old one is marked as superseded, and the other lines of its file stay as they are.
4. **Given** an owner who did not allow writing, **When** the program remembers, **Then** nothing is written, and the answer names the setting.

---

### User Story 3 - Share the memory with other writers (Priority: P2)

Python and Node write in the same memory, sometimes at the same time. One of them may stop in the middle.

**Independent Test**: write from both at once, kill one of them, and count the notes.

**Acceptance Scenarios**:

1. **Given** two writers, **When** they write at the same time, **Then** every note is in the files and in the index.
2. **Given** a writer that is killed, **When** another one comes, **Then** it does not wait, and no half note is found.

---

### User Story 4 - Start and repair without Python (Priority: P3)

There is no database yet, or a person changed notes by hand.

**Independent Test**: remember in an empty folder; change, add and remove files of notes, and refresh.

**Acceptance Scenarios**:

1. **Given** a manifest and no database, **When** the program remembers, **Then** the database is created, and Python uses it as its own.
2. **Given** notes that a person changed, added or removed, **When** the program refreshes the notes, **Then** the index follows, and the passages of documents do not change.

### Edge Cases

- **Two calls at once in one process**: the files of each call are written in one step, and the lock between processes does not separate them. No queue is added (decision of 2 January 2027).
- **Model that is not static**: refused, with the models that work.
- **Layout of a person that cannot be edited safely**: refused, and nothing is written.
- **Keyword extension missing without a network**: the message names it and its folder.
- **Older Python without the new lock**: the two do not see each other. The documentation gives the first safe version.
- **Folder of notes that the rules of indexing ignore**: Python refuses to write there. Node checks `recursive` only, and the documentation says it.

## Requirements *(mandatory)*

### Functional Requirements

**Open**

- **FR-001**: The program MUST open a knowledge base from its manifest, with the same places, permission and environment variables as Python.
- **FR-002**: Between two calls, the program MUST NOT hold the database. A call MUST wait for another writer, up to the limit of the settings, then say who holds it.
- **FR-003**: The model MUST be read from the folder that Python uses. A missing model MUST be refused with what to do. A download MUST happen only when the program asks for it.
- **FR-004**: A missing keyword extension MUST give a message with its name and its folder.
- **FR-005**: The web SDK MUST NOT contain, nor install, what Node needs.

**Read**

- **FR-006**: `describe_database`, `search`, `list_chunks`, `read_document` and `recall` MUST take the arguments and give the answers of the MCP tools.
- **FR-007**: `search` MUST leave out superseded and retired notes, unless a filter names the status, in a web page too. For this, indexing MUST record where the notes are.

**Write**

- **FR-008**: `remember` MUST take the arguments and give the answers of the MCP tool, close notes and close tags included.
- **FR-009**: The checks of a note, its id, its links, its duplicates and its version MUST be those of Python.
- **FR-010**: All the files of a call MUST be written, or none, the sidematter before the note. A note that could not be indexed MUST be kept and said so.
- **FR-011**: The change of a sidematter file MUST leave the rest of it as it is, or be refused. Values MUST be read as Python reads them.
- **FR-012**: The rows of a note MUST be those that Python would write, so that its next indexing changes nothing.
- **FR-013**: Writing MUST be refused without the permission of the owner.

**Share**

- **FR-014**: Writers of both languages MUST take the same lock. Python MUST also take the former one.
- **FR-015**: The lock of a writer that was killed MUST be free at once, and no half note MUST be indexed.

**Start and repair**

- **FR-016**: The first note MUST create a missing database, with the tables that Python creates. A test MUST compare them.
- **FR-017**: The program MUST be able to refresh the index of the notes alone.

## Success Criteria *(mandatory)*

- **SC-001**: On the conformance set, the two languages give the same answers, and the same files for the same notes.
- **SC-002**: 20 notes written at the same time by two processes of each language are all found.
- **SC-003**: A note is written in less than 1 second, without the time to load the model.
- **SC-004**: The size of the web SDK does not change by more than 1%.

## Assumptions

- **Download of the model** (decided here): never by itself, since an agent should not wait for 500 MB without a word. The refusal names the function that downloads it.
- **Older versions of Python** (decided here): Python takes both locks from the release that holds this change. Before it, do not write from both at once.
- `correct_notes` and the review of the memory stay in Python.
- Passages of documents, vocabularies and groups are read, never written.
