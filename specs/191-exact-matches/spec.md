# Feature Specification: Exact matches with the existing tools

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-31

**Status**: Draft

**Input**: GitHub issue [#191](https://github.com/bernard357/duckdb-vectors/issues/191): find exact strings and regular expressions with the existing MCP tools, and lead agents to them for identifiers.

**Ticket**: #191 (synced 2026-12-31)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Find every use of an identifier (Priority: P1)

An agent that knows a name, a code or a phrase gets every passage that contains it, the exact number of documents, or a real zero.

**Why this priority**: it is the reason of the ticket. `search` ranks, and never says that something is missing.

**Independent Test**: index a folder, and compare the answer with the files that contain the string.

**Acceptance Scenarios**:

1. **Given** a string in three chunks of two documents, **When** the agent filters `text` with `contains`, **Then** `list_chunks` has a total of three, and `count_documents` answers two.
2. **Given** a string that no chunk has, **When** the agent counts, **Then** the answer is zero, without an error.
3. **Given** a filter on `text`, **When** the agent calls `search`, **Then** every passage of the answer contains the string.

---

### User Story 2 - Look for a pattern across a corpus (Priority: P1)

An agent writes a regular expression, alone or with other conditions, and knows what the engine accepts.

**Why this priority**: a wrong expression that gives no match, and no warning, leads the agent to a wrong conclusion.

**Independent Test**: try each expression of the ticket, and read the answer or the error.

**Acceptance Scenarios**:

1. **Given** an expression with alternatives, **When** the agent filters with `matches`, **Then** it gets the chunks that match one of them.
2. **Given** a lookahead or a backreference, **When** the agent calls a tool, **Then** the error names the refused part and an alternative.
3. **Given** an expression on `locator`, **When** the agent lists the documents, **Then** it gets the files whose name matches.

---

### User Story 3 - Read the uses without reading everything (Priority: P2)

An agent asks for short excerpts around each match, instead of whole passages.

**Why this priority**: it saves tokens, but the answer is already complete without it.

**Independent Test**: compare the size of both answers for one identifier.

**Acceptance Scenarios**:

1. **Given** a long chunk with one match, **When** the agent asks for excerpts, **Then** it gets the text around the match, and no whole text.
2. **Given** no condition on `text`, **When** the agent asks for excerpts, **Then** the error says what to add.

---

### User Story 4 - Choose the right tool (Priority: P1)

An agent uses an exact match for a name that it knows, and `search` for a question.

**Why this priority**: today the texts present `search` as the tool for identifiers.

**Independent Test**: read the instructions and the descriptions that a client receives.

**Acceptance Scenarios**:

1. **Given** the server instructions, **When** an agent reads them, **Then** it finds which call to make for an identifier, and what a zero means.

### Edge Cases

- An attribute of the documents named `text`: it is `$.text`, as for `title`.
- Quotes, backslashes and letters with accents in a string or an expression.
- An expression that matches nothing visible, such as `x*`: the chunks match, and have no excerpt.
- Matches that are close to each other: one excerpt holds them.
- A match across two chunks is not found.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The filters with built-in fields MUST have the field `text`, which is the text of the chunk. An attribute with this name is `$.text`.
- **FR-002**: The operator `matches` MUST take a regular expression of DuckDB, found anywhere in the value, on `text`, `locator`, `title` and the text attributes. `caseInsensitive` MUST work with it.
- **FR-003**: Every tool that takes `filters` MUST accept both. `count_documents` counts the documents with one matching chunk or more, and all the chunks that they hold.
- **FR-004**: An expression that DuckDB refuses MUST give an error with the refused part and an alternative, the same in Python and in TypeScript.
- **FR-005**: `list_chunks` MUST return excerpts instead of the text when `excerpts` is true: at most five for one chunk, with `excerpts_truncated` when some are left out. It MUST refuse this without a condition `contains`, `matches` or `prefix` on `text`.
- **FR-006**: The TypeScript SDK MUST answer the same filters as Python.
- **FR-007**: The server instructions, and the descriptions of `search` and `list_chunks`, MUST send an agent to a filter on `text` for an exact identifier, code or phrase.
- **FR-008**: The description of `filters` MUST state the limits of the expressions, and the definitions of the data tools MUST stay under 3,000 tokens.
- **FR-009**: No new field or table is stored in the database.

### Key Entities

- **Excerpt**: a part of the text of a chunk, with up to 80 characters on each side of a match. `…` marks a cut.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For 100 names of functions of this repository, a filter on `text` gives every chunk that contains the name.
- **SC-002**: A filter on `text` answers in less than one second on 100,000 chunks, through the tools.

## Assumptions

- The TypeScript SDK has no list of chunks, so it has no excerpts.
- The comparison of agents with the former tools and with `grep` is in [its results](agent-comparison-results-workbook.md).
