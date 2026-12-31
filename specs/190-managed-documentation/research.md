# Research: The cycle of managed documentation

## Trial by hand, 2026-12-31

The six stages ran with the commands of that day, on copies, with the default local model and no paid call. English: the 64 pages of `documentation/` (735 chunks). French: a book on gardening of 23 pages (905 chunks), and 3 transcribed conferences (196 chunks).

| Stage | What happened | Consequence |
| --- | --- | --- |
| File | Nothing tells which files changed: a modified page, a deleted page and a new Word file are not reported by `status` | FR-002 |
| Index | Works. 3 to 5 seconds for each corpus | None |
| Evaluate | The questions of the French book were in the first format of the reference sets, which is refused with a clear reason. `status` does not see a file of questions beside the pages | FR-006 |
| Explore | 19 clusters in English, 20 and 13 in French. Most have a clear subject; some hold bibliography, code or table lines | None: the clusters are those of #189 |
| Structure | `assess-topics` wrote `.topics.yaml` and changed the manifest at once. On 3 long pages, it proposed whole headings that cover one page each. On the English pages, it proposed `Next steps {#next-steps}` as a topic | FR-018, FR-020, and a correction of the headings |
| Annotate | Topics are matched with no model. Then `status` suggested to search, not to index again | FR-003 |

## Decisions

### How to know which files changed

- **Decision**: a full run of `index` saves, in `index_state`, the size, the date and the SHA-256 of each file and of its sidematter. `status` compares sizes and dates, and reads a file only when they differ.
- **Rationale**: chunks do not keep a hash of the file. A hash tells a file that was put back as it was. The worker that reads the file computes its hash just before, so the bytes are read once from the disk or the network, then from the cache of the system. A file that changes between both is reported as modified, which is the safe side.
- **Rejected**: dates only (a checkout changes them all), chunking again in `status` (slow for PDF).
- The record is written at the end of a run that succeeded. `index_files`, which the memory of notes uses, updates the lines of its files.
- Without a manifest, the folder of the record is used, so the quick path has the same service. When this folder is not there, the state is `not checked`.

### Where the stages are computed

- **Decision**: `cycle.py` has a pure function, from facts to six stages. `cli/knowledge.py` collects the facts.
- **Rationale**: each state is tested without a database.
- `next` keeps its name and its type, a text. `stages`, `ready` and `pages.changes` are added.

### Which evaluation counts

- **Decision**: the latest result file of the work folder. It is outdated when it is older than the last run of `index` that wrote or removed something, or when the digest or the date of the questions changed.
- The command suggested is `evaluate-retrieval --split dev` when there are development questions, since the gaps need them.

### What the gaps read

- **Decision**: `gaps.py` reads the facts of `cycle.py`, the attributes of the index and the last result. When files changed since the last indexing, the kinds that read labels in the index are `not checked`: a label that was just given would be reported as missing.

### Clusters as evidence

- **Decision**: a candidate covers a cluster when its label or an alias is in at least a quarter of the chunks of this cluster. A quarter is the share that `assign_labels` uses.
- The evidence is in the report, not in the vocabulary file, whose content does not change.

### Profile

- **Decision**: computed from the record of files and from the index, so it needs no folder, and MCP can give it. It is a new field `profile` of `describe_database` on MCP, a function `profile_corpus` in Python, and `explore --profile` on the CLI.
- **Rationale**: `cluster_chunks` must not change, and an agent calls `describe_database` first.

### Transcoding

- **Decision**: a script of the skill, with the standard library only, runs the converters and writes the origin in the front matter. A page has the hash of its original, and the hash of its own text when it was written, which tells a correction by hand.

## Two turns on a real corpus, 2026-12-31

The French book on gardening, 23 pages and 905 passages, with 130 development questions that could be evaluated, the default local model, and no paid call. The numbers are for the hybrid search. "Answered" is the pass rate at 10 and at 20 results.

| Run | Gaps | Answered at 10 | Answered at 20 |
| --- | --- | --- | --- |
| Turn 1: 20 proposed topics, annotated, not embedded | 3 | 0.789 | 0.895 |
| Tried in turn 2: breadcrumbs embedded | 4 | 0.775 | 0.886 |
| Tried in turn 2: 49 topics embedded, with 32 plants | 7 | 0.754 | 0.861 |
| Turn 2: two wrong quotes corrected, nothing embedded | 1 | 0.804 | 0.910 |

- SC-006 is met, with 2 gaps closed out of 3, but not by the labels: the two questions quoted a passage on another plant. The gain of the last line comes from these corrections, not from a better search.
- Neither tag helped, and no difference was significant (p = 0.36 and p = 0.08 for the pass rate at 10). The measure avoided two changes that looked reasonable.
- Consequences: a question without an answer now names the stage "evaluate" first; `gaps` shows only a few of the questions that it cannot check; `init --pages` was added, since the manifest that `status` suggested was not found from the current folder.
- The questions kept for the test were not used.
