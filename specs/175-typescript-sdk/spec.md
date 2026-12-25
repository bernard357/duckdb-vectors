# Feature Specification: Read-only TypeScript SDK

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-25

**Status**: Draft

**Input**: GitHub issue [#175](https://github.com/bernard357/duckdb-vectors/issues/175): a TypeScript SDK that opens a knowledge base built by `duckdb-vectors`, searches it, filters, and reads documents, in a web page or in a desktop application. It implements the [decision](../173-typescript-sdk/research.md#decision-2026-12-25) of #173.

**Ticket**: #175 (synced 2026-12-25)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Search a knowledge base from a web page (Priority: P1)

The developer of an agent that runs in a web page wants it to answer from specialized knowledge. The page has no Python and no server to call. The developer gives the SDK the address of a knowledge base, and the agent gets the same passages as with the Python package.

**Why this priority**: it is the reason of the SDK. Without the same answers as Python, the quality measured there means nothing here.

**Independent Test**: open the databases of the conformance set in a page, ask their questions, and compare each answer with the one that Python recorded.

**Acceptance Scenarios**:

1. **Given** a knowledge base served with the page, **When** the application asks a question, **Then** it gets the passages of the Python package in the same order, each with its text, title, metadata, score and a reference to cite.
2. **Given** a question in another language than the documents, **When** the application asks it, **Then** the passages are those of the Python package.
3. **Given** a site whose security policy allows only its own origin, **When** the application opens the knowledge base and searches, **Then** it works, and nothing is requested elsewhere.
4. **Given** a search that is running, **When** the user types or scrolls, **Then** the page answers without a visible pause.
5. **Given** a knowledge base where nothing matches the exact words, **When** the application asks a question, **Then** it still gets the closest passages by meaning.

---

### User Story 2 - Read around a passage (Priority: P1)

A passage is often too short to answer. The agent takes the reference of a hit, and reads the document from there.

**Why this priority**: an agent that cannot read more than a passage answers with half of the facts.

**Independent Test**: replay the readings of the conformance set, one of them on a document longer than the default limit.

**Acceptance Scenarios**:

1. **Given** the reference of a hit, **When** the application reads it, **Then** it gets the text of the document from that passage on, with line numbers.
2. **Given** a document longer than the limit, **When** the application reads it, **Then** the text is cut, the answer says why, and gives the line where to go on.
3. **Given** an open knowledge base, **When** the application lists the documents, **Then** it gets each of them once, with a reference that `read` accepts.

---

### User Story 3 - Know why something failed (Priority: P1)

A database is built elsewhere, at another time, by another release. The developer needs to know which files cannot be used and what to do, and the agent needs to know how to correct a call.

**Why this priority**: a file that is misread gives wrong answers that look right.

**Independent Test**: open each file that the conformance set marks as refused, send each wrong filter, and compare the kind of error.

**Acceptance Scenarios**:

1. **Given** a database built with another model, by an older or a newer release, with an outdated keyword index, or with nothing in it, **When** the application opens it, **Then** it is refused, with a code that a program can test and a message that says what to do.
2. **Given** a wrong filter or an unknown reference, **When** the agent sends it, **Then** the message tells how to correct it, and the knowledge base stays usable.
3. **Given** a site that serves the engine in a wrong way, **When** the application opens a knowledge base, **Then** it gets an error within the time limit, and never waits for ever.
4. **Given** a download that failed, **When** the application opens the knowledge base again, **Then** it can succeed without reloading the page.

---

### User Story 4 - Narrow a search with filters (Priority: P2)

The agent limits a question to some documents: an audience, a kind, a date, a file, or a concept with everything under it.

**Why this priority**: search works without it, but it is what separates close subjects in a large knowledge base.

**Independent Test**: list the attributes of a database of the conformance set, replay its filtered questions, and compare both with Python.

**Acceptance Scenarios**:

1. **Given** documents with attributes, **When** the agent searches with a filter, **Then** every hit matches it, and the hits are those of the Python package.
2. **Given** an attribute and a built-in field with the same name, such as `title`, **When** the agent filters on `title`, **Then** the built-in field is used, and `$.title` reaches the attribute.
3. **Given** a SKOS scheme, **When** the agent filters under a concept, **Then** it gets the passages of the concept and of the narrower ones.
4. **Given** an open knowledge base, **When** the agent asks for its attributes, **Then** it gets the name and the types of each, and every name works in a filter as it is given.
5. **Given** a filter on `audiance` where the attribute is `audience`, **When** the agent searches, **Then** it gets an error with the valid names, and not an empty list.

---

### User Story 5 - Prepare the files of a site (Priority: P2)

The developer has a database built by Python, and has to publish it with everything that the page needs. One command gathers the files in a folder, ready to be served.

**Why this priority**: the SDK does not start if one file is missing or served in a wrong way, and the files are many.

**Independent Test**: run the command on a database, serve the folder with a plain static server, and search from a page.

**Acceptance Scenarios**:

1. **Given** a database and its model, **When** the developer runs the command, **Then** a folder holds all that the page needs, and a static server is enough to serve it.
2. **Given** a host that refuses large files, **When** the developer prepares the site, **Then** no file of the model is above the size that the developer gives, and the command names every other file that is.
3. **Given** a host that does not answer partial requests, **When** the developer chooses the other layout, **Then** the search gives the same answers.
4. **Given** a database that the SDK would refuse, **When** the developer runs the command, **Then** it fails with the same error, before anything is published.
5. **Given** a prepared folder, **When** the developer looks at it, **Then** it holds the licences of the parts made by others.

---

### User Story 6 - Ship a library in a desktop application (Priority: P3)

The developer of a desktop application packages the engine, the model and a database, and replaces the database when a new one is built.

**Why this priority**: it reuses the first stories, and its data set is small today.

**Independent Test**: package an application with a knowledge base, cut the network, then search, replace the database, and search again.

**Acceptance Scenarios**:

1. **Given** a packaged application without network, **When** the user asks a question, **Then** it is answered, with no Python on the machine.
2. **Given** the bytes of a database that the application read itself, **When** it opens them, **Then** the answers are the same as from an address.
3. **Given** an open knowledge base, **When** the application closes it and opens a newer file, **Then** the answers come from the new file.

---

### User Story 7 - Use several knowledge bases, or another model (Priority: P3)

An agent has several specialized knowledge bases, or one that was built with a model that the SDK does not run.

**Why this priority**: one knowledge base with the default model covers the first consumers.

**Independent Test**: open two knowledge bases in one page and measure its memory; then open a file built with another model, with an embedder given by the application.

**Acceptance Scenarios**:

1. **Given** two knowledge bases built with the same model, **When** both are open, **Then** each one answers from its own documents, and the parts that they have in common are loaded once.
2. **Given** two open knowledge bases, **When** one is closed, **Then** the other one still answers.
3. **Given** a file built with another model and an embedder for that model, **When** the application opens the file with it, **Then** the search works.

### Edge Cases

- The question is empty, or has only words and signs that the model does not know: the answer is the one of the Python package, not an error.
- The question is very long: it is cut as Python cuts it.
- Two passages have almost the same score: they may come in the opposite order to Python, and in no other case.
- A filter is empty: it is refused with a message that says to omit it.
- A filter on a known attribute matches nothing: the answer is an empty list, not an error.
- The documents have no attribute at all: the list has the built-in fields only.
- A document has one line longer than the limit of a reading: the line is cut, at the end of a character.
- A knowledge base is closed while a search is running: the search ends with an error, not with silence.
- A call is made after `close`: it is refused with its own code.
- The file has no schema version, since it was built up to v261223: it is accepted if its tables are current.
- Two questions are asked at the same time: each one gets its own answer.

## Requirements *(mandatory)*

### Functional Requirements

#### Open

- **FR-001**: The SDK MUST open a database built by the Python package, from an address or from its bytes, and MUST never change it.
- **FR-002**: The SDK MUST refuse, before any search, a database that is empty, of an older or a newer schema, of another model or vector width, or whose keyword index is outdated.
- **FR-003**: The SDK MUST accept a database without a schema version when its tables are current.
- **FR-004**: The SDK MUST fail with an error when it cannot start within a time limit, which the application can set.
- **FR-005**: The SDK MUST let the application open a knowledge base again after a failure, without a reload.
- **FR-006**: The SDK MUST share what several open knowledge bases have in common, and closing one MUST NOT affect the others.
- **FR-007**: The SDK MUST accept an embedder given by the application, and MUST refuse it when it is not the model that built the file.

#### Search

- **FR-008**: The SDK MUST return the passages of the Python package for the same question, filter and number of results, in the same order except for near ties.
- **FR-009**: Each hit MUST have its text, title, locator, position, metadata, score, both ranks, and the reference that `read` accepts.
- **FR-010**: The application MUST be able to set the number of results, 20 by default, and to rank by meaning only.
- **FR-011**: The SDK MUST accept the filter operators of the Python package on attributes and on the built-in fields `title`, `locator`, `position` and `indexed_at`, and `under` on concepts.
- **FR-012**: The SDK MUST refuse a filter that the MCP tools refuse. An attribute that no document has is refused, with the valid names in the message.
- **FR-013**: The SDK MUST list the attributes that a filter accepts, each with its name, its types, and whether it holds a list, built-in fields included.

#### Read

- **FR-014**: The SDK MUST read a document by locator, slug, fragment or chunk id, starting at the passage or at the line asked, with the text and the line numbers of the Python package.
- **FR-015**: A reading MUST stop at 64 KB by default and at 1 MB at most, or at the number of lines asked, and MUST say why it stopped and where to go on.
- **FR-016**: The SDK MUST list every document once, with its locator and its slug.

#### Errors

- **FR-017**: Every error of the SDK MUST have a code that a program can test, and a message that says what to do.
- **FR-018**: The codes MUST tell apart a file to build again, a release to upgrade, a call to correct, a start that failed, and a closed knowledge base.

#### Page

- **FR-019**: The SDK MUST request nothing outside the addresses that the application gives.
- **FR-020**: The SDK MUST work under a policy that allows only the origin of the site and the execution of WebAssembly.
- **FR-021**: The SDK MUST run the search and the embedding outside the thread of the page.

#### Site

- **FR-022**: A command MUST gather in one folder what a page needs: engine, worker, model, database, and the licences of the parts made by others.
- **FR-023**: The command MUST offer a layout for hosts that answer partial requests, and one for those that do not, with a limit on the size of the files of the model. It MUST name any other file above that limit: the engine, 34 MB, cannot be cut.
- **FR-024**: The command MUST refuse a database that the SDK would refuse.

#### Compatibility and release

- **FR-025**: A change in Python that moves an answer of the conformance set MUST fail the verification gate until the SDK follows.
- **FR-026**: The gate MUST need no download of a model. A replay with the real model MUST pass before a release.
- **FR-027**: The SDK MUST be published as a package with its types, in the version of the Python release of the same tag.
- **FR-028**: The documentation MUST explain how to install, prepare a site and handle errors, give the limits, and warn that any visitor can download the whole knowledge base.

### Key Entities

- **Knowledge base**: an open database, with its model; it is searched, read, listed and closed.
- **Hit**: a passage that answers a question, with its score, its ranks and its reference.
- **Reference**: what an agent cites and reads again: a locator, a slug, a fragment such as `backups-md#3`, or a chunk id.
- **Filter**: conditions on the attributes of the documents or on built-in fields.
- **Conformance set**: databases built by Python with what Python answers on them, and files and filters to refuse.
- **Site folder**: the files that a page needs, ready for a static host.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All the questions, readings and refusals of the conformance set give the result of Python, in current Chrome, Firefox and Safari, near ties excepted.
- **SC-002**: The vector of a question has a cosine of at least 0.9999 with the one of Python, on every question of the set.
- **SC-003**: The first load is at most 60 MB compressed, knowledge base excluded, then at most 1 MB per question.
- **SC-004**: 95% of the questions are answered in 500 ms or less on 10,000 chunks, once the knowledge base is open, on the reference computer of #173.
- **SC-005**: No request leaves the site during a complete session.
- **SC-006**: The page is never blocked for more than 50 ms by the SDK.
- **SC-007**: Opening a second knowledge base with the same model adds less than half of the memory that the first one took, the databases excluded.
- **SC-008**: A developer who has a database gets a first answer in a page in 15 minutes or less, with the documentation alone.
- **SC-009**: The conformance replay adds 30 seconds or less to the verification gate.

## Assumptions

- The first consumers are an agent in a web page and a desktop application whose window is a web page. A program without a page, such as a server, is not supported in the first version; the tests may run there.
- The advised sizes are 10,000 chunks for a page and 100,000 for a desktop application. They are advice, not a limit that the SDK enforces.
- The SDK runs static models, such as the default one. The others need an embedder of the application.
- Out of scope: indexing, chunking, annotation, evaluation, clustering, a command line for search and an MCP server; the groups of a draft (`cluster_group`); custom ranking in SQL; the suggestions of close names in error messages.
- Any visitor of a public site can download its knowledge base. Access control belongs to the host.
- Two passages are near ties when their distances to the question differ by less than 0.000001.
- The contract in Python is in place: schema version, storage version, long document and newer schema in the conformance set (`bac5134`).
- Publishing needs an account on npm, which the owner of the project provides.
- The names of functions and options in this document come from the [sketch](../173-typescript-sdk/interface.ts). The plan can refine them. The function that lists the attributes is not in the sketch.
- An unknown attribute is refused as in the MCP tools, while `VectorStore.query` in Python finds nothing. The conformance set has one question that expects the second behaviour: it has to follow the first one.
