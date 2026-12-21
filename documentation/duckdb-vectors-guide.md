---
description: "The developer workflow with duckdb-vectors: index, search and integrate in your agent."
---
# User guide

Is `duckdb-vectors` adapted to your use case? And how to use it? Let see how you can leverage the package for your agent.

If you are looking for an internal view of `duckdb-vectors`, then jump to the [Architecture](duckdb-vectors-primitive.md) page. And if you want to contribute, go to the [Developer workbook](developer-workbook.md).

## Is `duckdb-vectors` a good fit for your use case?

See [Is it for me?](fit-workbook) for the fit decision, the reasons and the alternatives.

## How to install `duckdb-vectors`?

<!--@include: ./_include-install.md-->

## How to gather content?

Collect the documents you want searchable in one place. Markdown is first-class input because the markdown chunker understands headings. PDF is first-class too, through the `pdf` chunker — it reads per-page text and falls back to local OCR for scanned pages (see [PDF ingestion](#pdf-ingestion) below). Word, Excel, PowerPoint and OpenDocument files are first-class through their native readers (see [Office ingestion](chunkers-reference#office-ingestion)). HTML and XHTML pages are first-class through the `html` chunker (see [HTML ingestion](chunkers-reference#html-ingestion)). Markdown and PDF are claimed automatically by the composite default via their MIME type, HTML by suffix or MIME type, office files by suffix; convert other formats to markdown first.

```text
documentation/
  getting-started.md
  architecture.md
  faq/
    billing.md
    limits.md
```

A folder on the local filesystem is the simplest source. The same folder can come from an S3 sync, a git checkout, or a wiki export — `duckdb-vectors` needs files on disk at index time.

## How to add metadata?

Enrich each markdown page with meta-attributes that you want to use at search time. A YAML frontmatter block at the top of a page is parsed and merged into every chunk of that page:

```markdown
---
kind: faq
product: billing
audience: customer
---

# Refund window

Refunds are processed within 14 days of the request.
```

Each key lands in `chunk.metadata`, is returned with every hit, and can be referenced from the ranking SQL (see [How to search](#how-to-search-for-matching-content)). The chunker's own `section_path` is always preserved, so frontmatter keys never overwrite it.

The values are stored as JSON, and some types are normalized on the way in; see [Metadata types](python-api-reference#metadata-types).

A model can also write a short context for each section, with `duckdb-vectors annotate`; see the [model contexts workbook](model-context-workbook). The prompts it sends, and those of the question commands, are listed under `prompts` in the manifest, where a knowledge base tunes them; see the [manifest reference](manifest-reference).

## How to index content?

Indexing chunks each document, embeds the chunks, and writes them to a DuckDB file. The folder indexer embeds only what changed since the last run.

Two choices matter for indexing: the __chunker__ that splits documents and the __embedding backend__ that vectorises the chunks. Both default sensibly — the composite chunker dispatches each file to the registered chunker claiming its MIME type, and `local:minishlab/potion-multilingual-128M` is the default embedder. The embedding backend is selectable by string; see the [chunkers reference](chunkers-reference) and the [embedders reference](embedders-reference). The embedding backend identity is folded into each chunk's ETag, so switching backends re-embeds everything correctly.

::: code-group

```shell [CLI]
$ duckdb-vectors index ./documentation --recursive --embeddings local:minishlab/potion-multilingual-128M
$ duckdb-vectors status                  # what landed in the database
```

```python [Python]
from duckdb_vectors import VectorStore, index_folder

store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")
report = index_folder(store, "documentation", recursive=True)
print(report)  # files, chunks, embedded, reused, written, pruned
store.close()
```

:::

The options of every verb are in the [CLI reference](cli-reference), and the arguments of `VectorStore` in the [Python API reference](python-api-reference). Every setting, with its environment variable and default, is in the [configuration reference](configuration-reference).

### Embedding backends

The list of backends, the grammar of the `name:variant` string and `register_embedder` moved to the [embedders reference](embedders-reference). For a machine with no network, `duckdb-vectors fetch-models` downloads models into a folder to copy there; see [offline use](embedders-reference#offline-use).

__For long chunks, use EmbeddingGemma 2.__ The default model, potion, reads the first 512 tokens of a chunk and ignores the rest. `huggingface:onnx-community/embeddinggemma-2-ONNX` reads 2,048 tokens, in many languages, under the Apache 2.0 licence. It still gives vectors of 256 values, so the database is no larger than with potion. The backend downloads only its quantized text model, about 0.33 GB, and adds the prompts it was trained with. It costs time: it indexes about 450 times slower than potion, 13.5 minutes for 1,166 chunks on an M1 Pro against 2 seconds, and a search takes about 80 ms instead of 7 ms. Let `mcp --index` index in the background. On our 511 reference questions, it misses 33% of the evidence in the top 5 vector results, where potion misses 57%. In hybrid mode its lead shrinks to the top 10, and at 20 results potion misses less, 9% against 13%.

```shell
$ duckdb-vectors index ./documentation --recursive --embeddings huggingface:onnx-community/embeddinggemma-2-ONNX
$ duckdb-vectors search "refund window" --embeddings huggingface:onnx-community/embeddinggemma-2-ONNX
```

A database records the model that built it. Search it with the same one, through `--embeddings`, `DUCKDB_VECTORS_EMBEDDINGS` or `embeddings.model` in the manifest: another model is refused, with a message that names both. To change the model, run `index` again with the new one, which embeds every document again. A model with another number of dimensions needs a new database file. A database written by an older release has no record until its next `index`; only the number of dimensions is checked there.

### Chunkers

The chunker table, the MIME dispatch and `register_chunker` moved to the [chunkers reference](chunkers-reference).

### Indexing a mixed folder in one pass

The composite chunker indexes a mixed folder in one pass; see the [chunkers reference](chunkers-reference#indexing-a-mixed-folder-in-one-pass).

### PDF ingestion

PDF files are read page by page, with a local OCR fallback, and the running headers and footers are dropped; see the [chunkers reference](chunkers-reference#pdf-ingestion).

### Mailbox ingestion

`.eml` files, Maildir folders, mbox archives and Outlook `.msg` files are read message by message: each message becomes its own document, with its envelope (sender, recipients, date, subject, message id) as filterable metadata such as `mail.from` or `mail.subject`. A message with both a plain-text and an HTML rendition is indexed once, from the plain text; an HTML-only body is converted to text. Attachments of supported types are indexed and attributed to their message under `mail.attachment.*`; the others are recorded there with `indexed: false`, never dropped. The `attachments` chunking option turns content indexing off, or restricts it to a `+`-separated MIME list, while keeping the names. PST and OST archives are not read: export them to mbox or `.eml` first.

## How to keep the index fresh?

Run the same `index` command again after a change. The folder indexer embeds only the chunks whose content changed, reuses the stored vector of the others, and prunes the chunks of files that disappeared, so a restart over an unchanged folder is cheap (see [What does a restart cost?](performance-workbook#what-does-a-restart-cost)). On a network share (SMB, NFS), a run lists each directory once and sniffs each candidate once, and `index --workers N` (default 16, minimum 1) reads several files ahead while the earlier ones are chunked; lower it when the file server is constrained. The embedding backend is part of the fingerprint of each chunk, so switching backends re-embeds everything. Rebuild the index when you build the container image of your agent, so that the image carries the current documents. To add content from code as it arrives, see [Index a folder and add texts](python-api-reference#index-a-folder-and-add-texts). When tags come from a model, [keep them fresh in continuous integration](generate-contextual-tags-procedure).

## How to search for matching content?

Query with a natural-language string. Search is hybrid by default: semantic
similarity plus exact-token BM25, fused with Reciprocal Rank Fusion.

```python
store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")
for hit in store.query("how do retries work?", top_k=5):
    print(f"{hit.score:.4f}  {hit.chunk.locator}  {hit.chunk.title}")
```

```python
hits = store.query("refund window", filter={"kind": "faq"})
```

To paste the hits into a prompt with citation markers, format them with `format_context`:

```python
from duckdb_vectors import format_context

print(format_context(store.query("how do retries work?", top_k=5)))
```

To scope the search or rank by your own rule, inject a `SELECT`: the [ranking SQL reference](ranking-sql-reference) lists the tokens and gives two examples.

For a quick check from the shell, the `search` verb runs the same hybrid query and prints the ranked hits:

```shell
$ duckdb-vectors search "how do retries work?" --top-k 5     # default is 20
$ duckdb-vectors search "how do retries work?"             # JSON by default
$ duckdb-vectors search "how do retries work?" --output yaml   # or YAML
```

To embed chunks with tags from their frontmatter, index with `--prefix-field "label: $.path"` to put a tag before the text or `--suffix-field` to put it after (repeat the option for each tag), add `--bm25` to match the tags in keyword search too, and run `duckdb-vectors tags --queries FILE` to see which tags your queries actually use. If a search returns the right kind of passage from the wrong document, the [troubleshooting procedure](troubleshoot-retrieval-procedure) leads through four layers of solution, ordered by cost: [project the metadata you already have](project-tags-in-embeddings-procedure), [measure on your own queries](evaluate-retrieval-procedure), [generate contextual tags with a model](generate-contextual-tags-procedure) where metadata is thin, and keep them fresh in continuous integration. The [tags reference](tags-reference) defines the concepts and the [results workbook](tagged-retrieval-results-workbook#how-much-do-tags-improve-retrieval) shows when tags help.

To see how an archive groups rather than how one query ranks, run `duckdb-vectors cluster`: it groups documents by embedding similarity, writes `$.cluster` and `$.cluster_label`. An agent does the same with the MCP `cluster` tool, then reads the groups, their state and the parameters of the latest run with `clusters`; `schema`, `stat`, `count` and `find` still filter on the attributes. The [clustering workbook](document-clustering-workbook) follows the same question from the prompt to the agent, the MCP call and the DuckDB query.

## How to connect and deploy?

Inside an agent, retrieval becomes context. The [Connect overview](connect-guide) compares the SDK path and the MCP path, lists the integration guides for your framework or editor, and gives a generic tool wrapper. To ship the index inside the container image of your agent, follow [Your first agent](containerized-agent-guide). Then deploy it on [AWS Lambda](aws-lambda-guide), on [Amazon Bedrock AgentCore](aws-bedrock-agentcore-guide) or on [Kubernetes](agent-sandbox-kubernetes-guide). Because the index is a file baked into the image, there is no data tier to provision.

If you work only through an agent, you do not need the CLI to build the index: launch the server with `duckdb-vectors mcp --index FOLDER` and it indexes the folder itself. The server answers the agent at once and indexes in the background, so a first index of a large folder does not hit the start-up timeout of the client; the agent calls `report` to follow the job, and searches return what is already indexed until it ends. Add `--foreground` to index the whole folder before serving instead. The [MCP reference](mcp-reference#index-a-folder-when-the-server-starts) gives the details.

When you add documents to the folder later, ask the agent to take them into account: it calls the `index` tool, which re-indexes the folder the server was started with, in the background, and only the new or changed files are embedded. The tool takes no path, so the agent cannot index anything else, and it is present only when the server has a folder: `--index FOLDER`, or a manifest that names its `pages`. See [Refresh the index from the agent](mcp-reference#refresh-the-index-from-the-agent).

## Next steps

- [Connect to your agent or editor](connect-guide): the SDK and MCP routes.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): check what the index holds.
- [Troubleshoot wrong passages](troubleshoot-retrieval-procedure): when a search returns the wrong text.
- [Retrieval annotations](annotations-workbook): the methods that improve the hits, and how to measure them.
