# Feature Specification: Questions File Lifecycle

**Feature Branch**: `125-questions-file-lifecycle`

**Created**: 2026-12-12

**Status**: Draft

**Input**: User description: "Rework `.questions-and-answers.yaml` as a multi-document, lifecycle-driven file" (GitHub issue #125)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One question per record, no envelope (Priority: P1)

A knowledge manager opens `.questions-and-answers.yaml` and finds one question record per document, separated by `---`, with no metadata envelope. The file is the single source of truth for the questions of one knowledge base, and a record is set aside by commenting it out.

**Why this priority**: every other story reads or writes this file; if its shape is not simple and stable, nothing else can be trusted.

**Independent Test**: write a file with two question records, load it, and both questions are available in file order; comment one record out, and only the other remains.

**Acceptance Scenarios**:

1. **Given** a file with two question documents, **When** the questions are loaded, **Then** both are available in file order.
2. **Given** a question document commented out, **When** the file is loaded, **Then** that question is absent and the other documents are unchanged.
3. **Given** two documents with the same id, **When** the file is loaded, **Then** it is refused, naming the duplicate id.
4. **Given** an empty file or one holding only comments, **When** it is loaded, **Then** it is refused as holding no question.
5. **Given** a document that is not a mapping, **When** the file is loaded, **Then** it is refused, naming the 1-based document index.

---

### User Story 2 - The lifecycle commands (Priority: P1)

An operator creates questions from the knowledge base, enriches them by hand, reviews them, fixes typos and lints the result, using four commands: `generate-questions`, `review-questions`, `hash-questions` and `lint-questions`.

**Why this priority**: the file is only useful if it can move through its lifecycle without hand-computing derived values.

**Independent Test**: on a knowledge base with no question file, run `generate-questions`, edit a question by hand, run `review-questions`, fix a typo, run `hash-questions`, then `lint-questions`, and reach a clean file.

**Acceptance Scenarios**:

1. **Given** a knowledge base with no question file, **When** `generate-questions` runs, **Then** new question documents with initial evidence quotes are appended.
2. **Given** a file that already holds a question, **When** `generate-questions` runs again, **Then** no duplicate of that question is added.
3. **Given** manually edited questions, **When** `review-questions` runs, **Then** missing evidence, agent grades, ids and splits are filled and every existing value is kept.
4. **Given** a question whose text changed since the last review, **When** `review-questions` runs, **Then** its evidence is regenerated.
5. **Given** only typo fixes, **When** `hash-questions` runs, **Then** only the hash is updated and the evidence is kept.
6. **Given** a stale hash, **When** `hash-questions --check` runs, **Then** it exits non-zero and writes nothing.
7. **Given** a file with a stale quote, a duplicate id or a missing split, **When** `lint-questions` runs, **Then** each problem is reported and it exits 1.
8. **Given** any question command, **When** `--file` names another file, **Then** that file is read or written instead of the default.

---

### User Story 3 - Hybrid grading (Priority: P2)

An agent grades evidence first; a person reviews or grades later. Both grades are kept, and a run states which one it used.

**Why this priority**: the file is enriched over time by two very different graders, and losing either grade destroys review work.

**Independent Test**: grade one evidence with the agent, add a human grade by hand, then score with the default policy and with a forced channel, and check which grade is effective.

**Acceptance Scenarios**:

1. **Given** evidence with an agent grade only, **When** it is scored, **Then** the agent grade is effective.
2. **Given** evidence with both grades, **When** it is scored, **Then** the human grade is effective by default.
3. **Given** evidence with both grades, **When** the run is asked for the agent channel, **Then** the agent grade is effective.
4. **Given** a hand edit of the grades only, **When** `review-questions` runs, **Then** the evidence is not regenerated.

---

### User Story 4 - Existing files migrate (Priority: P2)

The existing single-document question files kept under `~/Public` are migrated once to the new layout, so every knowledge base keeps its questions, evidence and split after the change.

**Why this priority**: the format change is breaking; without a migration the live knowledge bases lose their evaluation sets.

**Independent Test**: migrate a copy of a legacy file with N questions, check that it has N documents, and run `lint-questions` on it.

**Acceptance Scenarios**:

1. **Given** a legacy file with N questions, **When** the migration runs, **Then** the result holds N question documents and `lint-questions` exits 0.
2. **Given** a legacy grade on each evidence, **When** the migration runs with a grading channel, **Then** every evidence carries that channel's grade.
3. **Given** an already migrated file, **When** the migration runs again, **Then** nothing changes.
4. **Given** a version 1 file whose evidence names chunk ids, **When** the migration runs, **Then** it is refused.

---

### User Story 5 - Evidence follows its question (Priority: P3)

When the text of a question or of one of its quotes changes, the review regenerates its evidence instead of keeping stale passages.

**Why this priority**: it protects scoring from silently stale evidence, but it depends on the review command of story 2.

**Independent Test**: change one word of a question, run `review-questions`, and check that the evidence was recreated.

**Acceptance Scenarios**:

1. **Given** a record whose question changed, **When** `review-questions` runs, **Then** the old evidence is dropped and new evidence is created.
2. **Given** a record whose hash matches, **When** `review-questions` runs, **Then** the evidence is kept.
3. **Given** a record with no hash, **When** `review-questions` runs, **Then** the hash is computed and the evidence is kept.

### Edge Cases

- A quote that no chunk matches is unreachable under a chunking: it is left out of the score and reported.
- A quote that left its page (or the whole knowledge base when no page is given) is stale: `lint-questions` fails.
- `review-questions` never drops evidence it cannot recreate: without a model it reports the stale hash and exits non-zero, leaving the file unchanged; `hash-questions` is the explicit override.
- A quote found on several pages without a page field forms one group of all matching chunks.
- A question with no evidence yet is reported by lint, not silently scored.
- An unknown grading channel or a grade outside 0 to 2 is refused.
- A legacy file with an envelope but no question migrates to an empty file, which is refused.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-119**: The questions of a knowledge base MUST live in one file, `.questions-and-answers.yaml`, at the root of its pages.
- **FR-120**: The file MUST be a multi-document YAML stream holding one question record per document, with no metadata envelope.
- **FR-121**: A question record MUST hold an id, the question text, a hash, an optional answer, a split, and its evidence; an evidence MUST hold an optional page, a quote and at least one grading channel.
- **FR-122**: A split MUST be `dev` or `test`; the software MUST assign it from the dev-share and seed prescription when missing and MUST NOT change an existing value.
- **FR-123**: An id MUST be unique in the file and MUST be generated and persisted when missing at split time.
- **FR-124**: The hash MUST cover the normalized question text and the normalized quote texts, and MUST NOT cover the answer, the split, the page or the grades.
- **FR-125**: `generate-questions` MUST append new question records with initial evidence quotes from the knowledge base, and MUST NOT duplicate a question already in the file, compared on normalized text.
- **FR-126**: `review-questions` MUST fill a missing hash, an empty evidence list, a missing agent grade, a missing id and a missing split, MUST NOT change an existing value, and MUST regenerate the evidence of a record whose hash no longer matches.
- **FR-127**: `hash-questions` MUST recompute only the hash, keeping evidence unchanged; `--check` MUST exit non-zero without writing when a hash is stale.
- **FR-128**: `lint-questions` MUST check every document, unique ids, id and split presence, hash alignment, quote presence in the knowledge base, valid grades and at least one golden quote per question; it MUST exit 1 on any error.
- **FR-129**: Every question command MUST accept `--file`, defaulting to `.questions-and-answers.yaml` at the root of the pages.
- **FR-130**: Grading MUST accept an agent channel and a human channel per evidence; the effective grade MUST be the human one when present, else the agent one; an option MUST force a channel.
- **FR-131**: A question MUST be set aside by commenting its document out, and every writer MUST preserve commented documents.
- **FR-132**: An evidence without a page MUST be resolved against the whole knowledge base, and all matching chunks MUST form one group.
- **FR-133**: Version 1 reference sets, whose evidence names chunk ids, MUST no longer be read; the commands that produce or consume them MUST be removed.
- **FR-134**: A one-off migration MUST convert existing single-document files to the new layout, keeping ids, splits, pages and quotes, mapping the legacy grade to a chosen channel, and computing the hash.
- **FR-135**: The runtime MUST read only the new layout.

### Key Entities

- **Question record**: one question of a knowledge base, with its id, text, hash, optional answer, split and evidence.
- **Evidence**: a quoted passage of a page, with an optional page and the grades given by each grading channel.
- **Grading channel**: who gave a grade, the agent or a human.
- **Knowledge base**: the pages folder, its manifest and its single SKOS vocabulary; the questions file belongs to one.
- **Hash**: the fingerprint of a question record's text and quotes, used to detect edits.
- **Digest**: the fingerprint of the whole question set, used to compare evaluation runs.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-007**: Every existing file under `~/Public` migrates and passes lint with its question count unchanged (617 for engineering-brain, 528 for HSVH-3.0.2).
- **SC-008**: A second run of any lifecycle command changes no byte of the file.
- **SC-009**: A typo fix followed by `hash-questions` keeps every evidence and grade.
- **SC-010**: A substantive question edit followed by `review-questions` regenerates that question's evidence.
- **SC-011**: One question file scores under two chunkings with the same questions.
- **SC-012**: An operator goes from no file to a lint-clean file with the four lifecycle commands only.

## Assumptions

- One knowledge base is one corpus, named by its pages folder; no corpus field is needed.
- The repository licence covers the questions, and git history carries provenance.
- The knowledge base keeps one SKOS vocabulary, `.skos.ttl`, in its pages folder.
- Existing version 2 files are the migration input; version 1 files are refused.
- A model is available for agent grading and quote suggestion; without one, review fills what it can and never drops evidence it cannot recreate.
- The default split prescription is a dev share of 0.3 with seed 0.
- The two identical copies of the HSVH file under `pot42/.../results/prompts/*/pages/` are either migrated like the live file or kept as run artifacts.
