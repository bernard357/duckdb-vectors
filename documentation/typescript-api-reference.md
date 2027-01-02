---
sidebar_label: TypeScript API
description: "Every export of the TypeScript SDK: search, filter and read in a web page, and keep notes in Node, with the options, results, errors and limits."
---
# TypeScript API

The npm package `duckdb-vectors` opens a knowledge base built by the Python package, in a web page or a desktop application, where it only reads. In Node, [`duckdb-vectors/node`](#notes-from-node) also keeps notes. To index documents, annotate or cluster, use [another surface](connect-guide). The [guide](typescript-sdk-guide) goes from your documents to a page that answers.

## Example

```typescript
import { openKnowledgeBase } from "duckdb-vectors";

const kb = await openKnowledgeBase({
  database: "knowledge/knowledge.duckdb",
  model: "knowledge/model/",
  engine: "knowledge/engine/",
  worker: "knowledge/worker.js",
});
const hits = await kb.search("how long is a repair covered?", {
  topK: 10,
  filter: { audience: "staff", date: { gte: "2026-01-01" } },
});
const more = await kb.read(hits[0].fragment, { maxLines: 80 });
```

## Open a knowledge base

`openKnowledgeBase(options)` returns a promise of a `KnowledgeBase`. Its `OpenOptions` are:

| Option | Type | Default | Meaning |
| --- | --- | --- | --- |
| `database` | `string` or `Uint8Array` | required | The address of the DuckDB file, or its bytes, which are copied |
| `model` | `string` or `Embedder` | required | The address of the folder of the model that built the file, or [your own embedder](#embedder) |
| `engine` | `string` | required | The address of the folder that holds DuckDB compiled for browsers |
| `worker` | `string` | required | The address of the worker of the SDK |
| `timeout` | `number` | 60,000 | Milliseconds before the opening fails with the code `start` |

Call it once for each database. When `engine`, `worker` and `model` are the same, they are loaded once.

### Embedder

An `Embedder` computes the vector of the question in your application, when the model that built the file is not a static one:

| Member | Meaning |
| --- | --- |
| `model` | The name that the database records, such as `bedrock:amazon.titan-embed-text-v2:0`. With another name, the file is refused |
| `dimensions` | The length of the vectors |
| `embed(text)` | A promise of the vector of the text, as `number[]` |

The guide shows [how to read the name in the database](typescript-sdk-guide#use-several-knowledge-bases-or-your-own-model).

## Methods of a knowledge base

| Method | Returns |
| --- | --- |
| `search(text, options)` | The best passages, as `SearchHit[]` |
| `read(reference, options)` | The text of a document, from a passage, a document or a line on, as `DocumentText` |
| `documents()` | A `DocumentEntry` for each document, with its `locator` and its `slug` |
| `attributes()` | An `Attribute` for each name that a filter accepts, built-in fields included |
| `close()` | Nothing. It frees the memory, and ends the running calls with the code `closed` |

All of them return a promise, except `close`.

## Search

| Option of `SearchOptions` | Default | Meaning |
| --- | --- | --- |
| `topK` | 20 | How many passages to return |
| `filter` | none | A `Filter`: keeps the passages whose metadata matches |
| `hybrid` | `true` | `false` ranks by meaning only |

`topK` also changes the order. Each of the two rankings, by meaning and by words, gives [four times `topK` passages](design-decisions-workbook#how-is-a-search-answered), so a passage can move up when you ask for more. To show 5 results chosen among more passages, ask for 20 and keep the first 5. To compare with Python, use the same number on both sides: the command line gives 20 by default.

A `SearchHit` has these fields:

| Field | Meaning |
| --- | --- |
| `fragment` | What to cite, and what to give to `read`, such as `warranty-md#3` |
| `score` | The fused score, higher is better. Compare scores within one result only |
| `vectorRank`, `textRank` | The rank of the passage by meaning and by words, or `null` |
| `chunk` | The `Chunk`: `chunkId`, `text`, `title`, `locator`, `position` and `metadata` |

### Filters

A `Filter` maps an attribute to a value, or to a `Constraint` with one operator or more. All the conditions must hold. A `Scalar` is a string, a number or a boolean.

The operators are those of the [filters reference](filters-reference): `eq`, `ne`, `in`, `nin`, `all`, `gt`, `gte`, `lt`, `lte`, `prefix`, `contains`, `matches`, `exists`, `type`, `under` and `caseInsensitive`. As with the MCP tools, an unknown attribute is an error that names the valid ones. The field `cluster_group` is refused, because the SDK does not read the drafts of groups.

`attributes()` tells what a filter accepts. Each `Attribute` has a `name`, its `types` (`string`, `date`, `number`, `boolean`, or `time` for `indexed_at`), and `list`, true when a document can have several values. Put them in the description of the tool that you give to an agent.

## Read a document

| Option of `ReadOptions` | Default | Meaning |
| --- | --- | --- |
| `fromLine` | the start of the reference | First line to return |
| `maxLines` | none | Largest number of lines |
| `maxBytes` | 64 KB | Largest size of the text, 1 MB at most |
| `lineNumbers` | `true` | Put its number before each line |

A `DocumentText` has the `locator` and the `slug` of the document, the `fragment`, the `text`, `totalLines`, `linesReturned`, `nextFromLine`, `truncated`, and `truncationReason`: `max_lines`, `max_bytes`, or an empty text. When `truncated` is true, go on with `fromLine: nextFromLine`.

## Notes from Node

An agent written in TypeScript, or a plugin of Pi or OpenClaw, can search the knowledge base and keep notes with no Python process. It works on the files that Python uses, and both can run at the same time. Node 22.18 or later is needed, with two more packages:

```shell
$ npm install duckdb-vectors @duckdb/node-api yaml
```

```typescript
import { openMemoryBase } from "duckdb-vectors/node";

const kb = await openMemoryBase({ manifest: "." });
await kb.remember({
  notes: [
    {
      text: "Ana prefers short answers.",
      title: "Style of Ana",
      kind: "semantic",
      keywords: ["Ana", "style", "answers"],
      tags: ["preferences"],
      context: "How Ana wants to be answered.",
    },
  ],
});
const { notes } = await kb.recall({ query: "how do I answer Ana?" });
```

`manifest` is a `.duckdb-vectors.yaml` file or its folder. By default, it is `DUCKDB_VECTORS_MANIFEST`, then the nearest manifest from the current folder up. The manifest needs a [section `memory`](settings-reference#memory-of-notes), and `write: true` in it to keep notes.

The functions have the names, the arguments and the answers of the MCP tools:

| Function | Same as the MCP tool |
| --- | --- |
| `describe_database()` | [`describe_database`](mcp-reference#the-shape-of-a-describe-database-result) |
| `search({ query, … })` | [`search`](mcp-reference#the-shape-of-a-search-result), in JSON only |
| `list_chunks({ … })` | [`list_chunks`](mcp-reference#the-shape-of-a-list-chunks-result) |
| `read_document({ … })` | [`read_document`](mcp-reference#the-shape-of-a-read-document-result) |
| `recall({ … })` | [`recall`](mcp-reference#the-shape-of-a-recall-result) |
| `remember({ notes, dry_run })` | [`remember`](mcp-reference#the-shape-of-a-remember-result) |
| `index_notes()` | None. It puts in the index the notes that a person or `git` changed, and answers `files`, `removed` and `skipped` |

`remember` writes all the files of a call, or none. When a note cannot be indexed, it stays in its files, `searchable` is false and `reason` says why: the next `index_notes`, or `duckdb-vectors index`, takes it.

### What Node needs

- __A static model__, in the folder that Python uses: `models_folder` of the manifest, or the cache of fastembed. Nothing is downloaded by itself. `await fetchModel({ to: "models" })` downloads the default one, of 500 MB, from Hugging Face. Python can use this copy with fastembed 0.10 or later. An older fastembed needs the one of `duckdb-vectors fetch-models`, which Node reads too.
- __The DuckDB extension `fts`__. The first call installs it. With no network, put it in the folder that the error names.
- __A Python package as recent as the SDK.__ Python releases up to v261230 do not know the lock of Node: upgrade them before both write in one memory.
- __A local disk, or a Docker volume.__ A network folder does not always respect the locks.

### What needs Python

- Index the documents, label them and group them.
- Correct, retire and review notes, with `correct_notes` and `review_memory`.
- Index the notes of a knowledge base that has a [vocabulary](organize-concepts-with-skos-procedure) or a list of topics. Node writes them, and the next `index` makes them searchable.
- Check that the [rules of indexing](settings-reference#files-indexed) keep the folder of the notes. Python refuses to write where `.gitignore` or `indexing.ignore` leaves it out. Node does not read these rules, so its notes would leave the index at the next `index`.
- Models that are not static, such as Bedrock or `local:google/embeddinggemma-300m`.

## Errors

Every error of the SDK is a `KnowledgeBaseError`, with a message that says what to do and a `code` to test, of the type `ErrorCode`:

| Code | What to do |
| --- | --- |
| `filter`, `reference` | Give the message to the agent: it names the valid choices |
| `empty`, `schema`, `keyword-index` | Build the database again |
| `model`, `dimensions` | Give the model that built the database |
| `newer` | Upgrade the SDK: a newer release built the database |
| `start` | Correct the site: an address, a type of file, or bytes that are not a database. You can call `openKnowledgeBase` again, with no reload |
| `closed` | Open the knowledge base again |

In Node, there are also:

| Code | What to do |
| --- | --- |
| `manifest` | Correct the manifest: the message names the key |
| `extension` | Install the DuckDB extension that the message names |
| `read-only` | Allow the writing, in the manifest or in the rights of the folder |
| `busy` | Try again: another program has the file, or writes in the memory |
| `no-memory` | Add a section `memory` to the manifest |
| `invalid` | Give the message to the agent: it names every value to correct |
| `unknown-note` | Give the message to the agent: it names the closest ids |
| `ambiguous` | Two files have the same id: give another one to the copy |
| `outside` | Keep the notes in the folder of the memory, with no link to another place |

## The command duckdb-vectors-site

It gathers the files that a page needs from your database and your model:

```shell
$ npx duckdb-vectors-site vectors.duckdb --model models --output public/knowledge
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `DATABASE` | required | The file built by the Python package |
| `--model FOLDER` | required | The folder written by `duckdb-vectors fetch-models` |
| `--output FOLDER` | required | Where to write. It must be empty, or hold a former output |
| `--layout` | `range` | `range` needs a host that answers partial requests, and `files` works on any host |
| `--max-file-size SIZE` | `20MB`, or `64KB` with `files` | Size of the files of the model |

It exits with 0 when the folder is ready, 1 when the database or the folder is refused, and 2 when an argument is wrong.

## Limits

- __Static models only__, such as the default one, unless you give an `Embedder`.
- __About 10,000 passages in a web page__, which downloads the whole file. 100,000 were tested in a desktop application.
- __Any visitor can download the whole database.__ Read [Share a knowledge base safely](confidential-content-procedure) first.

The guide has [what a page loads](typescript-sdk-guide#verify-what-the-page-loads) and the browsers that were checked.

## The package exports

| Export | Documented in |
| --- | --- |
| `Attribute` | this page, under [filters](#filters) |
| `Chunk` | this page, under [search](#search) |
| `Constraint` | this page, under [filters](#filters) |
| `DocumentEntry` | this page, under [methods](#methods-of-a-knowledge-base) |
| `DocumentText` | this page, under [read a document](#read-a-document) |
| `Embedder` | this page, under [embedder](#embedder) |
| `ErrorCode` | this page, under [errors](#errors) |
| `Filter` | this page, under [filters](#filters) |
| `KnowledgeBase` | this page, under [methods](#methods-of-a-knowledge-base) |
| `KnowledgeBaseError` | this page, under [errors](#errors) |
| `OpenOptions` | this page, under [open a knowledge base](#open-a-knowledge-base) |
| `ReadOptions` | this page, under [read a document](#read-a-document) |
| `Scalar` | this page, under [filters](#filters) |
| `SearchHit` | this page, under [search](#search) |
| `SearchOptions` | this page, under [search](#search) |
| `openKnowledgeBase` | this page, under [open a knowledge base](#open-a-knowledge-base) |

The package also ships `duckdb-vectors/worker.js`, the worker to serve with your page, and [`duckdb-vectors/node`](#notes-from-node), with `openMemoryBase`, `fetchModel`, `KnowledgeBaseError` and the types of the arguments and answers.

## See also

- [Web page or desktop application](typescript-sdk-guide): the steps, the host and the measures.
- [Filters](filters-reference): the operators and the values.
- [Python API](python-api-reference): the package that builds the database.
- [Give a memory to an agent](setup-agent-memory-procedure): what to keep, and how to review it.
