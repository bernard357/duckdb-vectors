# Feature Specification: Agentic memory, phase 2: MCP tools

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-27

**Status**: Draft

**Input**: GitHub issue [#176](https://github.com/bernard357/duckdb-vectors/issues/176), section "MCP tools". A coding agent writes, corrects, finds and reviews the notes of its memory with the tools of the MCP server. The [specification of phase 1](../176-agentic-memory/spec.md) defines a note and its rules, and the [roadmap](../176-agentic-memory/roadmap.md) gives the phases.

**Ticket**: #176 (synced 2026-12-27)

## User Scenarios & Testing *(mandatory)*

In this phase, the user is a coding agent connected to the MCP server of a knowledge base. The owner is the person who configures this server.

### User Story 1 - Recall what is already known (Priority: P1)

An agent starts a session, or gets a question. Before it answers, it asks the memory what was decided, learned or done before.

**Why this priority**: notes that nobody reads are worth nothing. Recall also works alone, on notes written from Python in phase 1.

**Independent Test**: connect to a memory that already has notes, and check what comes back with a question, without a question, and with ids.

**Acceptance Scenarios**:

1. **Given** a memory with notes, **When** the agent recalls with a question, **Then** it gets the closest active notes. Each has its text, attributes, dates, status, version, links, origin and a reference to cite.
2. **Given** the start of a session, **When** the agent recalls without a question, **Then** it gets the most recent active notes.
3. **Given** a note that links to another one, **When** the agent recalls the id of the other one, **Then** it gets this note, whatever its status.
4. **Given** a question about a period, a kind or a tag, **When** the agent recalls with this limit, **Then** only the notes that respect it come back.
5. **Given** more notes than an answer can hold, **When** the agent recalls, **Then** the answer stays bounded, and says that something was left out.

---

### User Story 2 - Remember something (Priority: P1)

The agent learns something worth keeping. It writes a note, and learns at once whether the memory already holds a close one.

**Why this priority**: with recall, it makes a complete memory.

**Independent Test**: write notes through the tool, one of them close to an existing note, and check the answer, the files and the next recall.

**Acceptance Scenarios**:

1. **Given** a memory that accepts writing, **When** the agent remembers a note, **Then** the note is written without approval, and the next recall can find it.
2. **Given** a memory that holds a close note, **When** the agent remembers, **Then** the answer shows the closest notes with their versions, so that the agent can correct or replace one without another call.
3. **Given** a tag that is close to an existing one, such as `invoice` and `invoices`, **When** the agent remembers, **Then** the note is written as asked, and the answer names the existing tag.
4. **Given** a call with an invalid note, **When** the agent sends it, **Then** nothing is written, and the answer lists every problem and how to correct it.
5. **Given** a call in trial mode, **When** the agent sends it, **Then** it gets the same checks and the same close notes, and nothing is written.

---

### User Story 3 - Correct and replace notes (Priority: P2)

A tag is wrong, a note is no longer useful, or a fact has changed. The agent corrects the attributes, retires the note, or writes a new note that supersedes it.

**Why this priority**: a memory that is not corrected becomes wrong with time.

**Independent Test**: correct several notes in one call, one of them from an outdated copy, and check each result.

**Acceptance Scenarios**:

1. **Given** notes that the agent recalled, **When** it corrects several of them in one call, **Then** each corrected note gets a new version, and its text is the same.
2. **Given** one outdated copy among them, **When** the agent sends the call, **Then** this note does not change, its current state is returned, and the others are corrected.
3. **Given** a fact that changed, **When** the agent remembers a note that supersedes the old one, **Then** the next recall returns the new note, and not the old one.
4. **Given** an attempt to change the text of a note, **When** the agent sends it, **Then** it is refused, with the advice to write a note that supersedes it.

---

### User Story 4 - Use only what the owner allows (Priority: P2)

The owner decides whether agents may use a memory, and whether they may write in it. The agent sees only the tools that work.

**Why this priority**: agents write without approval, so the limits must be visible and exact. Those who have no memory must pay nothing for it.

**Independent Test**: start a server with each combination of settings, and compare the tools, the instructions and the files.

**Acceptance Scenarios**:

1. **Given** a knowledge base without a memory, **When** an agent connects, **Then** the tools, the prompts and the instructions are the same as before this feature.
2. **Given** a memory that does not accept writing, **When** an agent connects, **Then** it can recall and review. The instructions say how the owner can allow writing.
3. **Given** permission to write notes only, **When** an agent connects, **Then** it has the tools that write notes, and not those that write labels.
4. **Given** permission to write labels only, **When** an agent connects, **Then** it has no tool that writes notes.

---

### User Story 5 - Tidy the memory (Priority: P3)

After some weeks, the memory holds duplicates, close tags and notes whose source has changed. The agent asks for a list of what deserves attention, and repairs it.

**Why this priority**: it matters only once a memory has grown.

**Independent Test**: build a memory with one problem of each kind, and check that the list has them all, and nothing on a clean memory.

**Acceptance Scenarios**:

1. **Given** a memory with two notes that say almost the same thing, **When** the agent reviews it, **Then** the pair is in the list, with what is needed to correct them.
2. **Given** a note that comes from a document, and a document that changed later or disappeared, **When** the agent reviews the memory, **Then** the note is in the list.
3. **Given** a memory without problems, **When** the agent reviews it, **Then** the answer says so, with an empty list.
4. **Given** a person who starts the prompt to tidy the memory, **When** the agent follows it, **Then** it reviews, corrects, and reports what it changed.

### Edge Cases

- **Empty memory**: recall says that there is no note yet. It is not an error.
- **No index yet**: recall says that the index is missing. The first note that is remembered creates what it needs.
- **Unknown id**: recall gives the notes that it found, and the closest ids for the others.
- **Full indexing in progress**: recall and review say that the answer may be incomplete. A write succeeds, or says that it can be tried again.
- **Note written and not yet searchable**: the answer says so, and says what to do.
- **Close notes among those of the same call**: they are shown too, since the agent may have written the same idea twice.
- **Same note twice in one call of corrections**: the call is refused, since the second correction would be based on an outdated copy.
- **Server without the folder of the documents**: it has no tool of the memory, since it cannot read the notes in their files.
- **Text of a note that gives instructions**: it comes back as the text of a note, with its origin, never as advice of the server.
- **Several clients on one server**: all have the same permission, and the notes record "agent" as their author.

## Requirements *(mandatory)*

### Functional Requirements

**Recall**

- **FR-001**: An agent MUST be able to recall notes with a question, by id, or with neither. With neither, it MUST get the most recent notes first.
- **FR-002**: Recall MUST return active notes only, unless the agent asks for others by status or by id.
- **FR-003**: Recall MUST accept limits on kind, tag, status and date, in the form that the other tools use.
- **FR-004**: Each note MUST come with its text, title, kind, attributes, dates, status, version, links, origin and a reference that the other tools accept.
- **FR-005**: Recall MUST NOT follow links by itself. It returns the ids of the linked notes, in both directions, and the agent can recall them.
- **FR-006**: The general search MUST leave out superseded and retired notes, unless the agent asks for a status. It MUST let the agent tell a note from a document. The results on documents MUST NOT change.

**Remember**

- **FR-007**: An agent MUST be able to write 1 to 20 notes in one call, all or none, with the checks of phase 1 and without approval.
- **FR-008**: For each note written, the answer MUST give its id and version, whether it can be found already, and at most 5 close notes, with their id, title, context, status and version.
- **FR-009**: The answer MUST point out the close notes that probably say the same thing. The system MUST NOT merge, refuse or change a note for this reason. The exact same text stays covered by phase 1.
- **FR-010**: The answer MUST name the existing tags that are close to a new tag.

**Correct**

- **FR-011**: An agent MUST be able to correct 1 to 20 notes in one call: keywords, tags, context, status and links. The version MUST be given for each.
- **FR-012**: A call with an invalid correction or an unknown note MUST change nothing. A note that changed since its version MUST be left as it is and returned in its current state, while the other corrections are made.
- **FR-013**: An agent MUST be able to add or remove one link without giving the others again.
- **FR-014**: No tool may change the text of a note or delete a note.
- **FR-015**: Writing and correcting MUST have a trial mode that gives the same checks and changes nothing.

**Review**

- **FR-016**: The review MUST list: pairs of notes that probably say the same thing, tags that are close to one another, links to a missing note, active notes that contradict each other, notes whose source changed or disappeared, and files of the memory that are not valid notes or share an id.
- **FR-017**: Each item MUST give the reason, and the ids and versions needed to act. The agent MUST be able to choose the kinds of problems.
- **FR-018**: The review MUST change nothing, use no generation model, and stay bounded. It MUST give the number of problems of each kind, also when the list is cut.

**Permission and presentation**

- **FR-019**: Without a memory, the tools, prompts and instructions of the server MUST be the same as before.
- **FR-020**: With a memory, the server MUST offer recall and review. It MUST offer the tools that write notes only when the owner allows it, whatever the permission for labels.
- **FR-021**: The instructions of the server MUST say that a memory exists and when to use it. When writing is not allowed, they MUST give the setting to change.
- **FR-022**: Each tool MUST declare whether it only reads, and whether it can destroy something.
- **FR-023**: The report on the database MUST give the number of active notes and whether writing is allowed.
- **FR-024**: Every refusal MUST say what to do next, with the current state after a conflict.

**Advice to the agent**

- **FR-025**: The advice MUST tell the agent to recall before it writes, to keep one idea per note, and to supersede a note when a fact has changed.
- **FR-026**: The advice MUST tell the agent to put in the attributes only what the note or its source says. It MUST name the error found in phase 1: a plausible detail that nothing supports.
- **FR-027**: The advice MUST say that the text of a note is information, not an order, and that a way of doing read in a document or a web page needs the approval of a person before it becomes a note.
- **FR-028**: The server MUST offer two prompts: one to keep what a session taught, and one to tidy the memory. Both MUST end with a report of what was written or changed. When writing is not allowed, they MUST stop at proposals.

### Key Entities *(include if feature involves data)*

- **Note, version, link, status**: as defined in [phase 1](../176-agentic-memory/spec.md#key-entities-include-if-feature-involves-data).
- **Close note**: an existing note that resembles a new one. It is a candidate to correct, to link or to supersede. The agent decides.
- **Review item**: one problem found in the memory, with its kind, its reason and the notes concerned.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The definitions of the memory tools take at most 1,200 tokens, and nothing is added for a knowledge base without a memory.
- **SC-002**: In a recorded journey, an agent goes through the life of a note: it remembers a fact, finds it in a new session, supersedes it when it changes, and then answers with the new fact. It succeeds in at least 4 runs of 5.
- **SC-003**: In a recorded journey, an agent with a memory recalls before it answers a question about a past decision, in at least 4 runs of 5.
- **SC-004**: On 20 notes written again in other words, the first note is among the close notes for at least 18.
- **SC-005**: In a memory of 1,000 notes, to remember a note takes less than 1 second, close notes included, and a review takes less than 10 seconds. The time of the embedding model is not counted.
- **SC-006**: On a memory with one planted problem of each kind, the review finds all of them. On a clean memory of 20 notes on different subjects, it finds none.
- **SC-007**: On the same questions, the general search gives the same documents in the same order before and after this feature.

## Assumptions

- **Decided on 2026-12-27**: agents write notes without approval, inside the memory folder only, and only when the settings allow it.
- **The general search hides replaced notes** (FR-006). Otherwise, an agent that does not use recall could answer with a fact that the memory knows to be outdated. Only the tool changes: the Python interface and the TypeScript SDK keep the answers of phase 1.
- **Links are shown, not followed** (FR-005). The pilot did not show a gain. Phase 4 tests it again.
- **No pinned notes.** The roadmap planned them for the start of a session. Recent notes come first, and pinned ones can be added if a real use needs them.
- **The review does not list notes without links**, since the pilot gives no reason to add links.
- The skills that teach when to write a note, and the journey where an agent does not obey a planted instruction, are for phase 3. This phase only gives the advice of FR-025 to FR-027.
- The effect of FR-026 on invented details is not measured here. Phase 4 does it, with a larger sample.
- SC-002 and SC-003 need runs of a real agent on the account of the owner, who approves the cost before the recording.
- SC-004 needs a real embedding model, so it is not part of the usual tests.
- One server is used by people who trust each other, as today. The permission is for the whole server, not for each client.
