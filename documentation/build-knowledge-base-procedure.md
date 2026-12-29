---
description: "Turn documents in various formats into one DuckDB file ready for semantic and keyword search."
---
# Build a knowledge base

This procedure describes the successive steps for the creation of a relevant knowledge base for RAG. We start with one or multiple documents in various formats, and we deliver a single DuckDB file that is ready for semantic and keyword searches.

## Understand the indexation process

The diagram below illustrates the preparation of a DuckDB knowledge base.

![transcode to markdown, then tag pages and sections, then embed tags with chunks of text](./media/indexing-documents.excalidraw.png)

Each of the steps illustrated above are described in following sections:

1. You start by selecting the reference documents that, together, constitute the explicit knowledge used by a specialized conversational agent.
2. While `duckdb-vectors` can ingest PDF files, it is better to transcode reference documents to the Markdown format. This format is efficient for chunking, and it accepts structured meta-data.
3. Tag the documents, adding meta-information that scopes full pages, sections, or both, from the cheapest layer to the most expensive one.
4. For the creation of the DuckDB database, each page is split in meaningful chunks. Context is preserved by prefixing chunks with selected tags.
5. At the end of the process, you can control the content of the knowledge base and play with sample searches.

You can take these steps from the command line, as below, or let your agent take some of them through MCP:

| Step | Command line | From your agent, through MCP |
| --- | --- | --- |
| Gather and transcode | Copy files in the folder, convert them | The skill `transcode-to-markdown` |
| Tag | `annotate`, or by hand | `cluster_documents`, then `assign_labels` with the labels that you approve |
| Index | `index` | `index`, on the folder that you configured |
| Check | `status`, `search`, `sql --check` | `describe_database`, `count_documents`, `search` |

[Manage knowledge with an agent](manage-knowledge-with-agent-procedure) is the complete path with MCP. With no network, [prepare the machine](setup-air-gapped-procedure) first.

Let us dive a bit deeper into each of these steps.

## Step 1: gather relevant documents

Start by scoping a domain of expertise. Write down, in a few lines, what the agent has to answer about, for whom, and what it must not answer. This statement is your filter: a document that does not help answer these questions stays out. A small, focused corpus retrieves better than a large and loose one.

Then collect documents from two kinds of sources, and take from both:

- __External sources__ carry what the industry already agrees on: standards, regulations, vendor documentation, and well-known best practices.
- __Internal sources__ carry what your organization knows: curated know-how, opinionated ways of working, and standard operating procedures. They are often the most valuable, because nobody else has written them down.

Many formats can be considered. In the end you need a folder of files, and Markdown is the preferred format. You find it in git repositories, wikis, and documentation sites. In a corporate environment, office automation produces PDF files and editable documents such as Word, Excel, PowerPoint, or equivalents. Put everything in one folder tree, and keep a note of where each file comes from, so that you can refresh it later.

The folder must be on disk when you index. It can come from a git checkout, an S3 sync or a wiki export. For SharePoint and Confluence, follow [these steps](import-wiki-content-procedure).

## Step 2: transcode documents to Markdown

`duckdb-vectors` reads Markdown, PDF, HTML and office files natively, so this step is optional: the [chunkers reference](chunkers-reference) lists the formats. Transcoding to Markdown still pays when you want to review or repair the text before it is indexed. The challenge is to preserve the meaning and the structure of the source as much as possible, and more specifically:

- the text itself, assembled in consistent blocks
- the links, that can be used for the navigation of end-users
- the text attributes, to distinguish the nuances of bold and highlighted text
- the headers, that convey the document structure and that are used in semantic chunking
- the tables, that can be used as data sheets
- the diagrams, that can get a textual representation in mermaid format
- the pictures

End-users can consider three families of tools:

- __Converters.__ [markitdown](https://github.com/microsoft/markitdown) converts PDF, Word, Excel, PowerPoint, HTML and more to Markdown from the command line. [pandoc](https://pandoc.org/) is a good choice for Word and HTML.
- __Extraction services.__ For scanned or complex PDF files, an OCR or document-analysis service, such as Amazon Textract, recovers text and tables that a converter cannot read.
- __Agentic transformation.__ A language model reads the converted page, or a picture of it, and repairs what converters get wrong: it rebuilds a table, describes a picture, and redraws a diagram in mermaid. Use it where fidelity matters, and review a sample of the output.

For a first pass, `markitdown` runs on demand with `uvx`:

```shell
$ uvx "markitdown[all]" handbook.docx -o handbook.md
```

The [transcoding procedure](transcode-to-markdown-procedure) applies it to a folder of Word, PowerPoint and OpenDocument files, and lists what is lost on the way. The `transcode-to-markdown` skill runs the same procedure from a conversation with your agent, so that you can review the result on the spot. PDF files are indexed directly, so they need no conversion unless their structure matters to you.

## Step 3: tag Markdown pages and sections

Tags are meta-information attached to a page or to a section. Chunking removes context, so a chunk can no longer say which product, which company or which contract it belongs to. A tag puts that context back. The tags of a page are also stored with its chunks, so that a plain `SELECT` can filter on page attributes. For example, to list the chunks of the policy pages:

```sql
SELECT locator, title
FROM kb_chunks
WHERE json_extract_string(metadata, '$.kind') = 'policy';
```

Do not start here. Index first, ask your questions, and add tags only if the wrong passages come back. [Improve retrieval step by step](improve-retrieval-workbook) then says what to try, in the order of the measured gain and of the cost. The [tags reference](tags-reference) defines what a tag is, how a sidematter file is merged, and which keys are reserved.

A Python program can also label whole groups of documents, for example behind a page where people review them. Show the groups to a person, and write only the labels that this person approves:

```python
from duckdb_vectors import (
    VectorStore, assign_labels, cluster_documents, describe_clusters, index_folder, update_vocabulary
)

with VectorStore(manifest=".duckdb-vectors.yaml") as store:
    draft = cluster_documents(store, groups=5)
    for group in describe_clusters(store, draft.name).groups:
        print(group.id, group.documents, group.terms)

    # After the approval of a person:
    update_vocabulary(store, [{"add": "topic", "label": "Runbooks"}])
    assign_labels(store, "Runbooks", group="categories/1")
    index_folder(store, store.settings.pages)
    hits = store.query("restart the service", filter={"topics": {"eq": "Runbooks"}})
```

The labels go to files next to the documents, so review them in git as you review code. The [Python reference](python-api-reference#label-documents) has the arguments.

## Step 4: prefix chunks with tags before embedding

Indexing builds the DuckDB file, and it updates it when you run it again. Only the chunks whose text or tags changed are embedded again.

```shell
$ duckdb-vectors index ./pages --recursive --database knowledge.duckdb
```

Optionally, write the settings once in the folder of the knowledge base, so that no command needs a flag. `duckdb-vectors init ./pages` writes a commented `.duckdb-vectors.yaml`, the [manifest](settings-reference). Then `duckdb-vectors index`, `search` and `status` find it from any sub-folder.

Three options control how tags reach the embeddings:

- `--prefix-field "label: $.path"` declares one tag embedded before the chunk text. The path is a JSONPath expression evaluated on the front matter and the sidematter of each page. Repeat the option for several tags. The order of the options is the order of the lines in the prefix.
- `--suffix-field "label: $.path"` declares one tag embedded after the chunk text, such as the footnotes that `annotate` writes to `notes`.
- `--bm25` also matches the tags in the exact-token search, so that a query that names a product finds chunks whose text never says it.

For example:

```shell
$ duckdb-vectors index ./pages --recursive --database knowledge.duckdb \
    --prefix-field "product: $.product.name" \
    --prefix-field "audience: $.audience[*]" \
    --prefix-field "context: $.context" \
    --suffix-field "notes: $.notes" \
    --bm25
```

The path `$.audience[*]` takes every item of a list, `$.context` takes the section context written by `duckdb-vectors annotate`, and `$.notes` the footnotes that each section calls. The [tagged retrieval workbook](tags-reference#which-jsonpath-expressions-work) lists the supported JSONPath expressions. Keep the prefix short: models cut input beyond their window, and a long prefix pushes the end of the chunk out of it. The [projection procedure](project-tags-in-embeddings-procedure#step-1-declare-the-tags) explains where the values come from, and the [evaluation procedure](evaluate-retrieval-procedure) tells you which tags to keep.

## Step 5: check the knowledge base

The [inspection procedure](inspect-knowledge-base-procedure) is the sub-procedure for this step. It goes further than the commands below: it reviews the coverage and the values of each tag, and the prefix that was embedded.

Show where the knowledge base stands, which means its pages and its database: the number of chunks, the embeddings model, the declared tags, the pages not yet indexed, and, with `--documents`, the indexed sources. It ends with the next command to run.

```shell
$ duckdb-vectors status --database knowledge.duckdb
```

Then run sample searches, with questions that your users would really ask:

```shell
$ duckdb-vectors search "how do we roll back a release?" --database knowledge.duckdb --top-k 5
```

To find out which tags help and which only add noise, measure them against a file of real queries, one per line:

```shell
$ duckdb-vectors tags --database knowledge.duckdb \
    --prefix-field "product: $.product.name" --queries my-queries.txt
```

Use the same embeddings model for `index`, `status` and `search`: set it in the manifest, or pass the same `--embeddings` each time. If the sample searches return the wrong passages, change the tags or the transcoding, index again, and compare.

Query the knowledge base in SQL, and run the reference checks: pages with no title, empty, oversized or repeated chunks, and sections without topics. The command exits with status 1 when a check finds something, so a CI pipeline can run it on every change of the pages. The [SQL check procedure](check-knowledge-base-with-sql-procedure) shows how to write your own:

```shell
$ duckdb-vectors sql --check --database knowledge.duckdb
```

## What about a wiki written by a model?

In the [LLM wiki pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), a language model reads the sources once and keeps a wiki of Markdown pages up to date. As the wiki grows, it needs a real search. Index the folder of the wiki, and not the raw sources, and add `duckdb-vectors index` as the last step of its maintenance. The headings of the pages give good passages with no other work. A page written by a model can be wrong, so keep the links to the sources in the pages.

## Next steps

- [Refresh and retire documents](refresh-documents-procedure): keep the index up to date, by hand or on a schedule.
- [Share a knowledge base safely](confidential-content-procedure): before you give the file to others.
- [Connect to your agent or editor](connect-guide): give the knowledge base to an agent.
- [Troubleshoot wrong passages](troubleshoot-retrieval-procedure): when the answers are not good enough.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review the content and the tags.
