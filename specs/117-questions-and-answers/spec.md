# Feature Specification: Questions and answers that travel with the pages

**Feature Branch**: `117-questions-and-answers`

**Created**: 2026-12-08

**Status**: Draft

**Sources**: #117; builds on #110 (reference sets, FR-048 to FR-051, and campaigns); `documentation/evaluation-workbook.md`; `documentation/evaluate-retrieval-procedure.md`

**Input**: User description: "Each knowledge base keeps its verified questions in one file, `.questions-and-answers.yaml`, at the root of its pages folder, with evidence as short quoted passages with a grade instead of chunk ids, so one file scores any chunking of the same pages. The evaluation commands find the file without a flag; `validation.json` stays a build-time workshop only. First stores: HSVH-3.0.2 and engineering-brain."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One file scores any chunking (Priority: P1)

The knowledge manager compares two chunkings of the same pages. Today each chunking needs its own work folder, re-pooled and re-judged, because the golden passages are chunk ids. With `.questions-and-answers.yaml` at the root of the pages, every question carries its relevant passages as quotes from the pages, and a retrieved chunk is relevant when it matches a quote. The manager runs the evaluation under two manifests that differ only by their chunking, with no new pooling, judging or model call, and gets two comparable scores on the same questions.

**Why this priority**: It is the reason for the file: a fixed set of questions that outlives the chunking.

**Independent Test**: Put a version 2 file in a copy of `fixtures/tagged/`, run `evaluate-retrieval` under two chunkings, and check that both runs score the same questions without a `validation.json`.

**Acceptance Scenarios**:

1. **Given** a pages folder with `.questions-and-answers.yaml` and no work folder, **When** `evaluate-retrieval --split dev` runs, **Then** it scores the dev questions of the file and names the file in its result [FR-062, FR-067].
2. **Given** the same pages under two manifests with different chunkings, **When** `evaluate-retrieval` runs under each, **Then** both results carry the same file digest, and list the same question ids apart from the unreachable ones that each reports [FR-065, FR-067, FR-076].
3. **Given** a retrieved chunk that contains a quote, after case and whitespace are normalized, **When** it is scored, **Then** it counts with the grade of that quote [FR-065].
4. **Given** a retrieved chunk that is shorter than a quote and lies wholly inside it, **When** it is scored, **Then** it counts with the grade of that quote [FR-065].
5. **Given** a retrieved chunk that overlaps a quote only in part, or carries a matching text only in its projected tags or context, **When** it is scored, **Then** it does not count [FR-065, FR-066].
6. **Given** a pages folder with the file, **When** `evaluate-campaign` runs without `--reference-set`, **Then** the campaign uses the file and records its digest; with `--reference-set`, the given file wins [FR-067].

---

### User Story 2 - Existing judged questions become quotes (Priority: P1)

The knowledge manager already has judged questions: a version 1 reference set, or a work folder with `validation.json`, whose evidence is chunk ids. A one-off conversion script in `scripts/`, not a permanent command, reads the chunks of the chunking that the questions were judged on, trims each graded chunk to the sentences that carry the answer, and writes `.questions-and-answers.yaml` at the root of the pages, with no model call. A person can read every quote and edit it.

**Why this priority**: Without it, the 528 HSVH questions and the 617 engineering-brain questions, which cost a judge and a human audit, would have to be rebuilt.

**Independent Test**: Convert `fixtures/evaluation/tagged/reference-set.yaml` against `fixtures/tagged/`, and check that every golden chunk id became a quote found in its page.

**Acceptance Scenarios**:

1. **Given** a version 1 reference set and the manifest of the chunking it was judged on, **When** the conversion runs, **Then** `.questions-and-answers.yaml` is written at the root of the pages, with every valid question, its answer, stratum, source, split and validity, and one quote per golden passage [FR-063, FR-068].
2. **Given** a judged and split work folder, **When** the conversion runs from it, **Then** the result is the same as from the reference set that `export-reference-set` writes from that folder [FR-068].
3. **Given** a graded chunk, **When** it becomes a quote, **Then** the quote is the run of at most two consecutive sentences of the chunk that shares the most words with the reference answer, taken from the page text and not from projected tags or context [FR-069].
4. **Given** a graded chunk with no sentence sharing a word with the answer, **When** it becomes a quote, **Then** the first sentences of the chunk are kept and the quote is listed in the conversion summary for a person to review [FR-069, FR-070].
5. **Given** the same input twice, **When** the conversion runs, **Then** both files are identical, with the same digest [FR-071].
6. **Given** an existing `.questions-and-answers.yaml`, **When** the conversion runs without `--force`, **Then** the file is unchanged and the command says so [FR-072].

---

### User Story 3 - Edited pages show up as stale questions (Priority: P1)

Pages change after questions are judged. When a quote is no longer found in its page, the question it supports is reported as stale and left out of the score, instead of failing silently as a miss. The knowledge manager sees how many questions are stale, and which ones, before trusting a score.

**Why this priority**: The engineering-brain pages have changed since their questions were judged: 37 source pages are gone and 34 were edited. A score that counts those questions as misses would be wrong.

**Independent Test**: Edit one sentence of a page in a copy of `fixtures/tagged/`, run `evaluate-retrieval`, and check that the questions quoting that sentence are reported stale and excluded.

**Acceptance Scenarios**:

1. **Given** a question whose quotes are all found in their pages, **When** the file is loaded, **Then** the question is scored [FR-073].
2. **Given** a question with a golden quote that is not found in its page, or whose page is gone, **When** the file is loaded, **Then** the question is reported stale with the missing quote and left out of the score; the result records the number of stale questions [FR-073, FR-074].
3. **Given** a file and a pages folder, **When** `check-questions-and-answers` runs, **Then** it lists the stale questions and exits with status 1 if there are any, 0 otherwise, without scoring anything [FR-075].
4. **Given** a quote that no chunk of the current chunking can match, because a chunk boundary cuts through it, **When** the evaluation runs, **Then** the question is reported as unreachable for that chunking, with the quote, and left out of the score, like a stale question; the result records the number and ids of unreachable questions [FR-076].

---

### User Story 4 - HSVH and engineering-brain carry their questions (Priority: P2)

The two knowledge bases in use get their file: the HSVH-3.0.2 book in `~/Public/pot42/fixtures/knowledge/HSVH-3.0.2/`, converted from its reference set of 528 questions, and the engineering-brain documentation in `~/Public/engineering-brain/documentation/`, converted from the 617 questions of `tmp/kb/engineering-brain/validation.json`, judged on an earlier copy of the pages. The other data sets under `tmp/kb/` keep their work folders.

**Why this priority**: It delivers the files the user needs; the mechanism of stories 1 to 3 must exist first.

**Independent Test**: Run the conversion for each store, then the stale check, and read the counts.

**Acceptance Scenarios**:

1. **Given** the HSVH reference set and its chunking, **When** it is converted, **Then** all 528 questions are in the file and none is stale against the book pages [FR-077].
2. **Given** the engineering-brain work folder and the copy of the pages it was judged on, **When** it is converted and checked against the live documentation, **Then** the file holds the 617 questions and the check reports the stale ones, expected around 195 [FR-077, FR-075].
3. **Given** the HSVH file, **When** a campaign runs under two chunkings, **Then** the baseline of each chunking falls within the interval of the earlier score that used chunk ids for that chunking [FR-077].

---

### Edge Cases

- A version 1 file with chunk ids, given with `--reference-set` or found at the root, keeps working as today, by chunk id.
- A quote that appears several times in a page, or in several pages, matches any chunk that contains it; the evidence names its page, so a quote found only in another page does not make the question fresh.
- A quote across a heading or a list item: normalization collapses whitespace and line breaks, but not Markdown markup; the conversion takes quotes from the chunk text, which keeps the page text.
- A chunker that adds a heading or breadcrumb inside the chunk text: matching is a containment test, so the extra text in the chunk does not prevent a match.
- The pages folder has no `.questions-and-answers.yaml` and the work folder has a `validation.json`: the evaluation runs as today.
- Indexing a folder with the file: no chunk comes from it, as for `.topics.yaml` and `.skos.ttl`.
- Every question of a split is stale: the evaluation refuses to score an empty set and says why.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-062**: The questions and answers of a knowledge base MUST live in one file, `.questions-and-answers.yaml`, at the root of the pages folder of its manifest.
- **FR-063**: The file MUST be version 2 of the reference set: the fields of version 1, with each evidence item a `page`, a `quote` and a `grade` of 0, 1 or 2 in place of a chunk id. A quote graded 1 or more is golden.
- **FR-064**: The digest of a version 2 file MUST cover the pages, quotes and grades of the evidence, with the fields that version 1 covers, and MUST NOT depend on order, comments, licence or provenance. Loading MUST apply the checks of version 1 (FR-051 of #110) and MUST refuse an empty quote.
- **FR-065**: A retrieved chunk MUST match a quote when, after case folding and whitespace collapsing on both, the chunk text contains the whole quote, or the chunk text is shorter than the quote and is contained in it. A chunk that overlaps a quote only in part MUST NOT match.
- **FR-066**: Matching MUST use the text of the chunk as cut from the page, never the projected tags, context or prefix that an embedding or keyword index adds.
- **FR-067**: `evaluate-retrieval` and `evaluate-campaign` MUST use the file given with `--reference-set`, and by default `.questions-and-answers.yaml` at the root of the pages; only when that file is missing does `evaluate-retrieval` fall back to `validation.json` of the work folder, and MUST record which one they used, with its digest.
- **FR-068**: A conversion script, `scripts/convert_questions_and_answers.py`, MUST write a version 2 file from a version 1 reference set or from a judged and split work folder, resolving each chunk id with the chunking of a given manifest. A chunk id that does not resolve MUST stop the conversion with the question named.
- **FR-069**: Each golden chunk MUST become one quote: the run of at most two consecutive sentences of the chunk that shares the most words with the reference answer, or the first two sentences when none shares a word.
- **FR-070**: The conversion MUST print a summary: questions written, quotes written, quotes kept by fallback, and stale questions against the current pages.
- **FR-071**: The conversion MUST call no model and MUST be deterministic.
- **FR-072**: The conversion MUST NOT replace an existing `.questions-and-answers.yaml` without `--force`, and `--dry-run` MUST write nothing.
- **FR-073**: A question MUST be stale when any of its golden quotes is not found, after normalization, in the current text of its page, or when that page is gone.
- **FR-074**: The evaluation commands MUST leave stale questions out of every score and MUST record the number and ids of stale questions in their result.
- **FR-075**: `check-questions-and-answers` MUST list the stale questions of a file against the current pages, and exit with status 1 if any, 0 otherwise.
- **FR-076**: A question with a golden quote that no chunk of the current chunking can match MUST be reported as unreachable for that chunking and left out of every score; the result MUST record the number and ids of unreachable questions, so that two chunkings can be compared on the questions both can answer.
- **FR-077**: The HSVH-3.0.2 book and the engineering-brain documentation MUST each carry a `.questions-and-answers.yaml` at the root of their pages, produced by the conversion.
- **FR-078**: Indexing MUST NOT produce chunks from `.questions-and-answers.yaml`.
- **FR-079**: Version 1 files MUST remain readable and MUST score by chunk id as before.

### Key Entities

- **Questions-and-answers file**: the version 2 reference set of one knowledge base, at the root of its pages: corpus, licence, provenance, strata, split rule, questions and a digest.
- **Question**: id, text, reference answer, stratum, source page, `dev` or `test` split, validity, and its evidence.
- **Quoted evidence**: a page, a quote of one or two sentences from that page, and a grade of 0, 1 or 2.
- **Stale question**: a question with a golden quote no longer found in its page; it is reported and not scored.
- **Unreachable question**: a question with a golden quote that no chunk of the current chunking can match; it is reported for that chunking and not scored.

## Clarifications

### Session 2026-12-08

- Q: Is the conversion a permanent command? → A: No, a script in `scripts/`; the check command is named `check-questions-and-answers`; without `--reference-set`, `.questions-and-answers.yaml` is the default.
- Q: Is a question whose quote no chunk of the current chunking can match left out of the score, or counted as a miss? → A: Left out and reported as unreachable, like a stale question.
- **Work folder**: `validation.json`, pools, caches and audit sheets; needed to build or extend questions, not to evaluate.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Two chunkings of the same pages are scored on the same questions from one file, apart from the unreachable questions each reports, with zero pooling, judging or model calls between them.
- **SC-002**: All 528 HSVH questions convert, with no stale question against the book pages.
- **SC-003**: On HSVH, the baseline Pass@20 of each chunking scored from quotes falls within the 95% interval of its earlier score from chunk ids.
- **SC-004**: The engineering-brain file holds all 617 questions, and the stale check names each question whose page changed under its quote, so that no score counts a stale question.
- **SC-005**: A person reads any question with its answer and quotes in the file, without opening another file.
- **SC-006**: Converting the same input twice gives byte-identical files.

## Assumptions

- The pages under evaluation are Markdown, and chunkers keep the page text in the chunk text, adding at most headings or breadcrumbs; quotes therefore appear verbatim in chunks after normalization.
- The engineering-brain questions are converted against the copy of the pages they were judged on, `tmp/kb/engineering-brain/pages/`, and checked for staleness against `~/Public/engineering-brain/documentation/`. The estimate of about 195 stale questions counts only source pages; evidence on other pages may raise it.
- Grade-0 evidence is not written by the conversion, since it does not count in any score.
- The dev and test split of each question is carried over unchanged; the conversion never re-splits.
- The other data sets under `tmp/kb/` (anthropic, financebench, legalbench, skos-engineering) are out of scope and keep their work folders.
- Building new questions (`generate-questions`, `pool-passages`, `judge-passages`) keeps using the work folder; writing quotes directly from a judge is a later step.
