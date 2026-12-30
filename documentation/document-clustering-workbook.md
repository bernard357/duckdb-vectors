---
sidebar_label: Explore a corpus
description: "See what a corpus contains with one command: clusters of similar passages, the same from the command line, an agent or Python, and how to use them in a search."
---
# Explore a corpus

A large archive is a flat list until something says what it is about. One command groups its passages by similarity, and shows the subjects:

```bash
dv explore
```

```text
CLUSTER    CHUNKS  DOCUMENTS  TERMS
corpus/1      288         47  agent, agents, mcp, agentcore, tools, protocol
corpus/2      272         39  duckdb, sql, ducklake, parquet, postgresql, select
corpus/3      162         44  identity, token, access, oidc, user, iam
corpus/4      138         33  tests, test, pytest, moto, mock_aws, mock

4 clusters of 860 chunks from 131 documents. Look into one with: duckdb-vectors explore corpus/1
```

There is nothing to choose, no language model is called, and your documents do not change.

## What is a cluster?

A cluster is a group of [chunks](concepts-workbook) whose embeddings are close. Each chunk is in one cluster. A document has several subjects, so it can be in several clusters: the numbers of documents do not add up to the total.

A cluster is a map, not a classification. Every chunk goes somewhere, even one that fits nowhere, and the borders are not sharp. Read the terms and a few passages before you conclude.

Some clusters gather a form rather than a subject, such as glossaries, tables or introductions. You recognize them by their general words, and by their many documents.

## How do the command line, an agent and Python share the clusters?

They call the same function, `cluster_chunks`, so the same index gives the same clusters. The result is saved in the database, under the name `corpus`: an agent can continue from what you saw, and the other way round.

| | Command line | MCP | Python |
| --- | --- | --- | --- |
| Explore the corpus | `dv explore` | `cluster_chunks()` | `cluster_chunks(store)` |
| Look into one cluster | `dv explore corpus/3` | `describe_clusters("corpus", ["corpus/3"])` | `describe_clusters(store, "corpus", ["corpus/3"])` |
| Try without saving | `dv explore --dry-run` | `cluster_chunks(dry_run=true)` | `cluster_chunks(store, dry_run=True)` |
| Ask for a number of clusters | `--groups 12` | `groups=12` | `groups=12` |
| Explore a part only | `--filter '{"topics": "Runbooks"}'` | `filters={"topics": {"eq": "Runbooks"}}` | `filters={"topics": {"eq": "Runbooks"}}` |
| Keep several results | `--name part` | `name="part"` | `name="part"` |
| Search in a cluster | `dv search "tokens" --filter '{"cluster_group": "corpus/3"}'` | `search`, with `filters={"cluster_group": {"eq": "corpus/3"}}` | `store.query("tokens", filter={"cluster_group": "corpus/3"})` |

`dv` is the short name of `duckdb-vectors`. The references have every argument: [command line](cli-reference#explore), [MCP](mcp-reference#group-passages-from-the-agent) and [Python](python-api-reference#group-similar-passages).

## Who names a cluster?

duckdb-vectors gives the evidence, and whoever reads it finds the name. It never calls a language model for this, even when the manifest has one, so exploring has no cost.

| Surface | Who finds the name |
| --- | --- |
| Command line | You, from the terms, the headings and the passages |
| MCP | The agent, from the answer of `describe_clusters` |
| Python | Your program: give the same answer to your own model, or to a person |

The evidence of one cluster looks like this:

```json
{
  "id": "corpus/3",
  "chunks": 162,
  "documents": 44,
  "terms": ["identity", "token", "access"],
  "headings": ["Authentication", "Next steps"],
  "passages": [{"chunk_id": "sign-in.md:2", "text": "The user gets a token from…"}],
  "topics": {"Security": 0.84},
  "concepts": {},
  "main_documents": ["file://sign-in.md", "file://roles.md"]
}
```

## How many clusters are there?

The number follows the logarithm of the number of chunks: `10 × log10(chunks) − 10`, and never less than 2.

| Chunks | Clusters |
| --- | --- |
| 100 | 10 |
| 1,000 | 20 |
| 10,000 | 30 |
| 100,000 | 40 |

The list stays short enough to be read, on a small corpus and on a large one. Ask for another number, from 2 to 100, when the clusters are too broad or too narrow. You can also split one cluster:

```bash
dv explore --filter '{"cluster_group": "corpus/1"}' --name part-1
```

## How does an agent use a draft?

A saved result is a draft. It stays until you delete it, or until you make it again under the same name.

| Prompt | Agent tool sequence |
| --- | --- |
| "Give me a map of this archive." | `cluster_chunks()`, then `describe_clusters("corpus")` |
| "Which subjects come back in the design documents?" | `cluster_chunks(filters={"locator": {"prefix": "file://design/"}}, name="design")`, then `describe_clusters("design")` |
| "Which documents talk about access tokens?" | `list_documents(filters={"cluster_group": {"eq": "corpus/3"}})` |
| "Split the largest cluster." | `cluster_chunks(filters={"cluster_group": {"eq": "corpus/1"}}, name="part-1")` |
| "Is the map still right?" | `describe_clusters()`, and the `state` of each draft |

The filter `cluster_group` works in every tool that has `filters`, with the operators `eq`, `ne`, `in` and `nin`. `search` and `list_chunks` give the chunks of the cluster, and `list_documents` the documents that contain them.

When the grouped text changes, the draft becomes `outdated`. You can still read it, but a chunk that moved in its document can now be in the wrong cluster: explore again, it takes a few seconds.

## How do you group from Python?

The functions have the names, the arguments and the answers of the MCP tools. Python only adds the store as first argument:

```python
from duckdb_vectors import VectorStore, cluster_chunks, describe_clusters

with VectorStore(db_path="kb.duckdb") as store:
    cluster_chunks(store)
    for group in describe_clusters(store, "corpus").groups:
        print(group.id, group.chunks, group.terms)
    hits = store.query("access tokens", filter={"cluster_group": "corpus/1"})
```

## How do groups become labels?

A cluster is temporary. A label stays: it goes to a [sidematter](tags-reference#where-can-tags-live-besides-the-front-matter) file next to the document, and every later filter can use it. Exploring never writes these files. Labels come afterwards, once a person has approved a name.

From the command line, add the names that you approve to `.topics.yaml`, with the terms of the cluster as aliases. `dv annotate --no-context` then gives each topic to the sections that contain these words, with no call to a model.

With an agent, allow the writing in the manifest, then start the server again:

```yaml
# .duckdb-vectors.yaml
mcp:
  write: true
```

The server must also know the folder of the documents: start it with `--index`, or with a manifest that names its `pages`. Your client can then offer the prompt `organise_knowledge_base`. It leads the agent through these steps:

1. Read the topics and the concepts that exist, group the passages, describe the groups, then read their sections and pick those that fit.
2. Show you a table: each group, its size, and a proposed name. You approve, rename, merge or reject.
3. Add the new names to the vocabulary with `update_vocabulary`.
4. Give each label to the sections that it picked, with `assign_labels`.
5. Refresh the index, and count the documents of each label.

| Prompt | Agent tool sequence |
| --- | --- |
| "Label the sections that you picked." | `assign_labels(label="kb:security", targets=["file://api.md#api/tokens"])` |
| "That group is too large to read." | `assign_labels(label="kb:security", group="corpus/3", share=0.1, dry_run=true)` |
| "Not the page about holidays." | `assign_labels(label="Runbooks", group="corpus/1", exclude=["file://holidays.md"])` |
| "Take that label away." | `assign_labels(label="Runbooks", group="corpus/1", remove=true)`, `index()` |

With a `group`, only the quarter of its sections that fits the label best gets it, because many of the others do not fit. Change it with `share`.

The approval in step 2 is a rule for the agent, not a lock: once writing is allowed, the server cannot check that you were asked. Keep the pages and their sidematter files in git, and review the changes as you review code.

In Python, [`update_vocabulary` and `assign_labels`](python-api-reference#label-documents) do the same as the tools, and need no permission in the manifest. Your program is then the one that asks a person.

## How are the clusters made?

1. The mean of all the chunks is subtracted from each embedding, because all the chunks of an archive look alike.
2. k-means puts similar chunks together, from several fixed starts, and keeps the best result. There is no random choice: the same index gives the same clusters.
3. The terms are the words that many chunks of the cluster have, and few others.

The stored embeddings are used, and none is computed again. If you embed [tags](project-tags-in-embeddings-procedure) with the chunks, they also bring together the chunks that share them.

## What are the limits?

- __Up to 100,000 chunks at once.__ On a laptop with an Apple processor, 4,890 chunks take less than three seconds. 100,000 chunks take about 30 seconds and 2.2 GB of memory with 256 dimensions, and about two minutes and 5 GB with 1,024 dimensions. Beyond, select a part with a filter.
- __Numbers are not stable names.__ When the corpus changes, `corpus/3` can be another subject after the next run. Use a label to keep a subject.
- __Terms are words, not translations.__ In a corpus in two languages, the terms of a cluster can come from both.

## How does a person query it in DuckDB?

The clusters are in two tables: `cluster_drafts` has one row per draft, and `cluster_members` one row per chunk, with its `draft`, its `number`, and its `rank` from the most central one.

```bash
dv sql "SELECT number, count(*) AS chunks, count(DISTINCT locator) AS documents FROM cluster_members WHERE draft = 'corpus' GROUP BY number ORDER BY number"
```

These tables exist once you have explored the corpus. Unlike the [`kb_*` views](sql-reference), they can change from one release to the next.

## Next steps

- Compare with the other ways of describing a collection: [topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) and a [concept scheme](organize-concepts-with-skos-procedure).
- Let an agent [organize the documents with you](manage-knowledge-with-agent-procedure).
- Look up the filter syntax in the [filters reference](filters-reference).
