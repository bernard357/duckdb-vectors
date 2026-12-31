---
name: duckdb-vectors
license: MIT
description: >
  Work with a local knowledge base of indexed documents through duckdb-vectors, by
  its MCP tools or its command line, run with uvx: explore, search by meaning, find
  exact strings and expressions, read, count and list, index, group and label documents.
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

There are two ways to find something, and the first question is whether you know its
exact name:

- __You know it__, such as an identifier, a code or a phrase: filter on `text`. The
  answer is complete, and zero means that the indexed text does not have it.
- __You do not__: `search`, with a question. It ranks passages by meaning and by words,
  gives the best ones, and can miss an exact name.

## With the MCP tools

The definitions of the tools give their parameters. This table says which one answers
which question:

| Question | Tool |
| --- | --- |
| Does this knowledge base fit? Is the indexing finished? | `describe_database`, first |
| Which passages answer this question best? | `search` |
| Where is this exact name, code or phrase? | `list_chunks`, with a filter on `text` |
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

- For an exact name, call `list_chunks` with `{"text": {"contains": "compile_filters"}}`,
  and `excerpts: true` to see only the words around each match. `count_documents` tells
  how many. If nothing matches, try another case or a shorter part before you conclude.
- `{"text": {"matches": "E4\\d+|E5\\d+"}}` takes an RE2 expression. It has no
  lookahead, lookbehind or backreference. Start with `(?m)` for `^` and `$` on lines,
  and `(?s)` for `.` across lines. `\b` and `\w` know only letters without accents.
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

## Improve a knowledge base, one turn at a time

For quick answers, index then search, and stop there. When the person wants better
answers, or an organised corpus, follow the prompt `organise_knowledge_base` of the
server when the client offers it. Else take the stages in this order:

1. __File__ and __index__: add, modify or delete the documents, then `index`.
2. __Evaluate__: write the questions before any name, those of the person first.
   Search each one, and note those with no good answer.
3. __Explore__: read the `profile` of `describe_database`, then `cluster_chunks` and
   `describe_clusters`.
4. __Structure__: read the labels that exist with `list_values` and `list_concepts`,
   then make one table of names for all your proposals.
5. __Annotate__, after the approval: `update_vocabulary`, then `assign_labels`, each with `dry_run` first.
   Write with the arguments of the preview. When you change `share` or `exclude`,
   preview again: other sections are selected.
6. __Index__ again, with `index`: filters see the labels only after it. Then search the questions
   of stage 2 again.

Who decides:

- By default, ask once per turn, for all the proposals together, and write nothing
  before the answer.
- When the request delegates the decision, such as "do not wait for me", write without
  waiting. Then report the names that you added, each label with its number of
  sections, and how to undo: `assign_labels` with `remove`, or git.
- A delegation does not cover a command that calls a paid model. Skip it, and say so.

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
so it is safe before a search. To keep only the passages with an exact string, add
`--filter '{"text": {"contains": "E404"}}'`.

`status` gives the six stages above with their state, the files that changed since the
last indexing, and the next command. It marks the commands that can cost money. `gaps`
lists what is missing, and the stage that repairs it. `explore` and `assign-labels` do
what `cluster_chunks` and `assign_labels` do. To see what an unknown index covers:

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
