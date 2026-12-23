# Research: Knowledge loop over MCP

Measured on 2026-12-23 with throwaway scripts. The reference corpus is a private engineering knowledge base: 213 documents, 4,866 chunks, vectors of 256 dimensions.

## R1. How to group by `categories` and `facets`

**Decision**: k-means on unit vectors, with fixed starts: a member far from the centre of all, then each time the member farthest from those chosen. `categories` subtracts the mean of all documents, `facets` subtracts from each section the mean of its document.

**Rationale**: it gives groups at least as good as the average linkage of the issue, and much better facets.

| Kind | Groups | Method | Largest group | Quality |
| --- | --- | --- | --- | --- |
| `categories` | 10 | Average linkage | 36 documents | 0.52 of the pairs share a topic |
| `categories` | 10 | k-means | 27 documents | 0.52 |
| `categories` | 20 | Average linkage | 24 documents | 0.59 |
| `categories` | 20 | k-means | 20 documents | 0.61 |
| `facets` | 30 | Average linkage | 968 sections | median group: 41 documents, 11% from one document |
| `facets` | 30 | k-means | 375 sections | median group: 76 documents, 5% from one document |

Random pairs share a topic in 0.26 of the cases. k-means takes 0.1 s for 4,683 sections, where average linkage takes 1.8 s with a linear memory, and more than 5 s for 2,000 documents as the issue wrote it. Several starts are tried, and the closest groups win. A fixed start keeps the result repeatable, with no seed.

**Alternatives considered**: average linkage (above); single linkage, which puts 210 documents of 213 in one group.

**Limit**: k-means prefers groups of similar sizes. SC-003 asks for a second corpus and a second model before the release.

## R2. Number and size of groups

**Decision**: by default, the square root of half the number of members, between 2 and 30: 10 groups for 213 documents. The caller can ask for 2 to 100. A group with fewer than three documents is dissolved, and its members are reported as ungrouped.

**Rationale**: a person reviews ten groups, not a hundred. A label for two documents is rarely worth a word of the vocabulary.

**Alternatives considered**: choosing the number from the data, with a score such as the silhouette. It costs several runs, and the agent can ask again.

## R3. `revisions`

**Decision**: keep single linkage on the vectors as they are, from two documents, with a distance of at most 0.1 and at least 60% of the words in common. No number of groups.

**Rationale**: versions form chains, which is what single linkage finds. The vectors alone also bring together two pages on the same subject; the words tell them apart.

## R4. Size limit

**Decision**: 100,000 chunks, and 5,000 documents for `revisions`, whose cost grows with the square.

**Rationale**: the time and the memory stay small on a laptop. The error gives the size found and suggests a filter.

## R5. Where drafts live, and how they become outdated

**Decision**: two tables, `cluster_drafts` and `cluster_members`, created by the first draft. A draft stores a fingerprint of its scope: the locators, sections and texts of the chunks that match its filter. Reading a draft computes it again, and compares.

**Rationale**: nothing to add to the indexing, a database without drafts is unchanged, and an earlier release ignores the tables. The fingerprint leaves metadata out: otherwise the first assigned label would make the draft outdated.

**Alternatives considered**: a flag set by `index`, as `clusters` has today. It would mark every draft after any change.

## R6. Selecting the members of a group

**Decision**: a built-in field `cluster_group` in the filters, with the group id that the tools return, such as `categories/3`. It accepts `eq`, `ne`, `in` and `nin`. Sections are found by their path, so members survive a new indexing.

**Rationale**: every tool that has `filters` gets it at once. The name leaves an attribute `group` or `cluster` of the front matter alone.

## R7. Where assigned labels live

**Decision**: one key, `assigned`, at the top of the sidematter:

```yaml
assigned:
  topics: [Security]
  sections:
    engine/architecture:
      skos:
        subject: [kb:engine]
```

`FilesystemChunker` adds these labels to the chunks, after the chunker of the format and without duplicates.

**Rationale**: `annotate` rewrites only `sections` and `pages`, and `move-tags` moves only its own keys, so neither touches `assigned`. Doing it in `FilesystemChunker` covers every format: today only Markdown and PDF read their sidematter. The key itself never reaches the metadata.

**Alternatives considered**: writing in `sections.*.topics`, which `annotate` erases at each run.

## R8. Writing files safely

**Decision**: the tools replace only the `assigned` block, as text, and write through a temporary file in the same folder and an atomic rename. The file is read again just before. A file that does not parse is reported and left alone. One lock per server.

**Rationale**: the comments and the order of the other keys are kept.

## R9. Extending the vocabulary

**Decision**: concepts are appended to the Turtle file. An alias of a concept is one more statement at the end. Topics are inserted at the end of their list, and an alias in the list of its topic, at the positions that the YAML parser gives. The result is parsed and compared with what was expected, then checked with the existing rules, in a temporary folder. It replaces the file only when no new finding appears.

**Rationale**: findings that existed before must not block an addition. The comparison catches any layout that the insertion does not expect.

**Alternatives considered**: loading and dumping the YAML, which loses the comments; a library that keeps them, which is a new dependency.

## R10. Evidence of a group

**Decision**: terms, headings and central passages are computed when the draft is saved. Existing labels are counted when it is read. A term is ranked by its share of the members times its rarity elsewhere, and a word found in more than half of the documents is left out, unless it is three times more frequent in the group.

**Rationale**: the texts are in memory at that time, and reading stays fast. Labels change as the loop advances.

## R11. Permission

**Decision**: `mcp: {write: true}` in the manifest. Without it, or without a served folder, `update_vocabulary` and `assign_labels` do not exist.

**Rationale**: an absent tool costs no token and cannot be called by mistake.

## R12. Dependency

**Decision**: declare `numpy` as a direct dependency.

**Rationale**: `fastembed` already installs it, and the code imports it. Nothing more is downloaded.
