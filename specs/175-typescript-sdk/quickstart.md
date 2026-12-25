# Quickstart: check the TypeScript SDK

How to check that the feature works. Run from the root of the repository. The interface is in [contracts/sdk-api.ts](contracts/sdk-api.ts).

## Prerequisites

- `make setup`, which also installs the packages of `typescript/`
- Node 22.18 or later

## 1. Without a model: the gate

```bash
make lint
make test
```

Expected: the type check passes, the conformance replay reports no failure, and it adds 30 seconds or less.

To see the gate do its work, change `RRF_K` in `src/duckdb_vectors/store.py`, and run `make test-typescript`: it fails. Undo the change.

## 2. With the default model, in browsers

```bash
make test-browsers
```

Expected, for Chromium, Firefox and WebKit: no failure on the set built with the default model, no request outside the site, and no pause of the page above 50 ms.

## 3. A site, from a database

```bash
uv run duckdb-vectors index fixtures/multilingual/pages --database tmp/site/vectors.duckdb
uv run duckdb-vectors fetch-models local --to tmp/site/models
node typescript/dist/cli.js tmp/site/vectors.duckdb --model tmp/site/models --output tmp/site/public/knowledge
```

Expected: the folder has the files of the [contract](contracts/site-command.md). Serve `tmp/site/public` with a static server and ask "Combien de temps une réparation est-elle garantie ?": the first hit is in `garantie.md`.

## 4. Refusals

| Do | Expected |
| --- | --- |
| Open `newer-schema.duckdb` of the set | Code `newer`, and "upgrade" in the message |
| Filter on `audiance` | Code `filter`, and `audience` in the message |
| Serve `.wasm` as `text/plain` | Code `start` within the time limit, then a second `open` works once the type is right |
| Call `search` after `close` | Code `closed` |

## 5. Two knowledge bases

Open two databases of the set in one page. Expected: one worker, each answers from its own documents, and closing the first leaves the second one working.

## 6. By hand, before the first release

- The real Safari, on a Mac, and a phone
- A packaged desktop application without network, on macOS and on Windows
- A real static host
- A developer who follows the documentation alone, with a clock (SC-008)
