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
| SC-002, share of one document in a group | at most 10% | 5% for the median group. One group of 30 is just over, at 10.5% |
| SC-005, description of ten groups | at most 3,000 tokens | 2,924 for `categories`, 2,914 for `facets` |

The same corpus has no two versions of a document, and `revisions` finds none.

### Second model

The same 4,866 chunks, embedded with `embeddinggemma-300m`, which took 12 minutes.

| Kind | Measure | `potion-multilingual-128M`, the default | `embeddinggemma-300m` |
| --- | --- | --- | --- |
| `categories` | Largest group | 15% | 15% |
| `categories` | Pairs that share a topic | 0.51 | 0.60 |
| `facets` | Documents of the median group | 86 | 88 |
| `facets` | Documents of the smallest group | 57 | 42 |
| `facets` | Share of one document, median group | 5% | 5% |
| `facets` | Groups where one document gives more than 10% | 1 of 30, at 10.5% | 4 of 30, up to 16.5% |

- For `categories`, the second model gives better groups.
- For `facets`, both models meet the target for the median group. The second one spreads its groups a little less well.
- The two models do not find the same facets: their groups agree little more than by chance (adjusted Rand index of 0.09). The figures tell how groups spread over documents, not which facets are the right ones. A person has to judge that.

An earlier run on a sample, five passages per document at most, gave 0.45 and 0.58 for the pairs of `categories`. The whole corpus replaces it.

### PDF files

44 public financial reports of 12 companies: 12,225 chunks. They have no topics, so the company stands for the truth: 6% of all the pairs share it.

| Kind | Result |
| --- | --- |
| `categories` | 5 groups. The largest has 30% of the documents, over the target. 17% of the pairs of a group share the company: a weak result, on documents that all look alike |
| `facets` | 29 groups, 36 documents for the median group. The groups are clear subjects: pensions, risk factors, securities. One document gives 60% of one group, and 11% of the median group |
| `revisions` | 7 groups, all of one company each. They gather the reports of several years, which share most of their words |

### Trial

On 2026-12-23, an agent and the maintainer ran the recipe on a copy of the reference corpus without its topics. The corpus is private, and the person also split a group and added a topic, so SC-009 stays open. `categories` gave 12 topics to 195 of 213 documents. `facets` gave 5 concepts, but many of their sections did not fit.

Sections were then drawn at random and judged without knowing their place in the group. The judge was the agent alone, on excerpts, with one corpus and one model.

| Sections that get the label | Fit | Part of the fitting sections kept |
| --- | --- | --- |
| All (120 judged) | 37% | 100% |
| Closest quarter to the centre | 70% | 47% |
| Closest quarter to the name of the label | 71% | 53% |
| Closest quarter by both ranks | 75% | 67% |

The last three lines use the sample that served to choose between them. SC-012 was checked on a new draw of 85 other sections, with the final code: 43 of the 60 selected sections fit (72%, 95% interval 59 to 81%), and 6 of the 25 left out (24%). The target of two thirds is met, with little margin: without 8 doubtful cases, 36 of 60 fit (60%). Concepts differ much, from 11 of 12 for APIs to 5 of 12 for databases. This is why `facets` is experimental, and why the preview shows the weakest sections.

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
