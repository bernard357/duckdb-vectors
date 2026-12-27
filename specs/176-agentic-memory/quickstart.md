# Quickstart: check phase 1 from end to end

The rules are in the [contract](contracts/memory-api.md) and in the [data model](data-model.md). Each check uses the `hashing` embedder, except the last two.

## Prepare

```bash
make setup
```

Make a folder with two Markdown documents, and a manifest:

```yaml
embeddings: hashing
memory:
  write: true
```

## Checks

| # | Do | Expect | Covers |
| --- | --- | --- | --- |
| 1 | Ask 20 questions, add the section `memory`, index, ask again | Same passages, same order | FR-028 |
| 2 | Write a note, then ask with a word that only its context has | The note is found | FR-025, FR-026 |
| 3 | Read both files of the note | Readable, as in the data model | FR-020 |
| 4 | Correct its tags twice with the same version | The second call is refused with `conflict` and the current note | FR-016, SC-004 |
| 5 | Change a keyword in the file by hand, then correct with the old version | Refused with `conflict` | FR-022 |
| 6 | Write a note that supersedes the first one, then `search` | Only the new one, and `status=None` gives both | FR-019 |
| 7 | Delete the database, index, ask 20 questions again | Same notes, same order | SC-002 |
| 8 | Write 100 notes from each of two processes during a full index | 200 files, and 200 notes in the search | SC-003 |
| 9 | Remove `write: true`, then write | Refused with `read-only`, and no file changes | FR-008, SC-005 |
| 10 | Put a file without front matter in the folder, then index | A warning with the file and the reason, and the rest is indexed | FR-032 |
| 11 | `duckdb-vectors doctor` in a folder without git | A warning on version control | FR-024 |
| 12 | Write one note among 1,000, then search it | Less than 0.5 s | SC-001 |

## Gate

```bash
make lint
```

```bash
make test
```

## By hand, outside the gate

- **SC-006**: build the notes of `conv-26` with `Memory.write` and the attributes of the pilot, then count the evidence within 500 tokens. Expect 0.687 or more. The data and the attributes stay outside the repository, since the licence of LoCoMo excludes commercial use.
- **SC-007**: give 60 random notes and their contexts to a judge model, then let a person read those it refuses. Expect 5% at most. This run is paid: the owner approves its cost first.

## Results

### The 12 checks, 2026-12-27: all held

A script outside the repository ran them on a real folder, on an Apple silicon Mac.

| # | Result |
| --- | --- |
| 1 to 7 | Held |
| 8 | 200 notes from two processes during 4 full runs: 200 files, 200 notes found, each one searchable at once, in 21 s |
| 9 to 11 | Held |
| 12 | Write and search among 1,000 notes: 0.23 s for the median, 0.25 s for the slowest of 10, with `hashing` and with the default model |

In check 12, the new note is first with the default model. With `hashing`, whose vectors carry little meaning, an unrelated note can have the same score, and the new one was second in 8 cases of 10.

### SC-006, 2026-12-27: held

| Notes of `conv-26`, 196 questions | Within 500 tokens | Within 1,000 tokens |
| --- | --- | --- |
| Pilot, before the correction of the keyword search (#177) | 0.687 | 0.791 |
| Pilot, measured again | 0.687 | 0.796 |
| `Memory.write` | 0.687 | 0.796 |

- **Same answers**: no question is better or worse than in the pilot.
- **Two notes of 419 were refused**, with 8 and 2 keywords. The script corrected their list and sent them again, as an agent has to do. Left out, they cost 0.02 within 1,000 tokens.

### SC-007, 2026-12-27: held, at the limit

| Measure | Result |
| --- | --- |
| Contexts refused by the judge | 3 of 60, or 5.0%. The limit is 5% |
| Interval at 95% | 1.7% to 13.7% |
| Planted errors that the judge refused | 12 of 12: 6 with the names exchanged, 6 with an invented consequence |
| Cost | 0.17 USD |

- **Sample**: 60 random contexts of the 419 that Claude Haiku 4.5 wrote for the pilot. The judge, Claude Sonnet 5.6, saw the whole session, as the writer did, and did not know that errors were planted. The rules were written down before the run.
- **The refused ones** (`D16-16`, `D11-3`, `D3-18`), read by the maintainer on 2026-12-27: all three are wrong. The judge was right each time, so the result stays at 3 of 60. Claude had found `D3-18` close enough to its note, and was less strict than the maintainer.
- **The accepted ones**: Claude compared the 57 others with the text of their note and found no clear error.
- **What it proves**: contexts are mostly true when the writer sees the conversation and is told to add nothing else. The sample is too small to say that the real rate is under 5%.
- **What it does not cover**: keywords and tags, another model, another kind of text, and an agent that writes during its work.
- **Against evolution**: the pilot refused 67% of the rewritten contexts, with a judge that saw less. Both numbers cannot be compared directly.
