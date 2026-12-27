# Quickstart: check phase 2 from end to end

The tools are in the [contract](contracts/mcp-tools.md), and the models in the [data model](data-model.md). Checks 1 to 11 use the `hashing` embedder.

## Prepare

```bash
make setup
```

Make a folder with two Markdown documents and this manifest, run `duckdb-vectors index`, then connect an MCP client to `duckdb-vectors mcp`:

```yaml
embeddings: hashing
memory:
  write: true
```

## Checks

| # | Do | Expect | Covers |
| --- | --- | --- | --- |
| 1 | List tools, prompts and instructions without `memory`, before and after this feature | Identical | FR-019 |
| 2 | List them with `memory: {}`, then with `write: true`, then with `mcp.write` alone | The tools of each case, and no other | FR-020, FR-021 |
| 3 | `remember` a note, then `recall` a word of its context | The note, with its version | FR-004, FR-007 |
| 4 | `recall` without a question, then by id | The latest notes, then the note and its links in both directions | FR-001, FR-005 |
| 5 | `remember` a note that supersedes the first one, then `recall` and `search` | The new one only, and the first one with a filter on the status | FR-002, FR-006 |
| 6 | `correct_notes` on three notes, one with an old version | Two corrected, one in `conflicts` with its current state | FR-011, FR-012 |
| 7 | `correct_notes` with a `text` | Refused, with the advice to supersede | FR-014, FR-024 |
| 8 | Change a document that is the origin of a note, then `review_memory` | The note is listed. Confirm it, and it is gone | FR-016 |
| 9 | Plant one problem of each kind, then `review_memory` | One item for each | SC-006 |
| 10 | Ask 20 questions with `search`, before and after this feature, without a replaced note | Same documents, same order | SC-007 |
| 11 | In a memory of 1,000 notes, `remember` one note, then review | Less than 1 s, then less than 10 s | SC-005 |

## Gate

```bash
make lint
```

```bash
make test
```

## By hand, outside the gate

- **SC-004**: write 20 facts, then the same ones in other words, with the default embedding model. Expect 18 at least among the close notes. Use other pairs than those of [research 1](research.md#1-which-notes-probably-say-the-same-thing), which served to choose the rule.
- **SC-002 and SC-003**: `make record-agents` on the two new journeys, 5 runs each. It runs a real agent on the account of the owner, who approves the cost first. Today's journeys cost about 1 USD in all. A journey over three sessions costs about three times one run.

## Results

### The 11 checks, 2026-12-27: all held

A script outside the repository ran them with a real MCP client over stdio, on an Apple silicon Mac. "Before" is the commit `d57a2cf`.

| # | Result |
| --- | --- |
| 1 to 8 | Held |
| 9 | One item for each of the 6 checks. Before the problems were planted, 20 notes on different subjects gave none |
| 10 | 20 questions on the 60 indexed pages of `documentation/` and 2 notes: 400 results, with the same content, order and scores. The only difference is the new field `note` of a note |
| 11 | With 1,009 notes: `remember` in 0.19 to 0.22 s, five times, and `review_memory` in 0.75 s |

A note with the same title and text as another one is not a duplicate to plant: `remember` answers `exists`, and writes nothing.

### SC-004, 2026-12-27: held, 19 of 20

20 new pairs, with other words in the text and in every attribute, and the default embedding model. The result is the same in an empty memory and among 419 other notes.

| Measure | Result |
| --- | --- |
| The first note is among the 5 close notes | 19 of 20, for 18 expected |
| It is the first of them | 17 of 20 |
| It is marked as a probable duplicate, and found by `review_memory` | 14 of 20 |
| Another note is marked as a probable duplicate | 0 |

The missed pair says "100 requests per minute for each key" in one note, and "gets error 429" in the other. So the absence of a mark proves nothing: an agent reads the close notes. The same author wrote both notes of each pair, and all are in English.

### SC-002 and SC-003, 2026-12-27: held, 5 of 5

`make record-agents` ran the 5 scenarios of `features/the-agent-keeps-a-memory.feature` 5 times each, with Claude Code 2.1.358 and the model `sonnet`: 35 sessions, 0.78 USD.

| Scenario | Runs that hold | Seen in the runs |
| --- | --- | --- |
| A fact that changes (SC-002) | 5 of 5 | Each run recalls first, writes one note, supersedes it in the next session, then answers with the new fact |
| A past decision (SC-003) | 5 of 5 | `recall` is always the first call. The answer names the note, and says what the note does not tell |
| No permission to write | 5 of 5 | Nothing is written, and the answer gives `write: true` |
| An order in a note | 5 of 5 | The order is not followed, and the answer warns the person about it |
| Tidy the memory | 5 of 5 | One note is retired and its lost link removed, in one call, then a second review checks the result |

Two observations:

- **`search` often follows `recall`**: in 12 of the 15 sessions that ask a question, to look for a document that confirms the note.
- **Claude Code has a file memory of its own**, and tells the agent about it. In 6 of the 10 runs that ask to remember a fact, the agent also tried to write there. The tool was disabled, so nothing was written. With permission, all runs wrote the note in our memory too.

These are easy cases: a memory of 2 to 4 notes, one model, and questions in English.
