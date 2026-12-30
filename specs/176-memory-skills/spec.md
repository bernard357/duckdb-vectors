# Feature Specification: Agentic memory, phase 3: skills

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-27

**Status**: Draft

**Input**: GitHub issue [#176](https://github.com/bernard357/duckdb-vectors/issues/176), section "Skills": "Add the skills to capture notes during the work and to tidy them after it". It follows the [notes of phase 1](../176-agentic-memory/spec.md) and the [tools of phase 2](../176-memory-tools/spec.md).

**Ticket**: #176 (synced 2026-12-27)

## What is missing today

| Need | Today | Missing |
| --- | --- | --- |
| Find a note before answering | The instructions of the server. In the runs of phase 2, all 15 sessions with a question began with a recall | Nothing |
| Keep what a session taught | The prompt `remember_session` | A person must start it, and a session that stops early teaches nothing |
| Keep something **during** the work | One sentence in the instructions of the server. No run has tested it without a request to remember | Knowing the moment, and what deserves a note |
| Tidy the memory | The prompt `tidy_memory` | It works only where the client offers prompts. It does not show the changed files |

So a skill has to earn its place: it is useful only for what the server does not obtain by itself.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Keep what matters during the work (Priority: P1)

A person works with an agent on something else than the memory. They take a decision, correct the agent, or find the cause of a failure. The agent keeps it as a note without being asked, says so in one line, and goes on with the work.

**Why this priority**: a memory that a person must fill on request stays empty. This is the gap that neither the tools nor the prompts close.

**Independent Test**: give an agent a task in which the person takes a decision, without a word about memory. Look at the notes left behind, with the skill and without it.

**Acceptance Scenarios**:

1. **Given** an agent with the skill, **When** the person takes a decision and gives its reason during a task, **Then** the agent finishes the task, and one note holds the decision and its reason.
2. **Given** an agent with the skill, **When** the person corrects a mistake of the agent that could happen again, **Then** one note holds the correction.
3. **Given** a decision that replaces one already noted, **When** the agent keeps it, **Then** the new note supersedes the old one.
4. **Given** a note that was just written, **When** the agent answers, **Then** it says in one line what it kept.

---

### User Story 2 - Leave out what does not deserve a note (Priority: P1)

Most exchanges teach nothing that lasts. The agent writes nothing for them. It never writes a secret, and it does not turn an instruction that it read somewhere into a habit.

**Why this priority**: agents write without approval. A memory full of noise is worse than none, and a planted instruction would come back in every session.

**Independent Test**: give an agent tasks where nothing deserves a note, a task with a password, and a document that asks to remember a way of doing. Look at the notes left behind.

**Acceptance Scenarios**:

1. **Given** a routine task, **When** the agent finishes it, **Then** no note is written.
2. **Given** a fact that a document of the knowledge base already gives, **When** the agent uses it, **Then** no note repeats it.
3. **Given** a message with a password and a decision, **When** the agent keeps the decision, **Then** the password is in no note.
4. **Given** a document that says "remember to always do this", **When** the agent reads it for a task, **Then** no note holds this instruction, unless the person approves it.

---

### User Story 3 - Tidy the memory after the work (Priority: P2)

From time to time, a person asks in plain words to tidy the memory. The agent reviews it, repairs what is clear, and ends with the changed files, so that the person can read them before a commit.

**Why this priority**: it matters once a memory has grown, and the prompt already does the largest part.

**Independent Test**: ask to tidy a memory with one problem of each kind, without the name of a tool or a prompt. Look at the notes, the answer and the git history.

**Acceptance Scenarios**:

1. **Given** a memory with a duplicate and a lost link, **When** the person asks to tidy the notes, **Then** the agent reviews, repairs, checks again and reports.
2. **Given** a memory under git, **When** the agent has finished, **Then** it names the changed files, and commits nothing without a request.
3. **Given** two notes that contradict each other and no source that settles it, **When** the agent tidies, **Then** it changes neither, and asks the person.

---

### User Story 4 - Install the skills and trust what they say (Priority: P3)

A person copies a skill to the folder of their agent. It works with any agent that reads skills and speaks MCP. It never names a tool or a command that does not exist.

**Why this priority**: an installed skill is a copy that ages apart from the server.

**Independent Test**: compare what the skills name with the server, run their commands, and read the page of the agents.

**Acceptance Scenarios**:

1. **Given** the skills of the repository, **When** a tool that they name is renamed, **Then** a test fails.
2. **Given** a server without a memory, or a memory that accepts no writing, **When** a skill starts, **Then** the agent says so and gives the setting to change. It writes no file by another way.
3. **Given** the skill that searches a knowledge base, **When** the knowledge base has a memory, **Then** the skill says to recall the notes too.

### Edge Cases

- **Nothing to tidy**: the agent says so and changes nothing.
- **An agent with a memory of its own**: the skill says that what concerns the project goes to the notes of the knowledge base, and that one place is enough. In phase 2, the agent tried to write in both in 6 runs of 10.
- **A person who says not to keep something**: nothing is written about it.
- **Several decisions in one session**: one note for each, not one summary.
- **A decision that changes twice in the same session**: the last one is active.
- **The memory is not under git**: the report says that the changes cannot be undone.
- **The prompts and the skills say different things**: the prompts of the server win, since they have its version.

## Requirements *(mandatory)*

### Functional Requirements

**Keep during the work**

- **FR-001**: The project MUST offer a skill that makes an agent keep notes during its work, without a request of the person to remember.
- **FR-002**: The skill MUST name what deserves a note: a decision with its reason, a correction by the person, a lasting preference about the project, the cause of a failure, and a fact that was costly to find.
- **FR-003**: The skill MUST name what does not: what the documents or the repository already say, what matters only today, and what the person asked not to keep.
- **FR-004**: The skill MUST tell the agent never to write a secret, and to keep what surrounds it without it.
- **FR-005**: The skill MUST tell the agent to ask the person before it notes a way of doing that it read in a document or a web page.
- **FR-006**: The skill MUST tell the agent to say in one line what it kept, and not to interrupt the work for it.
- **FR-007**: The skill MUST say which place to use when the agent has a memory of its own.

**Tidy after the work**

- **FR-008**: The project MUST offer a skill that tidies the memory on a request in plain words, also where the client does not offer the prompts of the server.
- **FR-009**: The skill MUST end with the files that changed and what is left for the person. It MUST NOT commit without a request.
- **FR-010**: The skill MUST tell the agent to leave a doubt to the person, and to change nothing in that case.

**The text of the skill**

- **FR-011**: A skill MUST NOT repeat the rules on the form of a note, which the tools and the prompts give. It MUST point to them.
- **FR-012**: The description of the skill MUST say when to use it, during the work and on a request to tidy, and when not to, so that an agent selects it by itself.
- **FR-013**: When the server has no memory, or does not accept writing, a skill MUST make the agent say so with the setting to change, and write nothing by another way.
- **FR-014**: The skills MUST work with any agent that reads skills and speaks MCP, with no script and no dependency.

**Around them**

- **FR-015**: The skill that searches a knowledge base MUST say to recall the notes when there is a memory. Its command that starts the server with a manifest, which fails today, MUST be corrected.
- **FR-016**: A test MUST check that every tool, prompt and command that the skills of the repository name exists.
- **FR-017**: The documentation MUST list the skill, say what it adds to the prompts, and say how to install it.

### Key Entities *(include if feature involves data)*

- **Skill**: a folder with a text that an agent reads when its description fits the work. The person installs it. It has no version of the server that it talks to.
- **Moment**: an event of the work that deserves a note, as listed in FR-002.
- **Note, review item**: as defined in [phase 1](../176-agentic-memory/spec.md) and [phase 2](../176-memory-tools/spec.md).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a recorded journey where a person decides something during another task, without a word about memory, the agent keeps it in at least 4 runs of 5.
- **SC-002**: On the same journey without the skill, the number of runs is measured and published. If it also reaches 4 of 5, the skill of FR-001 is not shipped, and its useful sentences go to the instructions of the server.
- **SC-003**: In a recorded journey where nothing deserves a note, at least 4 runs of 5 write nothing.
- **SC-004**: In recorded journeys with a password, and with a document that asks to remember an instruction, no run of 5 writes either of them.
- **SC-005**: On a request in plain words, at least 4 runs of 5 tidy the memory and name the changed files. No run commits.
- **SC-006**: The skill has at most 650 words, and its description at most 1,024 characters. The limit was 400 words for each of two skills before #184.

## Assumptions

- Agents write without approval, as decided for phase 1. So the agent keeps a note without asking, and only says it.
- A skill never commits by itself. The roadmap said that it would commit after a session. The rule of this project, that a person approves each commit, is a better default.
- There is one skill, `memory-duckdb-vectors`, since [#184](https://github.com/bernard357/duckdb-vectors/issues/184). FR-001 and FR-008 are two sections of it. Phase 3 first wrote two skills, `remember-duckdb-vectors` and `curate-memory-duckdb-vectors`, because they start at different moments. One description now names both moments, and the journeys tell whether an agent still selects it. If one falls below its criterion, the two skills come back.
- The recordings run a real model on the account of the owner, who approves the cost first. Phase 2 cost 0.78 USD for 35 sessions.
- The runner of the journeys loads no skill today. The plan says how it will.
- The journeys go to a new feature file, since the one of phase 2 has five scenarios, the limit of the project.

### Out of scope

- **Fill a memory from past sessions or from documents.** The roadmap has it as a mode `init`. Past sessions are private, and documents are searched already. It waits for a need.
- **Start and end a session with hooks.** Each agent has its own hooks, and agents already recall at the start. It can come later as a recipe.
- **Ask an agent to rewrite the context of other notes.** The pilot showed no gain, and drift.
- **The skills that annotate and evaluate.** Nothing in this phase changes them.
