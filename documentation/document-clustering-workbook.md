---
sidebar_label: Document clustering
description: "Group the documents of a knowledge base by embedding similarity, read the groups through the MCP tools an agent already has, and query them in DuckDB."
---
# Document clustering

A large archive is a flat list until something says which documents belong together: near-duplicates, versions of one page, one theme spread over many files. `dv cluster` groups documents by embedding similarity and writes each group back as ordinary metadata, `$.cluster` and `$.cluster_label`. An agent then reads the groups with the MCP tools it already has, `schema`, `stat`, `count` and `find`, and a person reads them with one SQL query over `kb_clusters`. This page follows one question through the four layers: the prompt, the agent, the MCP tool and the DuckDB query.

## What does clustering write?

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

## How do you cluster a knowledge base?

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

## How does an agent use it?

The agent needs no new tool. Three prompts and the sequence each one drives:

| Prompt | Agent tool sequence |
| --- | --- |
| "Give me a map of this archive." | `schema(prefix="$.cluster")`, then `count(group_by="cluster")`, then `stat(["cluster_label"])` |
| "Which documents are versions of the release notes?" | `find(filters={"cluster_label": {"contains": "release"}})` |
| "What is the evaluation group about, and who is in it?" | `stat(["cluster_label"])`, then `find(filters={"cluster": "c-7f3a2b1e"}, order="source")` |

`count(group_by="cluster")` gives the sizes, in chunks:

```json
{
  "count": 5210,
  "unit": "chunks",
  "groups": [
    {"value": "c-7f3a2b1e", "count": 731},
    {"value": "c-1a2b3c4d", "count": 402},
    {"value": "noise", "count": 310}
  ],
  "other": 0,
  "truncated": false
}
```

`stat` describes the values and returns a ready-made filter:

```json
{
  "cluster": {
    "kind": "scalar",
    "type": "string",
    "coverage": 5210,
    "distinct": 7,
    "top_values": [{"value": "c-7f3a2b1e", "count": 731}],
    "shape": {"distinct": 7},
    "sample": ["c-7f3a2b1e", "c-1a2b3c4d", "noise"],
    "example": {"cluster": {"eq": "c-7f3a2b1e"}}
  }
}
```

`find` lists the members, paged and in a stable order:

```json
{
  "chunks": [
    {
      "chunk_id": "guide/retrieval.md:0",
      "fragment": "duckdb-vectors-guide#1",
      "text": "Retrieval ranks a passage by ...",
      "source": "guide/retrieval.md",
      "position": 0,
      "title": "Retrieval",
      "metadata": {
        "cluster": "c-7f3a2b1e",
        "cluster_label": "retrieval, evaluation, campaign"
      }
    }
  ],
  "returned": 20,
  "has_more": true,
  "next_cursor": "..."
}
```

`count` counts chunks, not documents; the document count of a group is the `documents` column of `kb_clusters`.

## How does a person query it in DuckDB?

`dv sql` runs SQL against the `kb_*` views ([SQL reference](sql-reference)):

```bash
dv sql "SELECT cluster, label, documents, chunks FROM kb_clusters ORDER BY documents DESC"
```

```sql
-- The groups of the archive, with their sizes.
SELECT * FROM kb_clusters ORDER BY documents DESC;

-- The documents of one group, one line each.
SELECT DISTINCT c.source
FROM kb_annotations AS a
JOIN kb_chunks AS c USING (chunk_id)
WHERE a.path = '$.cluster' AND a.value = 'c-7f3a2b1e'
ORDER BY c.source;

-- The groups an agent's query could reach.
SELECT a.value AS cluster, count(DISTINCT c.source) AS documents
FROM kb_annotations AS a
JOIN kb_chunks AS c USING (chunk_id)
WHERE a.path = '$.cluster'
GROUP BY a.value
ORDER BY documents DESC;
```

The raw clustering query, for a power user who wants the edges before the groups:

```sql
WITH dims AS (
    SELECT source, unnest(embedding) AS x,
           generate_subscripts(embedding, 1) AS i
    FROM chunks
), means AS (
    SELECT source, i, avg(x) AS x FROM dims GROUP BY source, i
), centroids AS (
    SELECT source, array_agg(x ORDER BY i)::FLOAT[384] AS centroid
    FROM means GROUP BY source
)
SELECT a.source AS left_doc, b.source AS right_doc,
       array_cosine_distance(a.centroid, b.centroid) AS distance
FROM centroids AS a
JOIN centroids AS b ON a.source < b.source
WHERE array_cosine_distance(a.centroid, b.centroid) <= 0.25
ORDER BY distance, left_doc, right_doc;
```

Replace `384` with the dimension of the index (`dv status` prints it).

## How does it group documents?

1. One centroid per document: the mean of its chunk embeddings.
2. One edge between two documents whose centroid cosine distance is at most the threshold.
3. The groups are the connected components of that graph: single-linkage agglomerative clustering, cut at the threshold.
4. A component smaller than `--min-size` is noise.
5. The group is named after its medoid, the member with the highest sum of `1 - distance` over its edges, and labelled with the terms that are frequent in it and rare elsewhere (TF-IDF).

DuckDB computes the centroids and the distances from the stored `FLOAT[dim]` embeddings, in one self-join; Python only walks the sparse edge list. There is no new dependency, no seed and no `k`: the same index and the same threshold give the same groups. The join examines `n(n-1)/2` pairs, which DuckDB does at C speed, and keeps only the pairs under the threshold.

## What are the limits?

- __Chaining.__ Single linkage connects A to C through B. Near-duplicates and versions chain as wanted; two themes can merge through one ambiguous document.
- __One threshold for the whole archive.__ A tight theme and a loose one cannot both be captured at one setting. Lower the threshold to split, raise it to merge.
- __Ids move with the medoid.__ A group whose medoid changes gets a new id. A filter saved before the change no longer matches.
- __Chunk-weighted sizes.__ `count` and `stat` count chunks. Use `kb_clusters` for document counts.
- __No projection.__ The cluster attributes are for filtering and browsing; they are not put in the embedding or the keyword index, so they never change a search score.

## Next steps

- Compare with the other ways of describing a collection: [topics](topics-workbook) and the [annotations hub](annotations-workbook).
- Look up the filter syntax in the [tags reference](tags-reference) and the tools in the [MCP reference](mcp-reference).
- Write the SQL of your own reports from the [SQL reference](sql-reference).
