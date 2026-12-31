---
description: "Turn a folder of documents into a knowledge base: quick answers first, then a loop that makes the answers better."
---
# Build a knowledge base

You have a folder of documents, and you want good answers from it. Two commands are enough to start. When the answers matter for a team, a loop of six stages makes them better, one turn after the other.

![At the top, a line for quick answers: file, index, question. Below, a loop for knowledge management: from index to evaluate, explore, structure, annotate, and back to index.](./media/managed-documentation-cycle.excalidraw.png)

Both paths share one index, so nothing is lost when you go from the first to the second. At any time, `duckdb-vectors status` says where you are, and gives the next command.

## Get quick answers

Put your files in one folder, index it, then ask a question:

```shell
$ duckdb-vectors index ./pages
$ duckdb-vectors search "how do we roll back a release?"
```

Search is ready after `index`, and you can stop here. When you add, modify or delete files, `duckdb-vectors status` names them: run `index` again, and only what changed is embedded.

From an agent, [connect the MCP server](connect-guide), then ask it to index the folder.

## Go through the loop

Start the loop when a wrong answer has a cost. First, write the settings once, so that no command needs an option:

```shell
$ duckdb-vectors init --pages ./pages
```

This writes a commented `.duckdb-vectors.yaml` beside your folder of pages, the [manifest](settings-reference). The commands find it from this folder and from any folder below, and they keep the index that you have. Then take the stages in order:

| Stage | Command line | From an agent, through MCP | Python |
| --- | --- | --- | --- |
| 1. File | Copy, edit or delete files | The skill `transcode-to-markdown` | Your own code |
| 2. Index | `index` | `index` | `index_folder` |
| 3. Evaluate | `evaluate-retrieval`, `gaps` | The skill `evaluate-duckdb-vectors` | None |
| 4. Explore | `explore` | `cluster_chunks`, `describe_clusters`, `describe_database` | `cluster_chunks`, `describe_clusters`, `profile_corpus` |
| 5. Structure | `assess-topics`, `assess-skos` | `update_vocabulary` | `update_vocabulary` |
| 6. Annotate | `annotate`, `assign-labels` | `assign_labels` | `assign_labels` |

After the last stage, index again: the labels go into the index, and `status` asks for a new evaluation. No stage but the first two is an obligation. Leave the loop when the evaluation is good enough for you.

An agent can lead a whole turn: see [Manage knowledge with an agent](manage-knowledge-with-agent-procedure). With no network, [prepare the machine](setup-air-gapped-procedure) first.

## Stage 1: file

Write down, in a few lines, what the knowledge base has to answer, for whom, and what it must not answer. A document that does not help stays out: a small, focused corpus retrieves better than a large and loose one.

Take from external sources what the industry agrees on, such as standards, regulations and vendor documentation. Take from internal sources what only your organisation knows. These are often the most valuable, since nobody else has written them down.

Everything goes in one folder on disk. It can come from a git checkout, an S3 sync or a wiki export. For SharePoint and Confluence, follow [these steps](import-wiki-content-procedure). Adding a page, correcting one and deleting an obsolete one are the same stage: [refresh and retire documents](refresh-documents-procedure) has the details.

`duckdb-vectors` reads Markdown, PDF, HTML and office files natively: the [chunkers reference](chunkers-reference) lists the formats. Transcode to Markdown only the formats that it does not read, or the files whose text you want to repair. The [transcoding procedure](transcode-to-markdown-procedure) keeps the origin of each page, so that only what changed is transcoded again.

## Stage 2: index

```shell
$ duckdb-vectors index
```

Only the passages whose text or tags changed are embedded again. The manifest can also put tags in the embeddings, before or after the text of each passage. Do it for a tag that the evaluation showed to be useful:

```yaml
prefix:
  fields:
    - "breadcrumbs: $.breadcrumbs"
    - "topics: $.topics[*]"
bm25: true
```

The [projection procedure](project-tags-in-embeddings-procedure#step-1-declare-the-tags) explains these lines. Keep the prefix short, since models cut the input that is beyond their window.

## Stage 3: evaluate

Write the questions before the vocabulary. Otherwise you write labels for the questions that you just read, and the measure only looks good.

Collect 20 to 50 questions that people really ask, and quote the passages that answer them in `.questions-and-answers.yaml`, at the root of the pages. The [evaluation procedure](evaluate-retrieval-procedure) has the format, and the commands that write questions with a model, which can cost money. Then measure, and read what is missing:

```shell
$ duckdb-vectors evaluate-retrieval --split dev
$ duckdb-vectors gaps
```

Each gap says which stage repairs it:

| Gap | Repaired in |
| --- | --- |
| A question without a relevant passage in the first 20 results | Evaluate when the question or its quote is wrong, else file, structure or annotate |
| A cluster without a label | Structure |
| A label that no document has | Structure or annotate |
| A page without a label | Annotate |
| A page that is not indexed | File or index |
| An annotation older than its page | Annotate |

Read the quote of such a question before you change anything else: a wrong quote looks like a bad search. The questions kept for the test are counted, never named. On the first turn, some kinds are not checked yet: the command says which one, and what to run.

## Stage 4: explore

```shell
$ duckdb-vectors explore
$ duckdb-vectors explore corpus/3
$ duckdb-vectors explore --profile
```

The first command groups similar passages, with the terms of each cluster. The second one shows the evidence of one cluster. The third one gives the formats and sizes, the documents that are copies, and the pages with no heading. Delete the copies, and add headings to these pages, since passages are cut on them. [Explore a corpus](document-clustering-workbook) says how to read the clusters.

## Stage 5: structure

A vocabulary is a short list of names for the subjects of the corpus. Start with topics, a flat list. Move to [concepts](organize-concepts-with-skos-procedure) when you need a hierarchy.

```shell
$ duckdb-vectors assess-topics
```

It writes a first `.topics.yaml` from the titles and the headings, and never replaces a file that you have edited. After `explore`, it also shows which clusters each name covers, and the clusters that have no name, with their terms. These are the subjects that the headings hide. A proposal is only a start: drop the names that are not subjects, merge those that repeat each other, and add the words that people use as aliases.

## Stage 6: annotate

```shell
$ duckdb-vectors annotate
```

It matches the vocabulary with the text of each section, and calls no model unless `annotation.model` is set. For a subject that the text does not name, give the label yourself, to a cluster or to a page. Look first, then write:

```shell
$ duckdb-vectors assign-labels Runbooks --group corpus/3 --dry-run
$ duckdb-vectors assign-labels Runbooks --group corpus/3
$ duckdb-vectors index
$ duckdb-vectors search "restart the service" --filter '{"topics": "Runbooks"}'
```

A group gives the label to its best quarter only. If you change `--share` or `--exclude`, preview again, since other sections are selected. Labels go to small files next to the documents, never into them, so review them in git as you review code. The [tags reference](tags-reference) defines them.

The same in Python, for example behind a page where people approve the names:

```python
from duckdb_vectors import (
    VectorStore, assign_labels, cluster_chunks, describe_clusters, index_folder, update_vocabulary
)

with VectorStore(manifest=".duckdb-vectors.yaml") as store:
    draft = cluster_chunks(store)
    for group in describe_clusters(store, draft.name).groups:
        print(group.id, group.chunks, group.terms)

    # After the approval of a person:
    update_vocabulary(store, [{"add": "topic", "label": "Runbooks"}])
    assign_labels(store, "Runbooks", group="corpus/1")
    index_folder(store, store.settings.pages)
    hits = store.query("restart the service", filter={"topics": {"eq": "Runbooks"}})
```

## Check the knowledge base

After the second `index`, run `evaluate-retrieval --split dev` and `gaps` again, and compare with the first turn. [Improve retrieval step by step](improve-retrieval-workbook) says what to try next, in the order of the measured gain and of the cost.

Two more checks look at the file itself. The first one reports pages with no title, and empty, oversized or repeated passages. It exits with status 1 when it finds something, so a CI pipeline can run it:

```shell
$ duckdb-vectors sql --check
$ duckdb-vectors tags --queries my-queries.txt
```

The second one tells which tags help, on a file of real queries. The [inspection procedure](inspect-knowledge-base-procedure) goes further.

## What about a wiki written by a model?

In the [LLM wiki pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), a language model reads the sources once and keeps a wiki of Markdown pages up to date. As the wiki grows, it needs a real search. Index the folder of the wiki, and not the raw sources, and add `duckdb-vectors index` as the last step of its maintenance. The headings of the pages give good passages with no other work. A page written by a model can be wrong, so keep the links to the sources in the pages.

## Next steps

- [Refresh and retire documents](refresh-documents-procedure): keep the index up to date, by hand or on a schedule.
- [Share a knowledge base safely](confidential-content-procedure): before you give the file to others.
- [Connect to your agent or editor](connect-guide): give the knowledge base to an agent.
- [Troubleshoot wrong passages](troubleshoot-retrieval-procedure): when the answers are not good enough.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review the content and the tags.
