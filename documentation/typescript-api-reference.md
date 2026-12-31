---
sidebar_label: TypeScript API
description: "Every export of the TypeScript SDK: how to open a knowledge base, search, filter and read, with the options, results, errors and limits."
---
# TypeScript API

The npm package `duckdb-vectors` opens a knowledge base built by the Python package, in a web page or a desktop application. It only reads: to index, annotate, cluster or keep notes, use [another surface](connect-guide). The [guide](typescript-sdk-guide) goes from your documents to a page that answers.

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

The package also ships `duckdb-vectors/worker.js`, the worker to serve with your page.

## See also

- [Web page or desktop application](typescript-sdk-guide): the steps, the host and the measures.
- [Filters](filters-reference): the operators and the values.
- [Python API](python-api-reference): the package that builds the database.
