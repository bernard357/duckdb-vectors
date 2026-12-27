---
description: "Search a knowledge base in a web page or a desktop application, with the read-only TypeScript SDK and no server."
level: intermediate
time: 15 minutes
path: SDK
---

# Web page or desktop application

Search a knowledge base inside a page, with no server and no Python on the computer of the reader. You build the database with the Python package, as usual. The TypeScript SDK opens the same file in the browser, and gives the passages that Python gives.

The SDK only reads. It has no command to search, and no MCP server: the [Python package](connect-guide) has both.

## When should I use the TypeScript SDK?

- Your agent runs in a web page, or in a desktop application made of web pages.
- The knowledge base can be public. __Any visitor can download the whole database__, not only the passages that a search shows. Read [Share a knowledge base safely](confidential-content-procedure) first.
- The knowledge base is small: about 10,000 passages is reasonable for a web page, since the page downloads the whole file, 30 MB in that case. A desktop application can go further: 100,000 passages were tested.

For an agent that runs in Python or in a container, use the [Python API](python-api-reference).

## What you will build

A page that searches your documents, from a folder of static files.

```mermaid
flowchart LR
    Docs[documents] -->|duckdb-vectors index| File[(vectors.duckdb)]
    File -->|duckdb-vectors-site| Folder[public/knowledge]
    Folder --> Host[static host]
    Host --> Page[page + SDK]
    Page --> Worker[worker: model + DuckDB]
    Worker --> Hits[ranked passages]
```

The search runs in a worker, so the page stays responsive. Nothing is asked to another site.

## What do you need?

- Python 3.12, 3.13 or 3.14, to build the database. Python 3.15 does not work yet: `pip` then installs a very old release. Step 1 installs the package.
- Node.js 22.18 or later, to prepare the files. The page itself does not need Node.
- A database built with a static model: the default one, or another `potion` model of the [embedders reference](embedders-reference). For another model, see [Use several knowledge bases, or your own model](#use-several-knowledge-bases-or-your-own-model).

## Step 1: Build the database

Run all the commands of this guide from the folder of your project. Install the Python package there, in an environment of its own:

::: code-group

```shell [uv]
$ uv venv --python 3.12
$ source .venv/bin/activate
$ uv pip install duckdb-vectors
```

```shell [pip]
$ python3.12 -m venv .venv
$ source .venv/bin/activate
$ pip install duckdb-vectors
```

:::

On Windows, the second line is `.venv\Scripts\activate`. In a new terminal, activate the environment again. If you have the package already, go on.

Download the model in a folder, then index your documents with it:

```shell
$ duckdb-vectors fetch-models local --to models
$ export DUCKDB_VECTORS_MODELS_FOLDER=models
$ duckdb-vectors index ./docs --database vectors.duckdb
```

The model takes about 500 MB. The second line makes `index` read it from the folder; without it, `index` downloads the model again in its own cache. On Windows, or to keep this choice, set `embeddings.models_folder` in the [manifest](settings-reference) instead.

`local` is the default model. To index with another one, name it in `fetch-models`, and in `index` with `--embeddings`.

## Step 2: Prepare the files of the page

Install the SDK in your project, and gather the files that the page needs:

```shell
$ npm install duckdb-vectors
$ npx duckdb-vectors-site vectors.duckdb --model models --output public/knowledge --layout files
```

The folder holds the database, the model, DuckDB compiled for browsers, the worker, and the licences of these parts. The command refuses a database that the page could not search, and says why. It ends with the code to copy in your page.

`--layout files` works on any host. [Put the files on a host](#put-the-files-on-a-host) says when to leave it out.

## Step 3: Write the page

Create `public/index.html`:

```html
<!doctype html>
<meta charset="utf-8">
<title>Search</title>
<form><input name="question" size="50"> <button>Search</button></form>
<ol></ol>
<script src="app.js"></script>
```

Create `app.ts` in the folder of your project, beside `public` and not in it. The page does not load this file, but the `public/app.js` that a bundler makes from it:

```typescript
import { openKnowledgeBase } from "duckdb-vectors";

const opening = openKnowledgeBase({
  database: "knowledge/knowledge.duckdb",
  model: "knowledge/model/",
  engine: "knowledge/engine/",
  worker: "knowledge/worker.js",
});

const form = document.querySelector("form")!;
const list = document.querySelector("ol")!;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const kb = await opening;
    const question = String(new FormData(form).get("question"));
    const hits = await kb.search(question, { topK: 5 });
    list.replaceChildren(
      ...hits.map((hit) => {
        const item = document.createElement("li");
        item.textContent = `${hit.fragment}: ${hit.chunk.text}`;
        return item;
      }),
    );
  } catch (error) {
    list.textContent = String(error);
  }
});
```

Use the bundler of your project. With none, esbuild is enough:

```shell
$ npm install --save-dev esbuild
$ npx esbuild app.ts --bundle --outfile=public/app.js
```

## Step 4: Open the page

```shell
$ python -m http.server 8000 --directory public
```

Go to `http://localhost:8000` and ask a question. The page lists the five best passages of your documents.

__You are done: your page searches your knowledge base.__ The sections below are optional. Read the one that you need, when you connect an agent, publish the page, or change the model.

## Give the knowledge base to your agent

An agent needs two tools: one that searches, and one that reads on.

```typescript
const hits = await kb.search("how long is a repair covered?", {
  topK: 10,
  filter: { audience: "staff", date: { gte: "2026-01-01" } },
});
const more = await kb.read(hits[0].fragment, { maxLines: 80 });
```

| Function | Gives |
| --- | --- |
| `search(text, options)` | The best passages, 20 by default. `filter` takes the [operators of the MCP tools](filters-reference), and `hybrid: false` ranks by meaning only |
| `read(reference, options)` | The text of a document from a passage, a document or a line on. When `truncated` is true, go on with `fromLine: nextFromLine` |
| `documents()` | The locator and the slug of each document |
| `attributes()` | The names that a filter accepts, with their types. Put them in the description of the tool |
| `close()` | Nothing. It frees the memory, and ends the running calls |

`topK` also changes the order. Each of the two rankings, by meaning and by words, gives [four times `topK` passages](design-decisions-workbook#how-is-a-search-answered), so a passage can move up when you ask for more. To show 5 results chosen among more passages, ask for 20 and keep the first 5. To compare with Python, use the same number on both sides: the command line gives 20 by default.

The passage to cite is `hit.fragment`, such as `warranty-md#3`. The package has the types of all options and results.

Every error of the SDK is a `KnowledgeBaseError`, with a `code` to test and a message that says what to do:

| Code | What to do |
| --- | --- |
| `filter`, `reference` | Give the message to the agent: it names the valid choices |
| `empty`, `schema`, `keyword-index` | Build the database again |
| `model`, `dimensions` | Give the model that built the database |
| `newer` | Upgrade the SDK: a newer release built the database |
| `start` | Correct the site: an address, a type of file, or bytes that are not a database. You can call `openKnowledgeBase` again, with no reload |
| `closed` | Open the knowledge base again |

An opening that does not end fails after 60 seconds. Set `timeout`, in milliseconds, to change it.

## Put the files on a host

Any static host works when it does these three things:

- It serves `.wasm` files as `application/wasm`.
- It accepts one file of 34 MB, the engine, which cannot be cut. The command names the other files above the limit that you give with `--max-file-size`.
- Its content security policy, if any, allows its own origin and WebAssembly:

```text
script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'
```

When the host answers partial requests, leave out `--layout files`: the model is then in a few large files instead of thousands of small ones, and the page still loads only what it needs.

To publish new documents, build the database and run the command again: the next opening asks the host for the new file. When you change the model, or the size of its files, write to a folder with another name. Browsers may keep the former files of the model, and a mix of both gives wrong passages.

In a desktop application, serve the same folder to the page through the application, not through `file://`. An application that reads the database itself can give its bytes, in a `Uint8Array`, as `database`. Electron slows down a hidden window so much that a search can take many seconds: when your agent works while its window is minimized, set `backgroundThrottling: false` in the `webPreferences` of the window.

## Use several knowledge bases, or your own model

Call `openKnowledgeBase` once for each database. When `engine`, `worker` and `model` are the same, they are loaded once, and the second knowledge base adds about 30 MB of memory and its own file.

When another model built the database, give an object in place of the address of the model:

```typescript
const kb = await openKnowledgeBase({
  database: "knowledge/knowledge.duckdb",
  model: {
    model: "bedrock:amazon.titan-embed-text-v2:0",
    dimensions: 1024,
    embed: async (text) => askYourService(text),
  },
  engine: "knowledge/engine/",
  worker: "knowledge/worker.js",
});
```

The name in `model` has to be the one that the database records, or the file is refused. This command shows it:

```shell
$ duckdb-vectors sql "SELECT value ->> '$.model' FROM index_state WHERE key = 'embedding_model'" --database vectors.duckdb
```

Embed the question as the Python package does, with the prompt of the model if it has one. `duckdb-vectors-site` prepares only the static models, so put the other files in place yourself: the database, `dist/worker.js` of the SDK, and the engine, from the package `@duckdb/duckdb-wasm`.

## Verify what the page loads

Open the network panel of your browser and reload the page. Measured with the default model, in Chrome on an Apple M1 Pro:

| Measure | Value |
| --- | --- |
| First load, compressed, without the database | 14 MB |
| Each question | less than 0.3 MB |
| Opening, without the time of the network | about 1 second |
| 95% of the questions, on 10,000 passages | 64 ms or less |
| Memory of the page with a small database | about 540 MB |

All requests go to your own site. The SDK is checked in Chrome before each release, on Linux and Windows. Safari 27 was checked by hand, on macOS and on an iPhone. On an iPhone 13, the answers are the same, but a search takes about 0.6 seconds, even in a small knowledge base. Firefox is not checked yet.

## Next steps

- [Improve retrieval step by step](improve-retrieval-workbook): the ranking is decided when you build the database.
- [Filters](filters-reference): all the operators.
- [Share a knowledge base safely](confidential-content-procedure): what a public file gives away.
