# Research: Agentic memory, phase 1

Decisions behind the [plan](plan.md). "Measured" means run on 2026-12-27 on an Apple silicon Mac, with throwaway scripts, random words and the `hashing` embedder. These numbers tell the time and the mechanics, not the quality of the search.

## 1. Attributes of notes in the exact-word search

**Decision**: a new column `note_tags` in `chunks`, filled for notes only. The keyword index covers it as soon as the file holds a note, with or without `bm25: true`. A row is filled only when the manifest has a memory.

**Rationale**: FR-026 wants the attributes of notes in the keyword search, and FR-028 wants the same answers on documents. The existing column `tags` holds the labels of documents too, so indexing it changes their ranking.

Measured on 40 questions, with the 80 first passages of each:

| Chunks | Ranking of documents, empty `note_tags` indexed | Ranking of documents, `tags` indexed |
| --- | --- | --- |
| 1,000 | Identical | Changed |
| 10,000 | Identical | Changed |
| 50,000 | Identical | Changed |

Scores differ by 9e-16 at most, as they do when the same index is asked twice. The search already rounds them. A word that only an attribute has finds its note.

**Consequences**: the schema version does not change, since a reader can ignore the column. The TypeScript SDK reads the index stored in the file, so its code does not change. Once there are notes, they compete with documents as any new document does.

**Changed while building**: the plan had the manifest decide whether the index covers the column. The file decides instead, or a process without the manifest would build an index that loses the attributes of notes.

**Alternatives considered**:

- `bm25: true` as soon as a memory is configured: breaks FR-028.
- Empty the column `tags` of documents when `bm25` is off: rewrites every row when the setting changes, and loses what the column holds today.
- A keyword index of its own for notes: DuckDB has one per table, so notes would need another table, and every reader would change.

## 2. Attributes of notes in the vector

**Decision**: for a note, context, keywords and tags are put before the text that is embedded, after the `prefix.fields` of the manifest. A field that the manifest has already is not repeated. The projection record keeps these fields under a key of their own.

**Rationale**: it is the arm B of the pilot. Documents have no `memory` key, so nothing changes for them, and nothing is embedded again.

**Alternatives considered**: ask the owner to add the three fields to `prefix.fields`. It works today, but a memory without them would lose most of its value without any message.

## 3. Reading a note

**Decision**: a note chunker of its own. The composite chunker gives it the Markdown files of the memory folder, both in a full run and for one note. It gives exactly one chunk.

**Rationale**: the Markdown chunker cuts at headings. Measured: a text with two headings gives 2 passages, and FR-001 wants one.

**Alternatives considered**: refuse a text with a line that looks like a heading. It would refuse shell comments and quotations.

**Limit of length**: 300 words, and also 2,400 characters, because a text in Chinese or Japanese has no spaces to count. Some optional embedding models read 256 or 512 tokens only, and would ignore the end of a long note. The default model has no such limit.

## 4. Which files are the truth, and in which order they are written

**Decision**: files are the truth. The sidematter file is written first, then the note, each one with a temporary file and a replacement. The note is the point of no return.

**Rationale**: a sidematter file without its note is ignored by indexing, so a crash between both leaves no half note (FR-023). A new file is created in exclusive mode: if the name is taken, the next suffix is tried.

**One call with several notes**: everything is checked before the first write. If a write fails, the files already written by the call are removed or restored.

**Limit**: a crash of the machine in the middle of a call can leave some notes of the call, each of them complete, or a new note whose old one is still active. `doctor` reports this second case.

## 5. Finding a note by its id, and a text already written

**Decision**: read the notes of the folder, without parsing their YAML, at each write.

**Rationale**: it needs no index, sees the changes of people at once, and finds moved files. Measured: 0.03 s for 1,000 notes and 0.14 to 0.18 s for 5,000.

**Alternatives considered**: ask the database. It can be behind the files, so a note could be written twice.

## 6. Two writers on one note

**Decision**: each note has a `version`, made of its revision number and the first 8 digits of a hash of its content, such as `3-9f2c1a7b`. A correction gives the version it is based on. The files keep the number only.

**Rationale**: a person who corrects a file does not change the number. With the number alone, the correction of an agent would erase theirs (FR-022). The hash sees it, and indexing does not have to write in the files. The version is computed from the metadata of a search result too, so an agent can correct what it just found.

**Alternatives considered**: increase the revision during indexing, which would make a read operation write into the files of people. Use the time of the file: git and copies change it.

## 7. Two processes, and a full run

**Decision**: one lock file, `memory.lock`, in the work folder, taken with `fcntl.flock`, or `msvcrt.locking` on Windows. A write holds it from the check to the row in the database. A full run takes it for its last step only.

**Last step of a full run**, in this order:

1. List the notes again, and compare size and time of each file with those noted at the start.
2. Index the notes that are new or changed since.
3. Remove the chunks of the files that are gone.

**Rationale**: today, a run removes the chunks of all the files that it did not list at its start. Measured: a note written during a run is gone from the search when the run ends, and its file remains. By reading the code, a correction made during a run can also be covered by the older state. Step 2 repairs both. It also runs after a cancelled run. A failed run is repaired by the next one.

The system releases the lock when a process dies. Measured on macOS: the process that waits gets it at once. Windows is not tried yet.

**Alternatives considered**: a file that exists only while locked stays after a crash. Refuse to write during a run: a run can last hours. A queue of notes to replay: one more state to keep right.

**Limit**: these locks are not reliable on network folders, which the specification leaves out.

## 8. Time of a write

**Decision**: write the row at once, and let the next search rebuild the keyword index, as today.

Measured, without a model:

| Notes | Files | Row | First search, with the rebuild | Total |
| --- | --- | --- | --- | --- |
| 1,000 | 0.04 s | 0.10 s | 0.09 s | 0.23 s |
| 5,000 | 0.14 to 0.22 s | 0.10 s | 0.19 s | 0.43 to 0.51 s |

SC-001 asks for 0.5 s with 1,000 notes. The rebuild covers the whole knowledge base: 0.3 to 0.5 s with 10,000 chunks, and 1 to 2 s with 50,000. In a large knowledge base, the first search after a note waits this long. A memory in a knowledge base of its own avoids it, and the documentation has to say it.

## 9. Permission and limits of the folder

**Decision**: a section `memory` in the manifest, with `folder` and `write`. Without the section, there is no memory. The folder is under the pages. `Memory` checks the permission itself, so that every surface obeys the same rule.

- Real paths are compared, after links are followed, for the folder and for each file.
- The id makes the name of the file, and has only lower case letters, digits and hyphens.
- A folder that the walk ignores, for example because of `.gitignore`, is refused when the memory opens: its notes would never be found.

## 10. Version control

**Decision**: `doctor` warns when the memory accepts writing and no `.git` is found above it. No call to git, and no commit.

## 11. Notes in the TypeScript SDK

**Decision**: no change of code. The conformance set gets a corpus with a memory: a question that only an attribute answers, filters on kind, status, date and link, and the reading of a note.

## 12. Found on the way, not part of this feature

The keyword index ignored digits: a question on `E404` found `E500` as well. #177 fixed it on the same day, in the function that T008 changes. The numbers of the pilot were measured before this fix.
