# duckdb-vectors for TypeScript

Publish your documents as a static site that answers in the browser of the visitor. This is a read-only SDK that searches, in a web page or a desktop application, a knowledge base built by the [duckdb-vectors](https://github.com/bernard357/duckdb-vectors) Python package. The search runs in the browser, with no server, and gives the passages that Python gives. An agent with its language model in the page is a [preview](https://github.com/bernard357/duckdb-vectors/issues/199).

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

The [guide](https://bernard357.github.io/duckdb-vectors/typescript-sdk-guide) goes from your documents to a page that answers, and lists the options, the errors and the limits.

To work on the SDK, see [CONTRIBUTING.md](https://github.com/bernard357/duckdb-vectors/blob/main/CONTRIBUTING.md).
