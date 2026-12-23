# Quickstart: check the knowledge loop

Run after the implementation, on public documents only. See the [contract](contracts/mcp-tools.md) for the fields.

## Prerequisites

- `make lint` and `make test` pass.
- A copy of `documentation/` as pages, indexed with a local model, and a manifest with `mcp: {write: true}`.
- An MCP client on `duckdb-vectors mcp`.

## Steps

1. List the tools: 15 with the permission, 13 without. Neither `cluster` nor `clusters` is there.
2. `cluster_documents` with the defaults: several groups, none with most of the pages. The same call gives the same groups.
3. `describe_clusters("categories")`: terms and headings that a person can name.
4. `count_documents` with `cluster_group`: the size given by the description.
5. `update_vocabulary` with one topic and `dry_run`, then without: one block added, the rest unchanged.
6. `assign_labels` to a group, with one exclusion: one sidematter file per member.
7. `index`, then `count_documents` on the topic: the members without the exclusion. The draft is still `current`.
8. `duckdb-vectors annotate`, then `annotate --check`: the assigned labels are unchanged.
9. `assign_labels` with `remove`, then `index`: no document has the topic.
10. `duckdb-vectors cluster` and `dv sql "SELECT * FROM kb_clusters"` work as before.

## Measures

Taken on 2026-12-23, on a computer with 8 cores.

### Reference corpus

213 documents, 4,866 chunks, with the default model.

| Criterion | Target | Result |
| --- | --- | --- |
| SC-001, largest group of `categories` | at most 25% of the documents | 15%, in 10 groups |
| SC-001, pairs of a group that share a topic | at least 0.50 | 0.51, just above |
| SC-002, documents of the median `facets` group | at least 50 | 86, in 30 groups |
| SC-002, share of one document in a group | at most 10% | 10% at most, 5% for the median group |
| SC-005, description of ten groups | at most 3,000 tokens | 2,924 for `categories`, 2,914 for `facets` |

The same corpus has no two versions of a document, and `revisions` finds none.

### Second model

A sample of 1,061 passages, five per document at most, since the second model takes 0.4 s per passage.

| Model | Largest group | Pairs that share a topic |
| --- | --- | --- |
| The default, `potion-multilingual-128M` | 15% | 0.45 |
| `embeddinggemma-300m` | 14% | 0.58 |

A better model gives better groups. With a sample only, the default model is below the target.

### PDF files

44 public financial reports of 12 companies: 12,225 chunks. They have no topics, so the company stands for the truth: 6% of all the pairs share it.

| Kind | Result |
| --- | --- |
| `categories` | 5 groups. The largest has 30% of the documents, over the target. 17% of the pairs of a group share the company: a weak result, on documents that all look alike |
| `facets` | 29 groups, 36 documents for the median group. The groups are clear subjects: pensions, risk factors, securities. One document gives 60% of one group, and 11% of the median group |
| `revisions` | 7 groups, all of one company each. They gather the reports of several years, which share most of their words |

### Size and time

| Criterion | Target | Result |
| --- | --- | --- |
| SC-004, 1,000 documents, 10,000 chunks | under 5 s | 0.6 s for `categories`, 1.9 s for `facets`, 3.1 s for `revisions` |
| SC-010, definitions with the permission to write | at most 4,000 tokens | about 3,500 |

### What the measures changed

- `facets` shows one member per group in place of three: the description was over the limit.
- Tied terms are ranked by their number of uses. They were in alphabetical order, which said nothing about a small group.
- The PDF reader let several threads use PDFium at once, and lost readable documents. It is fixed.

SC-009, the recipe with an agent and a person, is not measured yet.
