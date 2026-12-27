# Research: Agentic memory, phase 2

Decisions behind the [plan](plan.md). "Measured" means run on 2026-12-27 on an Apple silicon Mac, with throwaway scripts. Tests of meaning use the default embedding model, and tests of time the `hashing` embedder.

## 1. Which notes probably say the same thing

**Decision**: two active notes are a probable duplicate when each one is the nearest of the other, their similarity is at least 0.5, and the next note is at least 0.05 further from both. Two notes at 0.9 or more are one too, whatever their neighbours.

**Rationale**: a fixed limit alone does not work. 20 facts were written twice, in other words and with other attributes, among the 419 notes of the pilot:

| Measure | Result |
| --- | --- |
| Rank of the first note among the close notes of the second | 1, for 20 of 20 |
| Similarity of the 20 pairs | 0.56 to 0.91 |
| Pairs of different pilot notes at 0.7 or more | 3,604 of 87,571 |

The distance to the next note separates them better. The pairs found, in three memories:

| Next note further by | 20 pairs among 419 notes | The 20 facts, once each | The 419 notes alone |
| --- | --- | --- | --- |
| 0 | 20 found, 116 listed | 0 | 96 |
| 0.03 | 20 found, 53 listed | 0 | 33 |
| **0.05** | 20 found, 37 listed | 0 | 17 |
| 0.10 | 18 found, 22 listed | 0 | 4 |

This table is for a similarity of at least 0.5, without the rule of 0.9. Some of the 17 pilot pairs are true repetitions, such as two announcements of the same art show. Others only share a subject.

**Limits**: Claude wrote the 20 pairs and chose the numbers on them, so they show that the rule can work, not how well it works elsewhere. SC-004 has to use other pairs. Only one embedding model was tried. Three wordings of one idea hide each other, unless they pass 0.9: the close notes still show them. The result is a hint, and the agent decides.

**Alternatives considered**: a fixed limit; words in common, which misses "refund" and "money back"; a generation model, which the project excludes.

## 2. Close tags

**Decision**: two tags are close when they are the same after removing hyphens, signs and the plural of each word.

**Rationale**: on the 287 tags of the pilot, it finds `celebration` and `celebrations`, `well-being` and `wellbeing`, `lgbtq+` and `lgbtq`. A comparison of letters at 0.8 gives 34 pairs, among them `career` and `care`, or `education` and `dedication`.

**Limit**: it knows the plural in `s` and `ies` only. It does not see synonyms, such as `billing` and `invoicing`.

## 3. A source that changed

**Decision**: when a note is written, the memory keeps a short hash of each document of its `origin`, in a list `memory.sources` of the sidematter file. The review compares it with the file of today. A correction renews it, and so does a correction that gives only the id and the version: the agent confirms that the note is still true.

**Rationale**: the time of a file changes with each `git clone`, and the time of indexing with each new database. Both would report every note. A hash survives both.

**Details**: only locators of files under the pages are followed. A session or a web address is left alone. A note without a hash, written in phase 1, is reported only when its document is missing. The hash is a list of texts, `<8 hex> <locator>`: a mapping would create one attribute for each document.

**Alternatives considered**: compare dates, refused for the reasons above. Compare with the hash of the chunks in the index: it would link the memory to the way documents are cut.

## 4. The general search leaves out replaced notes

**Decision**: `VectorStore.query` gets an option, off by default, that adds a condition to both rankings: not a note of the memory folder whose status is `superseded` or `retired`. The `search` tool uses it when there is a memory and when `filters` does not name `memory.status`.

**Rationale**: the filters cannot say it. A missing attribute never matches `ne` or `nin`, so a filter on the status would remove every document. The condition is on the folder too, so that a page of a person with its own `memory.status` stays.

Measured on 8 questions, 25 pages of our documentation and a page with its own `memory.status`:

| Case | Result |
| --- | --- |
| No replaced note | Same passages, same scores |
| One replaced note | It is gone, the page of the person stays, and one more document takes its place |
| Time of 8 questions | 0.117 s, against 0.114 s |
| Time of one question among 41,000 chunks, measured while building | 0.10 s, against 0.07 s |

**Limit**: a ranking written in SQL by the owner has its own condition, as for the filters today. The tool then removes replaced notes from the answer, which can be shorter.

**With replaced notes**, the order of documents can change, since the places of the hidden notes are given to others. SC-007 is therefore checked on a knowledge base without a replaced note, and by comparison with one where they do not exist.

## 5. Size of the tools

**Decision**: four tools, with models of their own for the MCP surface. No generated titles, and empty values instead of `null`.

| Version | Tokens |
| --- | --- |
| First draft, with short models | 1,348 |
| Without generated titles in the models | 1,260 |
| Empty values instead of `null` | 1,202 |
| Shorter texts: the [contract](contracts/mcp-tools.md) | 1,183 |

SC-001 allows 1,200, counted as the tests of today do: characters divided by 4. The models of the Python interface cost 462 tokens for one note, against 251 for the parameters of `remember`. There is almost no room left: a new sentence has to replace another one.

**Consequence**: an empty list means "no change" in a correction. No rule is lost, since a note needs 3 keywords and 1 tag.

**The general advice goes to the server instructions**, which are sent once, instead of each tool.

## 6. Several corrections in one call

**Decision**: `Memory.correct_many`, and `correct` becomes a call with one correction. Under one lock: everything is checked, outdated corrections are put aside, then all the files are written, or none.

**Rationale**: 20 calls to `correct` would take the lock 20 times, and an invalid correction would come after the first ones are written (FR-012).

**Detail**: one correction can touch the note of another one, for example when it supersedes it. The call works on copies in memory, so each file is written once, with one new revision.

## 7. What recall reads

**Decision**: the index, for questions, ids, recent notes and links to a note.

**Rationale**: a version computed from the index is the one of the files: checked in phase 1, and again here. If a person changed a file since the last indexing, the correction is refused with the current note, as planned. Reading the files costs 0.66 s for 1,000 notes.

**Alternatives considered**: read the files for ids. It gives fresher notes, and two answers that can disagree in one call.

## 8. Times

Measured with 1,005 notes, without a model:

| Operation | Time | Limit |
| --- | --- | --- |
| Open the database, write one note, find the closest ones | 0.15 to 0.18 s | 1 s |
| Two nearest notes of each note, in SQL | 2.8 s | |
| The same with NumPy, already a dependency | 0.006 s, and 0.14 s for 5,000 notes | |
| Read and check every file, for the review | 0.66 s | |
| Most recent notes | 0.002 s | |

**Decision**: NumPy compares the notes in the review. The whole review stays far under the 10 s of SC-005.

## 9. Which tools appear, and when

**Decision**: the memory tools need the folder of the pages and a section `memory`. `remember` and `correct_notes` also need `memory.write`. They are registered when the server starts, as the tools for labels are.

**Rationale**: an agent should not see a tool that always refuses. A change of the manifest needs a new start of the server, as today.

## 10. A journey over several sessions

**Decision**: the adapter that records agents accepts several messages. Each one is a new session of the agent, on the same knowledge base. The saved state lists the notes left behind.

**Rationale**: SC-002 needs a new session, or the agent would answer from the conversation and not from its memory. Today, each run has one message and a knowledge base of its own.

**Alternatives considered**: write the first note without an agent. It would not show that an agent writes a note that it can find later.
