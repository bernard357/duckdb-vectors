---
name: duckdb-vectors
license: MIT
description: >
  Work with a local knowledge base of indexed documents through duckdb-vectors, by
  its MCP tools or its command line, run with uvx: explore, search by meaning and
  by exact words, read, count and list, index, group and label documents.
  Use this whenever a request needs domain, project or product content beyond
  general knowledge, contains acronyms, codes or identifiers to match exactly, or
  asks how many or which documents match.
  Triggers on: "search the docs", "knowledge base", "what do the docs say about",
  "find in the corpus", "how many documents", "list every page about", "what can I
  filter on", "refresh the index", "index this folder", "group similar documents",
  "label these documents", "duckdb-vectors".
  Do NOT use for general knowledge, web search or writing documents. Leave notes
  and decisions to memory-duckdb-vectors, contexts and lists of topics or concepts
  to annotate-duckdb-vectors, measures to evaluate-duckdb-vectors, and Word or
  PowerPoint files to transcode-to-markdown.
---

# Use a knowledge base with duckdb-vectors

[`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/) keeps the documents of a
folder in one local file, and answers questions about them. If its MCP tools are
connected, use them. Else use the command line, which `uvx` runs without an install.

A search always runs two ways and gives one ranked list: by meaning, for a question
in other words than the documents, and by exact words, for acronyms, product codes
and error messages.

## With the MCP tools

The definitions of the tools give their parameters. This table says which one answers
which question:

| Question | Tool |
| --- | --- |
| Does this knowledge base fit? Is the indexing finished? | `describe_database`, first |
| Which passages answer this question best? | `search` |
| What is the exact text, to quote it? | `read_document` |
| How many documents match? | `count_documents` |
| Which ones? All of them | `list_documents` |
| What is in these documents, before reading them? | `describe_documents` |
| What does each passage that matches say? | `list_chunks` |
| What can I filter on? | `describe_attributes` |
| Which values does an attribute have? | `list_values` |
| How are the subjects organised? | `list_concepts` |
| Documents were added or changed | `index`, then `describe_database` until it is idle |
| Which subjects does it cover? | `cluster_chunks` |
| What is each group about? | `describe_clusters` |
| Add an approved topic, concept or alias | `update_vocabulary` |
| Give an approved label to documents | `assign_labels` |

- `search` returns the best passages, not all of them. To be complete, or for a
  number, count and list with `filters`.
- Cite the locator of a document when you use its text.
- While an indexing job runs, say that the answer may be incomplete.
- Some tools are present only when the owner allows them: `index` with a folder,
  `update_vocabulary` and `assign_labels` with a folder and `mcp.write: true` in the
  manifest. If one is missing, tell the person what to change, and stop there.

To start the server for a client that has none yet:

```shell
$ uvx duckdb-vectors mcp --index /abs/path/to/docs --recursive --database /abs/path/to/kb.duckdb
```

## Group and label documents

Follow the prompt `organise_knowledge_base` of the server when the client offers it.
Else, in this order:

1. Read the labels that exist with `list_values` and `list_concepts`.
2. Group the passages with `cluster_chunks`, then describe the groups.
3. Propose names in one table, and wait for the approval of the person. Write nothing
   before it.
4. Call `update_vocabulary`, then `assign_labels`, each with `dry_run` first.
5. Call `index`: filters see the labels only after it.

A group is a hint, not a class: read its sections with `list_chunks`, and label only
those that fit, as `targets`.

If `update_vocabulary` and `assign_labels` are missing, the owner has not set
`mcp.write: true`: tell the person, and stop at the proposals.

## With the command line

Index the folder once, then search it:

```shell
$ uvx duckdb-vectors index /abs/path/to/docs --recursive --database /abs/path/to/kb.duckdb
$ uvx duckdb-vectors search "how does the retry policy work?" --database /abs/path/to/kb.duckdb --output json
```

The JSON is a list of results, best first. Each one has a `score` and a `chunk`, with
its `text`, `title` and `locator`. To index an unchanged folder again embeds nothing,
so it is safe before a search.

To see what an unknown index covers:

```shell
$ uvx duckdb-vectors status --documents --database /abs/path/to/kb.duckdb --output json
```

## Using a manifest

When the knowledge base has a `.duckdb-vectors.yaml` manifest, no other option is
needed: the pages, the database, the embeddings model and the tags come from it.
`--manifest` takes the file or its folder, and the commands also find it by walking up
from the current folder.

```shell
$ uvx duckdb-vectors --manifest /abs/path/to/kb search "how does the retry policy work?"
$ uvx duckdb-vectors --manifest /abs/path/to/kb mcp
```

## When the knowledge base has a memory

If the server offers the tool `recall`, the knowledge base also holds notes: past
decisions, corrections and causes of failures. Call `recall` for these, and `search`
for the documents. To write or tidy notes, use the `memory-duckdb-vectors` skill.

## Improving and measuring the results

To add contexts, topics or concepts to the pages, use `annotate-duckdb-vectors`. To
measure whether they help, use `evaluate-duckdb-vectors`.
