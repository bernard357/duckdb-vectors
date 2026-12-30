---
description: "Index three small pages, search them by meaning and by exact token, and get a cited answer in a coding agent."
---
# Try it in 5 minutes

In five minutes you will index three small pages, run two searches, repeat one in Python, and get an answer with its source in a coding agent. You need Python 3.12, 3.13 or 3.14, a terminal, and a network connection for the install. Only the last step needs an agent.

On a Windows machine with no Python or no network, take the [offline path](windows-offline-tutorial) instead.

## Step 1: install the package

::: code-group

```shell [Unix]
$ pip install duckdb-vectors
```

```powershell [PowerShell]
pip install duckdb-vectors
```

```shell [uv]
$ uv add duckdb-vectors
```

:::

With `uv`, put `uv run` in front of each command of this page.

::: warning Python 3.15 is not supported yet
`onnxruntime`, which computes the embeddings, has no release for Python 3.15. There, `pip` and `uv` stop with a long error that names `onnxruntime` or `rapidocr-onnxruntime`. Run `python3 --version` first. If it says 3.15, create a virtual environment with an older Python, for example `python3.14 -m venv .venv`, and install in it.
:::

The install brings the `duckdb-vectors` command and the Python package. The first index downloads a small embedding model once. After that, everything runs offline.

## Step 2: write three pages

Paste the block of your shell in a terminal. It creates a `./kb/` folder with three Markdown pages: a policy, a how-to and a FAQ. The policy page declares `kind: policy` in its front matter. Your own pages can carry any attributes.

::: code-group

```shell [Unix]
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

```powershell [PowerShell]
mkdir kb
Set-Content kb\retention-policy.md -Value '---', 'kind: policy', '---', '# Retention policy', '', 'We keep invoices and contracts for seven years. After that, the finance team deletes them.', 'Support tickets are kept for two years.'
Set-Content kb\rotate-keys.md -Value '---', 'kind: how-to', '---', '# Rotate an access key', '', 'Create a new key, update the service that uses it, then disable the old key.', 'Delete the old key after one week.'
Set-Content kb\faq.md -Value '---', 'kind: faq', '---', '# Frequently asked questions', '', '## What is the RTO?', '', 'The RTO, or recovery time objective, is four hours. It is the longest outage we accept.'
```

:::

## Step 3: index the pages

::: code-group

```shell [Unix]
$ duckdb-vectors index ./kb
$ duckdb-vectors status
```

```powershell [PowerShell]
duckdb-vectors index ./kb
duckdb-vectors status
```

:::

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
  "next": "duckdb-vectors explore"
}
```

The output of `status` has a few more lines, which you can ignore for now. Add `--documents` to list the indexed pages. No manifest exists yet. To write the settings once, run `duckdb-vectors init kb` and see the [settings reference](settings-reference).

## Step 4: search by meaning, then by exact token

The first question shares no word with the policy page. It says "old invoices" and "how long", while the page says "keep" and "seven years".

::: code-group

```shell [Unix]
$ duckdb-vectors search "how long do we keep old invoices?" --top-k 2
```

```powershell [PowerShell]
duckdb-vectors search "how long do we keep old invoices?" --top-k 2
```

:::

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

::: code-group

```shell [Unix]
$ duckdb-vectors search "RTO" --top-k 1
```

```powershell [PowerShell]
duckdb-vectors search "RTO" --top-k 1
```

:::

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
0.033 file://retention-policy.md Retention policy
```

Only one line comes out, because only one page is a policy.

## Step 6: ask your coding agent

A coding agent searches the same database through the Model Context Protocol. With [Claude Code](https://code.claude.com/docs/en/overview), save this file as `.mcp.json` in the current folder, beside `vectors.duckdb`:

```json
{
  "mcpServers": {
    "knowledge": {
      "command": "duckdb-vectors",
      "args": ["mcp", "--database", "vectors.duckdb"]
    }
  }
}
```

Run `claude` in the same terminal, and approve the `knowledge` server when it asks. Then type:

```text
How long do we keep old invoices? Search the knowledge server and cite the source.
```

You should read "seven years", with `retention-policy.md` as the source. The search ran on your machine, and the passages that it found went to the model of your agent.

For Claude Desktop, Cursor, Copilot, Codex, Kilo Code, Kiro or OpenCode, take the entry in [Connect a coding agent](coding-agents-guide). It also shows how to index your own folder.

## A larger corpus

To try a real set of pages, index the documentation of this project:

```shell
$ git clone --depth 1 https://github.com/bernard357/duckdb-vectors.git
$ duckdb-vectors index ./duckdb-vectors/documentation --database docs.duckdb
$ duckdb-vectors search "how do I plug a knowledge base into my editor?" --database docs.duckdb --top-k 3
```

Then ask what the pages are about, with one line for each subject:

```shell
$ duckdb-vectors explore --database docs.duckdb
```

[Explore a corpus](document-clustering-workbook) says how to read the result.

## Next steps

- Search your own documents from any agent with [Connect a coding agent](coding-agents-guide).
- Put the index in a container image with [Your first agent](containerized-agent-guide).
- Wire it to a framework with the [Connect overview](connect-guide).
- Learn the vocabulary of chunks, embeddings and hybrid search in [Core concepts](concepts-workbook).
