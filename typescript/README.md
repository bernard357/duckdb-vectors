# duckdb-vectors for TypeScript

Publish your documents as a static site that answers in the browser of the visitor. This SDK searches, in a web page or a desktop application, a knowledge base built by the [duckdb-vectors](https://github.com/bernard357/duckdb-vectors) Python package. The search runs in the browser, with no server, and gives the passages that Python gives. An agent with its language model in the page is a [preview](https://github.com/bernard357/duckdb-vectors/issues/199).

```shell
$ npm install duckdb-vectors
```

```typescript
import { openKnowledgeBase } from "duckdb-vectors";

const kb = await openKnowledgeBase({
  database: "knowledge/knowledge.duckdb",
  model: "knowledge/model/",
  engine: "knowledge/engine/",
  worker: "knowledge/worker.js",
});
const hits = await kb.search("how long is a repair covered?", { topK: 5 });
```

The command `duckdb-vectors-site` of this package gathers these files from your database. Any visitor of the page can download the whole database.

## Keep notes from Node

An agent written in TypeScript can search the same knowledge base and keep notes in it, with no Python process. Python and Node can write at the same time.

```shell
$ npm install duckdb-vectors @duckdb/node-api yaml
```

```typescript
import { openMemoryBase } from "duckdb-vectors/node";

const kb = await openMemoryBase({ manifest: "." });
const { notes } = await kb.recall({ query: "how do I answer Ana?" });
```

The functions are those of the MCP server: `describe_database`, `search`, `list_chunks`, `read_document`, `recall` and `remember`. Node runs static models only, such as the default one. Python is needed to index documents, and to correct or review notes. Python releases up to v261230 do not know the lock of Node: upgrade them before both write in one memory. The [reference](https://bernard357.github.io/duckdb-vectors/typescript-api-reference#notes-from-node) has the details.

## Go further

The [guide](https://bernard357.github.io/duckdb-vectors/typescript-sdk-guide) goes from your documents to a page that answers, and lists the options, the errors and the limits.

To work on the SDK, see [CONTRIBUTING.md](https://github.com/bernard357/duckdb-vectors/blob/main/CONTRIBUTING.md).
