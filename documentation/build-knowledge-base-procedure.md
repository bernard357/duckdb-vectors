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

Let us dive a bit deeper into each of these steps.

## Step 1: gather relevant documents

Start by scoping a domain of expertise. Write down, in a few lines, what the agent has to answer about, for whom, and what it must not answer. This statement is your filter: a document that does not help answer these questions stays out. A small, focused corpus retrieves better than a large and loose one.

Then collect documents from two kinds of sources, and take from both:

- __External sources__ carry what the industry already agrees on: standards, regulations, vendor documentation, and well-known best practices.
- __Internal sources__ carry what your organization knows: curated know-how, opinionated ways of working, and standard operating procedures. They are often the most valuable, because nobody else has written them down.

Many formats can be considered. In the end you need a folder of files, and Markdown is the preferred format. You find it in git repositories, wikis, and documentation sites. In a corporate environment, office automation produces PDF files and editable documents such as Word, Excel, PowerPoint, or equivalents. Put everything in one folder tree, and keep a note of where each file comes from, so that you can refresh it later.

The folder must be on disk when you index. It can come from a git checkout, an S3 sync or a wiki export.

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

Do not start with the most expensive way to tag. Go through the layers in the order of their cost, and stop at the first one that gives the answers that your users need. The [troubleshooting procedure](troubleshoot-retrieval-procedure) helps to decide.

1. __Project the metadata that you already have__, such as a title, a product or a company, in front of each chunk. No model is called, and it takes minutes. The [projection procedure](project-tags-in-embeddings-procedure) does it.
2. __Measure on your own questions__, before and after, so that a tag is kept on evidence. The [evaluation procedure](evaluate-retrieval-procedure) does it.
3. __Generate contextual tags with a model__ where the metadata is thin. A language model writes a short context for each section, once and offline, into a sidematter file next to each page. The [generation procedure](generate-contextual-tags-procedure) does it, for Markdown pages and for PDF files.
4. __Add a vocabulary of the collection__ when queries use words that the pages do not. `assess-skos` and `assess-topics` read the pages and propose a bounded list, in `.skos.ttl` or `.topics.yaml` at the root of the pages, for a person to review before `annotate` runs. Freeze the questions of step 2 first, so the vocabulary cannot shape the test. The [SKOS concepts](skos-concepts-workbook) and [topics](topics-workbook) pages explain both.
5. __Keep the tags fresh__ when pages change, with a check in continuous integration. The [generation procedure](generate-contextual-tags-procedure#how-to-keep-tags-fresh) covers it.

The [annotations hub](annotations-workbook) compares the methods, by symptom, cost and measured gain.

The [tagged retrieval workbook](tags-reference) answers the questions about the concepts: what a tag is, how a sidematter file is merged, and which keys are reserved.

## Step 4: prefix chunks with tags before embedding

Indexing builds the DuckDB file, and it updates it when you run it again. Only the chunks whose text or tags changed are embedded again.

```shell
$ duckdb-vectors index ./pages --recursive --database knowledge.duckdb
```

Optionally, write the settings once in the folder of the knowledge base, so that no command needs a flag. `duckdb-vectors init ./pages` writes a commented `.duckdb-vectors.yaml`, the [manifest](manifest-reference). Then `duckdb-vectors index`, `search` and `status` find it from any sub-folder.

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

## How to keep the index fresh?

Run the same `index` command after a change. It embeds only the chunks that changed, and removes the chunks of the files that disappeared, so a run on an unchanged folder [takes about a second](performance-workbook#what-does-a-restart-cost). If the folder does not exist, `index` stops with an error and keeps the index. A folder that exists without any readable file empties the index of its files, and an unmounted network drive can leave such an empty folder, so check that the drive is mounted before you run it.

- __The index is baked in an image:__ index again when you build the image.
- __An agent searches a folder on your machine:__ start the server with `duckdb-vectors mcp --index FOLDER`. It indexes at start-up, in the background, and the agent can [refresh the index](mcp-reference#refresh-the-index-from-the-agent) by itself.
- __Content arrives from your code:__ [add texts](python-api-reference#index-a-folder-and-add-texts) without a folder.
- __The folder is on a network share:__ files are read 16 at a time. Lower `--workers` if the file server is slow to answer the others.

## Next steps

- [Transcode office documents](transcode-to-markdown-procedure): convert Word and PowerPoint files to Markdown, step 2.
- [Troubleshoot a search that returns the wrong passages](troubleshoot-retrieval-procedure): pick the cheapest layer of tagging, step 3.
- [Project tags in embeddings](project-tags-in-embeddings-procedure), [evaluate retrieval](evaluate-retrieval-procedure) and [generate contextual tags](generate-contextual-tags-procedure): the layers of step 3.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): review tags, their distribution, and search results, step 5.
- [Tagged retrieval workbook](tags-reference): questions and answers on tags and the evidence behind them.
- [CLI reference](cli-reference): every option of `index` and `search`.
