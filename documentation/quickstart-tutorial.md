---
description: "Index three small pages, search them by meaning and by exact token, and see how an agent plugs in."
---
# Try it in 5 minutes

In five minutes you will index three small pages, run two searches, repeat one in Python, and see how an agent plugs in. You need Python 3.12 or later and a terminal. Nothing else is installed, and no account is needed.

## Step 1: install the package

::: code-group

```shell [pip]
$ pip install duckdb-vectors
```

```shell [uv]
$ uv add duckdb-vectors
```

:::

The install brings the `duckdb-vectors` command and the Python package. The first index downloads a small embedding model once. After that, everything runs offline.

## Step 2: write three pages

Paste this block in a terminal. It creates a `./kb/` folder with three Markdown pages: a policy, a how-to and a FAQ. The policy page declares `kind: policy` in its front matter. Your own pages can carry any attributes.

```shell
$ mkdir -p kb
$ cat > kb/retention-policy.md <<'MD'
---
kind: policy
---
# Retention policy

We keep invoices and contracts for seven years. After that, the finance team deletes them.
Support tickets are kept for two years.
MD
$ cat > kb/rotate-keys.md <<'MD'
---
kind: how-to
---
# Rotate an access key

Create a new key, update the service that uses it, then disable the old key.
Delete the old key after one week.
MD
$ cat > kb/faq.md <<'MD'
---
kind: faq
---
# Frequently asked questions

## What is the RTO?

The RTO, or recovery time objective, is four hours. It is the longest outage we accept.
MD
```

## Step 3: index the pages

```shell
$ duckdb-vectors index ./kb
$ duckdb-vectors status
```

The first command splits each page into chunks, embeds them and writes everything into one file, `vectors.duckdb`. The second one tells you what landed in it.

You should see:

```text
{
  "files": 3,
  "chunks": 3,
  "embedded": 3,
  "reused": 0,
  "written": 3,
  "pruned": 0
}
{
  "manifest": null,
  "database": {
    "path": "vectors.duckdb",
    "embeddings": "local:minishlab/potion-multilingual-128M",
    "dimensions": 256,
    "chunks": 3,
    "prefix_fields": [],
    "suffix_fields": [],
    "bm25": false
  },
  "next": "duckdb-vectors search QUERY"
}
```

The output of `status` has a few more lines, which you can ignore for now. Add `--documents` to list the indexed pages. No manifest exists yet. To write the settings once, run `duckdb-vectors init kb` and see the [manifest reference](manifest-reference).

## Step 4: search by meaning, then by exact token

The first question shares no word with the policy page. It says "old invoices" and "how long", while the page says "keep" and "seven years".

```shell
$ duckdb-vectors search "how long do we keep old invoices?" --top-k 2
```

You should see the policy page first. On a terminal, each hit is a block with its fragment, title, source, score and a snippet around the matching words:

```text
retention-policy#1  Retention policy  retention-policy.md  score 0.033
We keep invoices and contracts for seven years. After that, the finance team deletes them. Support tickets are kept for two years.

...
```

When the output is piped, the command keeps JSON: each result carries its text, its locator, its metadata and its fragment, a readable `document-slug#N` alias of the chunk, trimmed here:

```text
[
  {
    "chunk": {
      "chunk_id": "retention-policy.md:0",
      "text": "We keep invoices and contracts for seven years. ...",
      "locator": "file://retention-policy.md",
      "title": "Retention policy",
      "metadata": { "kind": "policy", ... }
    },
    "score": 0.0328,
    "fragment": "retention-policy#1",
    ...
  },
  ...
]
```

`duckdb-vectors get retention-policy#1` reads that chunk back by its fragment.

The second question is an acronym. Meaning alone can miss a short code, so the search also matches exact words.

```shell
$ duckdb-vectors search "RTO" --top-k 1
```

You should see the FAQ chunk that answers "What is the RTO?", with the text "The RTO, or recovery time objective, is four hours."

## Step 5: search from Python

The same search takes five lines. The `filter` keeps only the chunks whose front matter says `kind: policy`.

```python
from duckdb_vectors import VectorStore

store = VectorStore()
for hit in store.query("how long do we keep old invoices?", top_k=3, filter={"kind": "policy"}):
    print(round(hit.score, 3), hit.chunk.locator, hit.chunk.title)
```

You should see:

```text
0.033 retention-policy.md Retention policy
```

Only one line comes out, because only one page is a policy.

## Step 6: let an agent call it

Any client of the Model Context Protocol can start `duckdb-vectors mcp` and call its `search` and `report` tools. The entry looks the same in most clients, with a small difference in the name of the file that holds it:

```json
{
  "mcpServers": {
    "knowledge-base": {
      "command": "duckdb-vectors",
      "args": ["mcp", "--database", "/absolute/path/to/vectors.duckdb"]
    }
  }
}
```

Use an absolute path, because the client starts the server from its own folder.

## A larger corpus

To try a real set of pages, index the documentation of this project:

```shell
$ git clone --depth 1 https://github.com/bernard357/duckdb-vectors.git
$ duckdb-vectors index ./duckdb-vectors/documentation --database docs.duckdb
$ duckdb-vectors search "how do I plug a knowledge base into my editor?" --database docs.duckdb --top-k 3
```

## Next steps

- Put the index in a container image with [Your first agent](containerized-agent-guide).
- Wire it to your harness in the Connect group of the sidebar, for example the [Docker Agent guide](docker-agent-guide).
- Learn the vocabulary of chunks, embeddings and hybrid search in [Core concepts](concepts-workbook).
