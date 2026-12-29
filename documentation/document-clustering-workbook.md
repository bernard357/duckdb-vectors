---
sidebar_label: Group similar documents
description: "Find families of documents, recurring subjects and versions by embedding similarity: from an agent or from Python with named drafts of groups, or from the command line with metadata that DuckDB can query."
---
# Group similar documents

A large archive is a flat list until something says which documents belong together. There are three ways to group them:

- __From an agent__, with the MCP tools `cluster_documents` and `describe_clusters`. The groups are a draft, to explore the archive and to find the labels that it lacks. The names that you approve can [become labels](#how-do-groups-become-labels).
- __From Python__, with the functions [`cluster_documents` and `describe_clusters`](#how-do-you-group-from-python). They make and read the same drafts.
- __From the command line__, with `dv cluster`. The groups are attributes of the documents, `$.cluster` and `$.cluster_label`, for your SQL reports and your filters.

The drafts and the attributes are independent. None of them changes your documents or the search.

## Which kind of group does an agent need?

| Kind | What it finds | Example |
| --- | --- | --- |
| `categories` | Families of documents. Each document is in one group at most | The runbooks, the contracts, the meeting notes |
| `facets` (experimental) | Subjects that recur in sections of many documents | The security sections of all the design documents |
| `revisions` | Versions of the same document | Three copies of one procedure, the yearly editions of a report |

Start with `categories` to discover an archive. Continue with `facets` to find topics or concepts: a document has several subjects, and only its sections tell them apart. When all the documents have the same form, such as annual reports, go to `facets` at once: `categories` says little about them.

`facets` is experimental: k-means puts every section in a group, even one that fits none. On a private corpus of 213 documents, 37% of the sections of a group fitted the name of the group. So a group is a hint, not a label: let the agent read the sections and pick those that fit. When a group is too large to read, `assign_labels` labels only the quarter that fits best, where about seven in ten did.

## How does an agent use a draft?

| Prompt | Agent tool sequence |
| --- | --- |
| "Give me a map of this archive." | `cluster_documents()`, then `describe_clusters("categories")` |
| "Which subjects come back in the design documents?" | `cluster_documents(kind="facets", filters={"locator": {"prefix": "file://design/"}})`, then `describe_clusters("facets")` |
| "Do we have several versions of a page?" | `cluster_documents(kind="revisions")`, then `list_documents(filters={"cluster_group": {"eq": "revisions/1"}})` |
| "Split the largest family." | `cluster_documents(filters={"cluster_group": {"eq": "categories/1"}}, name="part-1")` |
| "Is the map still right?" | `describe_clusters()`, and the `state` of each draft |

A description gives facts, not a name: distinctive terms, frequent headings, typical passages, and the topics that the members already have. The agent, or you, finds the name.

```json
{
  "id": "categories/1",
  "documents": 19,
  "terms": ["retrieve", "import", "containerized"],
  "headings": ["Next steps", "What you will build"],
  "passages": [{"chunk_id": "agent-guide.md:2", "text": "The agent calls one tool…"}],
  "topics": {"Agents": 0.84},
  "concepts": {},
  "members": ["file://agent-guide.md"]
}
```

Then use the group in a filter: `{"cluster_group": {"eq": "categories/1"}}`. It works in every tool that has `filters`, with the operators `eq`, `ne`, `in` and `nin`. The number 0, as in `categories/0`, is for the documents in no group.

A draft stays until you delete it, or until you make it again under the same name. When the grouped text changes, the draft becomes `outdated`: you can still read it, and it may miss the latest documents.

## How do you group from Python?

The functions have the names, the arguments and the answers of the MCP tools. Python only adds the store as first argument, so you can repeat in Python what an agent did, and look into it:

```python
from duckdb_vectors import VectorStore, cluster_documents, describe_clusters

with VectorStore(db_path="kb.duckdb") as store:
    cluster_documents(store, kind="facets", filters={"locator": {"prefix": "file://design/"}})
    for group in describe_clusters(store, "facets").groups:
        print(group.id, group.sections, group.terms)
    hits = store.query("access tokens", filter={"cluster_group": {"eq": "facets/1"}})
```

A draft made by an agent can be read in Python, and the other way round. The [Python reference](python-api-reference#group-similar-documents) has the arguments and the fields.

## How do groups become labels?

A draft helps once. A label stays: it goes to a file next to the document, and every later filter can use it. By default an agent cannot write these files. Allow it in the manifest, then start the server again:

```yaml
# .duckdb-vectors.yaml
mcp:
  write: true
```

The server must also know the folder of the documents: start it with `--index`, or with a manifest that names its `pages`. Your client can then offer the prompt `organise_knowledge_base`, with a subject if you want to organise a part only. It leads the agent through these steps:

1. Read the topics and the concepts that exist, group the documents, and describe the groups. For `facets`, read the sections and pick those that fit.
2. Show you a table: each group, its size, and a proposed name. You approve, rename, merge or reject.
3. Add the new names to the vocabulary with `update_vocabulary`.
4. Give each label to its group with `assign_labels`, without the documents that you left out. For `facets`, only the sections that it picked get the label.
5. Refresh the index, and count the documents of each label.

| Prompt | Agent tool sequence |
| --- | --- |
| "Call the first group Runbooks, and keep it." | `update_vocabulary(changes=[{"add": "topic", "label": "Runbooks"}])`, `assign_labels(label="Runbooks", group="categories/1")`, `index()` |
| "Not the page about holidays." | `assign_labels(label="Runbooks", group="categories/1", exclude=["file://holidays.md"])` |
| "Label the sections that you picked." | `assign_labels(label="kb:security", targets=["file://api.md#api/tokens"])` |
| "That group is too large to read." | `assign_labels(label="kb:security", group="facets/1", share=0.1, dry_run=true)` |
| "What would change?" | The same calls, with `dry_run=true` |
| "Take that label away." | `assign_labels(label="Runbooks", group="categories/1", remove=true)`, `index()` |

The approval in step 2 is a rule for the agent, not a lock: once writing is allowed, the server cannot check that you were asked. Keep the pages and their sidematter files in git, and review the changes as you review code.

In Python, [`update_vocabulary` and `assign_labels`](python-api-reference#label-documents) do the same as the tools, and need no permission in the manifest. Your program is then the one that asks a person.

An agent writes in two places only: the `assigned` key of the [sidematter](tags-reference#where-can-tags-live-besides-the-front-matter), and new entries of `.topics.yaml` and `.skos.ttl`. It cannot rename or delete an entry of the vocabulary. If you do it by hand, `assess-topics --check` and `assess-skos --check` list the documents that still have the old label.

## How are the groups of an agent made?

1. Each document, or each section for `facets`, gets the mean of its embeddings.
2. For `categories`, the mean of the whole archive is subtracted, because all the documents of an archive look alike. For `facets`, it is the mean of the document, which leaves what the section adds.
3. k-means puts similar members together, from several fixed starts, and keeps the best result. There is no random choice: the same index gives the same groups.
4. A group with fewer than three documents is dissolved.

By default, the number of groups is the square root of half the number of members, at most 30: 10 groups for 200 documents. Ask for another number with `groups`.

For `revisions`, two documents are linked when their embeddings are very close (a cosine distance of 0.1) and when they share 60% of their words. A chain of versions is one group.

## What does `dv cluster` write?

Two attributes on every chunk of a clustered document:

| Attribute | Type | Value |
| --- | --- | --- |
| `$.cluster` | string | `c-<8 hex>`, a stable id named after the group's medoid, or `noise` |
| `$.cluster_label` | string | The top TF-IDF terms of the group, absent for noise |

```json
{
  "cluster": "c-7f3a2b1e",
  "cluster_label": "retrieval, evaluation, campaign"
}
```

A document belongs to one group, and every chunk of it carries the same values. A group smaller than `--min-size` becomes noise: its documents get `"cluster": "noise"` and no label. A document whose `cluster` was set outside the command, in front matter for instance, is skipped and listed in the report unless `--force` is given.

## How do you run `dv cluster`?

```bash
dv cluster --database work/kb.duckdb
dv cluster --threshold 0.2 --min-size 2 --dry-run --output yaml
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--threshold FLOAT` | `0.25` | Maximum cosine distance between two documents of one group, from 0 (same direction) to 2 (opposite) |
| `--min-size INT` | `3` | Groups smaller than this become noise |
| `--force` | off | Recompute documents whose cluster was set by hand |
| `--dry-run` | off | Group and report, write nothing, not even the run state |
| `--output` | `json` | `json` or `yaml` |

The report is one row per group, largest first, then the noise totals:

```yaml
threshold: 0.25
min_size: 3
documents: 412
chunks: 5210
clustered_documents: 388
noise_documents: 24
noise_chunks: 310
skipped: []
clusters:
  - id: c-7f3a2b1e
    label: retrieval, evaluation, campaign
    medoid: guide/retrieval.md
    documents: 54
    chunks: 731
  - id: c-1a2b3c4d
    label: deployment, container, registry
    medoid: deploy/image.md
    documents: 31
    chunks: 402
```

`clustered_documents` and `noise_documents` leave out the skipped documents, so they can sum to less than `documents`.

## What happens to these groups when you index?

An index rebuilds the chunk metadata from the pages, so the groups derived from the previous embeddings no longer describe the archive. The indexer invalidates them explicitly:

- the derived `$.cluster` and `$.cluster_label` values are deleted from the metadata and from the attribute table, and the attribute statistics are rebuilt;
- a `cluster` set by hand, in front matter, survives;
- the state record becomes `invalidated` and keeps the parameters and assignments of the last run. `dv status` shows it.

A run of `dv cluster` replaces the groups and the parameters: only the latest run is kept, and an id may change because it is named after the medoid. A database written before the state record existed reads as `state: "unknown"` instead of crashing. After an invalidation, a filter on an old id returns nothing until the next run.

An agent can read these attributes as any other. `list_values(attribute="cluster")` gives the sizes, noise included, in documents and in chunks:

```json
{
  "attribute": "cluster",
  "values": [
    {"value": "c-7f3a2b1e", "documents": 54, "chunks": 731},
    {"value": "c-1a2b3c4d", "documents": 31, "chunks": 402},
    {"value": "noise", "documents": 24, "chunks": 310}
  ],
  "returned": 3,
  "total": 3,
  "next_cursor": null
}
```

`list_documents` lists the members, page by page, with the attributes you name:

```json
{
  "documents": [
    {
      "locator": "file://guide/retrieval.md",
      "title": "Retrieval",
      "chunks": 14,
      "indexed_at": "2026-12-18T09:58:12Z",
      "attributes": {"cluster_label": "retrieval, evaluation, campaign"}
    }
  ],
  "returned": 1,
  "total": 54,
  "next_cursor": "..."
}
```

## How does a person query it in DuckDB?

`dv sql` runs SQL against the `kb_*` views ([SQL reference](sql-reference)):

```bash
dv sql "SELECT cluster, label, documents, chunks FROM kb_clusters ORDER BY documents DESC"
```

```sql
-- The groups of the archive, with their sizes.
SELECT * FROM kb_clusters ORDER BY documents DESC;

-- The documents of one group, one line each.
SELECT DISTINCT c.locator
FROM kb_annotations AS a
JOIN kb_chunks AS c USING (chunk_id)
WHERE a.path = '$.cluster' AND a.value = 'c-7f3a2b1e'
ORDER BY c.locator;

-- The groups an agent's query could reach.
SELECT a.value AS cluster, count(DISTINCT c.locator) AS documents
FROM kb_annotations AS a
JOIN kb_chunks AS c USING (chunk_id)
WHERE a.path = '$.cluster'
GROUP BY a.value
ORDER BY documents DESC;
```

The raw clustering query, for a power user who wants the edges before the groups:

```sql
WITH dims AS (
    SELECT locator, unnest(embedding) AS x,
           generate_subscripts(embedding, 1) AS i
    FROM chunks
), means AS (
    SELECT locator, i, avg(x) AS x FROM dims GROUP BY locator, i
), centroids AS (
    SELECT locator, array_agg(x ORDER BY i)::FLOAT[384] AS centroid
    FROM means GROUP BY locator
)
SELECT a.locator AS left_doc, b.locator AS right_doc,
       array_cosine_distance(a.centroid, b.centroid) AS distance
FROM centroids AS a
JOIN centroids AS b ON a.locator < b.locator
WHERE array_cosine_distance(a.centroid, b.centroid) <= 0.25
ORDER BY distance, left_doc, right_doc;
```

Replace `384` with the dimension of the index (`dv status` prints it).

## How does `dv cluster` group documents?

1. One centroid per document: the mean of its chunk embeddings.
2. One edge between two documents whose centroid cosine distance is at most the threshold.
3. The groups are the connected components of that graph: single-linkage agglomerative clustering, cut at the threshold.
4. A component smaller than `--min-size` is noise.
5. The group is named after its medoid, the member with the highest sum of `1 - distance` over its edges, and labelled with the terms that are frequent in it and rare elsewhere (TF-IDF).

DuckDB computes the centroids and the distances from the stored `FLOAT[dim]` embeddings, in one self-join; Python only walks the sparse edge list. There is no new dependency, no seed and no `k`: the same index and the same threshold give the same groups. The join examines `n(n-1)/2` pairs, which DuckDB does at C speed, and keeps only the pairs under the threshold.

## What are the limits of `dv cluster`?

- __Chaining.__ Single linkage connects A to C through B. Near-duplicates and versions chain as wanted; two themes can merge through one ambiguous document.
- __One threshold for the whole archive.__ A tight theme and a loose one cannot both be captured at one setting. Lower the threshold to split, raise it to merge.
- __Ids move with the medoid.__ A group whose medoid changes gets a new id. A filter saved before the change no longer matches.
- __No projection.__ The cluster attributes are for filtering and browsing; they are not put in the embedding or the keyword index, so they never change a search score.

## Next steps

- Compare with the other ways of describing a collection: [topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics) and a [concept scheme](organize-concepts-with-skos-procedure).
- Look up the filter syntax in the [tags reference](tags-reference) and the tools in the [MCP reference](mcp-reference).
- Write the SQL of your own reports from the [SQL reference](sql-reference).
