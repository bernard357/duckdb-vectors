# Research: a read-only TypeScript SDK

Findings of the evaluation in issue #173, stage by stage. The four stages are done and passed. The [decision](#decision-2026-12-25) is at the end: go, with limits. The implementation is in issue #175.

## Stage 1: internal fixtures (2026-12-25)

**Result: passed.** A TypeScript prototype on DuckDB-Wasm gives the results of the Python package on every case of the conformance set, in Node and in headless Chromium.

### What was compared

`python -m scripts.make_conformance_set` indexes four fixtures with the default model and writes what Python answers: `fixtures/tagged`, `fixtures/typed-metadata`, `fixtures/skos` and `fixtures/multilingual` (added for this work: French, German, Spanish and Japanese).

| Check | Cases | Same as Python |
| --- | --- | --- |
| Token ids | 88 questions | 88 |
| Query vector | 88 | 88, cosine of at least 0.999999999998 |
| Vector ranking and keyword ranking, with and without filters | 88 | 88 |
| Fused top 10: ids, order, scores, ranks, fragments | 88 | 88 |
| Documents read by locator, slug, fragment or chunk id | 110 | 110 |
| Files to refuse: other model, other width, old schema, outdated keyword index, no index | 5 | 5 |
| Filters to refuse | 8 | 8 |

These fixtures are small, 16 chunks for `tagged`: they prove that both implementations agree, not that the search is fast or relevant at scale.

### Findings per decision

- **Engine.** `@duckdb/duckdb-wasm` 1.33.1-dev136.0, a pre-release under the `next` tag, reports DuckDB 2.0.1. It opens the files that Python writes, in read-only mode, and refuses writes. The `latest` tag was not tried.
- **Keyword search.** It runs without the `fts` extension: only `core_functions` and `nanoarrow` are loaded. Nothing comes from the extension site of DuckDB.
- **Query vector.** Option (a) works: the tokenizer is `@huggingface/tokenizers`, and only the rows of the tokens are read from `model.safetensors`, with HTTP range requests of 1 KB. The model drops the unknown tokens, such as an emoji, before the average. Keeping them lowered the cosine to 0.954 and changed the order of the results.
- **Page.** The prototype ran under a content security policy that allows only its own origin, plus `wasm-unsafe-eval`. It made no request elsewhere.
- **Compatibility.** The conformance set caught the unknown tokens at once, so it is a good basis for the contract.

### First measures

On one Mac with Apple silicon, from a local server, so without network time.

| Part | Size | Compressed (gzip) |
| --- | --- | --- |
| DuckDB-Wasm | 33.7 MB | 8.6 MB |
| Tokenizer of the default model | 18.6 MB | 5.4 MB |
| Worker and prototype | 1.1 MB | 0.3 MB |
| Rows of the model | 1 KB per new token | not compressed |

The first load is about 14.3 MB compressed, for a proposed limit of 60 MB. The engine starts in 0.3 s and the tokenizer in 1 s. The median query takes 28 ms, on a few chunks only.

### Limits

- Only Chromium was tried at this stage. Stage 3 adds Firefox and Safari.
- The engine is a pre-release. The decision below says how to deal with it.
- The host of the site must answer range requests, and accept a file of 512 MB or a model cut in parts.
- Not ported: `cluster_group` in filters, the SQL overrides of the ranking, and the suggestions in error messages.

### Replay

The prototype is throwaway code in `tmp/typescript-sdk`, which git ignores. The conformance set is versioned:

```bash
python -m scripts.make_conformance_set
```

## Stage 2: volume, with synthetic data (2026-12-25)

**Result: passed up to 100,000 chunks, the largest size tried.** Warm questions stay under the proposed 500 ms, and every answer is the same as with Python. What limits a page is the download of the file, not the search.

### Method

Each chunk has 300 made-up words, 1,210 characters on average, drawn from 30,000 words with the frequencies of a natural language. The recipe of `scripts/benchmark_queries.py` was not used as it is, because its texts repeat every 5,000 chunks. The stored vectors are random, since an exact scan costs the same whatever they hold. Real words are longer, so a real file of the same number of chunks is larger.

Thirty questions, asked twice: ten with a rare word, ten with eight usual words, and ten with a filter that keeps a quarter of the documents. Each run starts a new headless Chromium on an Apple M1 Pro with 16 GB, with a local server and one thread. Three ways to read the file were compared:

- **whole**: downloaded into the memory of the engine;
- **file**: downloaded once, and kept by the browser outside the engine;
- **range**: read by HTTP ranges, when a question needs them.

### Search time

Warm questions, file downloaded whole.

| Chunks | Median, by kind of question | 95% of the questions | Python, median by kind | Same top 10 |
| --- | --- | --- | --- | --- |
| 1,000 | 27 to 31 ms | 31 ms | 15 to 18 ms | 30 of 30 |
| 10,000 | 43 to 50 ms | 56 ms | 22 to 25 ms | 30 of 30 |
| 100,000 | 195 to 273 ms | 287 ms | 78 to 97 ms | 30 of 30 |

The three ways to read the file give about the same warm times. The browser takes two to three times as long as Python.

### Load and memory

| Chunks | File | Compressed (gzip) | Open, whole | First question, whole | Memory of the page at its peak |
| --- | --- | --- | --- | --- | --- |
| 1,000 | 6 MB | 2 MB | 0.2 s | 0.3 s | 595 MB |
| 10,000 | 30 MB | 20 MB | 0.3 s | 0.2 s | 677 MB |
| 100,000 | 258 MB | 202 MB | 0.9 s | 0.4 s | 1,046 MB |

The open time includes a local download, so it has no network time: at 50 Mbit/s, add about 3 s for 10,000 chunks and 32 s for 100,000. The page takes about 420 MB before it opens a database, with the tokenizer of the default model and the benchmark itself. With **file**, the peak at 100,000 chunks is 915 MB, and the first question takes 1.9 s.

### Reading by range

It works, but it does not avoid the download: an exact search reads every vector, so the first question fetches most of the file.

| Chunks | Read to open | Read by the first question | First question | The same, with 30 ms per request |
| --- | --- | --- | --- | --- |
| 10,000 | 1.1 MB | 22 MB of 30 | 0.3 s | 2.3 s |
| 100,000 | 2.4 MB | 165 MB of 258 | 1.4 s | 13.5 s |

It also needs the `httpfs` extension of DuckDB, 0.8 MB, which the site can serve itself. One run on 10,000 chunks never ended, before the benchmark had a time limit. Sixteen other runs with this setup were normal, so the cause is unknown.

### Consequences

- **Decision 3, how to load the file:** download it whole. Range reading brings an extension, a slow first question and a possible stall, for no real saving.
- **Largest size that meets the criteria:** 100,000 chunks for speed. For a web page, about 10,000 chunks is a more reasonable size, because of the download. The criteria set no limit for the weight of the knowledge base: one has to be chosen.
- **Decision 1, which engine:** DuckDB-Wasm holds 100,000 chunks. Whether pot42 needs the Node binding depends on its real size, in stage 4.

### Limits of these measures

- One machine, one browser, headless. A phone or an older laptop has less memory and is slower.
- Above 100,000 chunks nothing was tried. WebAssembly has a memory limit of 4 GB.

## Stage 3: a web page (2026-12-25)

**Result: passed.** The SDK answers as Python does in the real Chrome 159, Firefox 162 and Safari 27.2, from a static site with a strict policy. It was also tried in a copy of bot42, where the agent searched a knowledge base from the page.

### Browsers

The prototype became a small client and a worker, served as static files. The whole conformance set of stage 1 was replayed in each browser, with two models.

| Browser | `potion-multilingual-128M` | `potion-base-8M` |
| --- | --- | --- |
| Chrome | 88 of 88 questions, 110 of 110 reads | the same |
| Firefox | 88 of 88 questions, 110 of 110 reads | the same |
| Safari | 88 of 88 questions, 110 of 110 reads | the same |

The policy only allows the origin of the site, and `wasm-unsafe-eval`. A request to another site was blocked, as expected. The tokenizer, the model and the search run in the worker: the page never stopped for more than 20 ms.

### First load and traffic per question

Compressed sizes, knowledge base excluded. The traffic per question is the average of ten different questions, for the model only: the search itself downloads nothing.

| Model, and how the site holds it | First load | Per question | On the site |
| --- | --- | --- | --- |
| Multilingual, parts of 20 MB read by range | 14.3 MB | 8 KB, 7 requests | 25 files, 512 MB |
| Multilingual, in files of 64 KB | 14.7 MB | 0.4 MB, 6 requests | 7,819 files, 512 MB |
| Small, English only, downloaded whole | 37.2 MB | nothing | 1 file, 30 MB |

All are under the proposed limits of 60 MB and 1 MB per question. The engine takes 8.8 MB of each first load. The first answer comes in 0.9 to 1.8 s from a local server; at 50 Mbit/s, add about 2 s for the multilingual model and 6 s for the small one.

**Decision 2, how to embed the question:** option (a), the multilingual model read by range. It has the lightest first load, every language, and needs no other build of the knowledge base. The files of 64 KB are the way out for a host that does not answer range requests, if it accepts that many files. Option (b) suits a small site in English. The quality of the two models was not compared: these fixtures are too small for that.

### Interface of the SDK

```typescript
const kb = await openKnowledgeBase({ database, model, engine, worker }); // addresses of files of the site
const hits = await kb.search("How long are backups kept?", { topK: 8, filter: { kind: "guide" } });
const page = await kb.read(hits[0].fragment, { maxLines: 40 });
const all = await kb.documents();
kb.close();
```

A `KnowledgeBaseError` has a code: `empty`, `schema`, `dimensions`, `model`, `keyword-index`, `filter` or `reference`.

### How an agent reaches it

The trial gives the agent three functions for each knowledge base:

- `search(text, {limit, filter})` returns passages, as `{reference, title, text, metadata}`;
- `read(reference, {from_line, max_lines})` returns the document around a passage;
- `documents()` lists what there is.

An error in a filter reaches the agent as a message that it can act on. The knowledge base is loaded at the first call, so a user who never needs it downloads nothing.

### What a host application has to do

- Copy the engine, the worker, the model and the database into the site when it is built.
- Allow its own origin in `connect-src`, next to its services.
- Serve `.wasm` files as `application/wasm`. With another type, DuckDB-Wasm never starts, and gives no error.
- Not count the first load in the time limit of a call, since it can take a minute on a slow network.
- Tell authors that visitors can download the whole knowledge base.

### Limits of this stage

- One Mac, and no phone. Chrome and Firefox ran without a window, Safari with one.
- The site was served from the same machine: no real static host was tried.
- The SDK needs a time limit when it starts, so that a wrong type of file gives an error.

## Stage 4: pot42 (2026-12-25)

**Result: passed.** On the real pages and questions of pot42, the SDK answers as Python does, in Chrome, Firefox, Safari and Node. DuckDB-Wasm is enough for its present size.

### The data set is small today

The pages of pot42 are in French, and make 1,369 chunks, and a file of 13 MB, or 3.6 MB compressed. That is far from the massive data set that the ticket expects, so a synthetic file of 300,000 chunks was added, with the method of stage 2.

### Method

The pages were copied, then indexed with `duckdb-vectors index`, the current code and the settings of the project. Nothing was written in pot42. Two files were built, one with the main part of the pages and one with all of them. Each was asked the 528 reference questions of the project, and 288 more with a filter.

### Same answers as Python

| Engine | Questions | Documents read |
| --- | --- | --- |
| Chrome, Firefox and Safari, each | 1,632 of 1,632 | 250 of 250 |
| Node, with `@duckdb/node-api` 2.0.1 | 1,632 of 1,632 | 250 of 250 |

The native engine also passes the conformance set of stage 1. The indexes that pot42 already has were built by an older release: the two that were tried are refused with the code `schema`, as they should be.

On the first file, a passage graded as evidence is in the first ten results for 492 of the 511 valid questions. This is indicative: the questions were graded on an earlier index, and 6% of the graded passages are no longer there under the same name.

Real pages showed two things that the fixtures did not:

- The prototype stopped reading a long document at 50 KB, where Python stops at 64 KB. It is fixed. The conformance set needs a document longer than that.
- On a first index, cut in larger sections, one question of 1,632 had two neighbours swapped. Their distances differ by 0.0000001, because the vector of the question is not rounded as in Python. The go criteria accept ties, and a conformance test has to accept them as well.

### Which engine for the desktop

Time of 95% of the warm questions in Node, and peak memory of the process, tokenizer included. The memory is sampled, so it is approximate.

| Chunks | File | DuckDB-Wasm | Native binding | Wasm, memory | Native, memory |
| --- | --- | --- | --- | --- | --- |
| 1,369 (pot42) | 13 MB | 44 ms | 27 ms | 0.6 GB | 0.5 GB |
| 10,000 | 30 MB | 59 ms | 30 ms | 0.6 GB | 0.5 GB |
| 100,000 | 258 MB | 313 ms | 102 ms | 1.5 GB | 0.7 GB |
| 300,000 | 758 MB | 812 ms | 146 ms | 1.5 GB | 1.3 GB |

In Chromium, pot42 opens in 0.3 s and answers in 40 ms. At 300,000 chunks it opens in 2 s, answers in 792 ms and takes 1.9 GB. All these answers are the same as with Python.

**Decision 1, which engine:** DuckDB-Wasm everywhere, for the page and for the desktop. It is one code to test, without a binary for each system. The native binding adds 63 MB per system, or 19 MB compressed. It becomes useful above 100,000 chunks, about 70 times pot42 today, where DuckDB-Wasm goes over 500 ms. The switch is cheap: the prototype changes engine with about ten lines, behind the same interface.

### What a desktop app needs

- The engine, 34 MB, the tokenizer, 19 MB, and the table of the multilingual model, 512 MB. Nothing is downloaded at run time, so the table is most of the application. The small English model does not suit a corpus in French.
- The database, which Python builds. It has to be built again when a release changes the schema.
- No Python runtime.

### Limits of this stage

- One Mac. Windows was not tried, neither was a packaged application.
- The 300,000 chunks are synthetic: real ones are longer, so their file is larger.
- Two runs in Firefox and Safari gave no report while several ran at once. One is explained by an update of Firefox. Alone, or one per browser, they all ended.
- The prototype only runs models that are a static table of tokens. Others, such as EmbeddingGemma, were not tried.

## Decision (2026-12-25)

**Go, with limits.** Every criterion is confirmed and met. The search is not the risk: the cost is to keep a second implementation of the read path in line with Python.

| Criterion | Measured |
| --- | --- |
| Vectors: cosine of at least 0.9999 | 0.999999999998 |
| Same top 10 as Python, except for ties | All questions, in three browsers and in Node |
| Chrome, Firefox and Safari, no request elsewhere | Yes |
| First load of at most 60 MB, then 1 MB per question | 14.3 MB, then 8 KB |
| At most 500 ms on 10,000 chunks | 56 ms in Chromium |

### What is decided

| Subject | Choice |
| --- | --- |
| Engine | DuckDB-Wasm everywhere, behind a small internal interface |
| Vector of the question | The model that built the file, read by range; an application can inject its own embedder |
| Database | Downloaded whole |
| Compatibility | The conformance set, replayed at each change |
| Code | This repository, in `typescript/` |

### Limits to state to the users

- Static models only, such as the default one. For another model, the application brings its embedder.
- About 10,000 chunks for a web page, because of the download, and 100,000 for a desktop application.
- Read only. A file that the SDK cannot read has to be built again with Python.
- Not in the first version: the groups of a draft (`cluster_group`), and custom ranking in SQL.

### Interface

The sketch is in [interface.ts](interface.ts): types, errors, and one example for a web page and for a desktop application. It compiles, and the prototype fits it. It differs from the prototype in three ways:

- The built-in fields `title`, `locator`, `position` and `indexed_at` always work in filters, as in the MCP tools. In Python they are an option, to protect existing callers; the SDK has none.
- Two error codes are added: `start`, when the engine does not start in time, and `closed`.
- The database can be given as bytes, and the embedder can be injected. Neither was tried.

One question stays open: the prototype starts one worker, one engine and one tokenizer for each knowledge base. A page takes about 420 MB before it opens a file, so an agent with several knowledge bases should share them.

### Recurring cost

The 290 commits between v261127 and today were sorted by hand: which ones would have forced a change in the SDK, had it existed?

| Kind of change | Commits | Without a change in the SDK |
| --- | --- | --- |
| The file: `source` became `locator`, with a scheme | 2 | New files are refused |
| Behaviour: filters, order of ties, start of a reading | 8 | Different answers, without any error |
| New functions: filters, fragments, reading, model record, groups | 7 | The function is missing |

That is 17 commits of 290, or 6%. They touch 3 of the 11 releases, and the version to come. All of them date from the last two weeks, when these functions were being written: eight releases in a row needed nothing before. So this rate is a high estimate if the read path settles, and a fair one if it keeps growing.

What forces a change in TypeScript: `filters.py`, `fragments.py`, `locator.py`, the ranking, the reading and the checks of `store.py`, the vector of the question, and the tables that they read. What does not: chunkers, annotation, evaluation, clustering, the command line, the MCP server, and the writing of the file.

The second kind is the dangerous one. Only a conformance case catches it, so a change of behaviour in Python has to come with its case.

Two more sources of work are outside this code:

- **DuckDB.** The Python package accepts any DuckDB 2, and does not fix the storage version of its files. A later DuckDB could write files that the DuckDB-Wasm of the SDK cannot open.
- **DuckDB-Wasm.** Both its `latest` and `next` tags are development builds, and only `next` holds DuckDB 2. The SDK has to pin the exact version that was tested, and to test each new one.

### Where the code lives

**This repository, in a `typescript/` folder with its own `package.json`.** The conformance set comes from the Python code, so a change that moves the answers fails in the same pull request, and is fixed there. With two repositories, the difference would show after the release. A folder at the root keeps the Python layout and the PyPI archive as they are: both list what they ship.

The replay needs no model: with the `hashing` embedder and the vectors that Python recorded, the 88 questions and 110 reads pass in about 10 seconds, build of the set included.

The price is Node in the verification gate, and an amendment of `AGENTS.md`, which says that `src/duckdb_vectors/` is the only shipped code. The name `duckdb-vectors` is free on npm today. A version such as `v261223` becomes `261223.0.0` there.

### Conditions before a first release

1. **Mark the files.** Python writes `schema_version` only when it migrates an old file, and nobody reads it: a file marked as version 99 is opened and searched without a word. Python has to write it in every file, and both readers have to refuse a newer one.
2. **Fix the storage version** of the files, with the DuckDB setting `storage_compatibility_version`. It was tried on new files only.
3. **Complete the conformance set:** a document longer than 64 KB, and a comparison that accepts near ties.
4. **Try what was not tried:** Windows, a packaged desktop application, a real static host, and a phone.

### Effort

The prototype is 600 dense lines, of which about 330 are the read path. It is a base to rewrite with tests, not to ship. By size, the work is:

| Part | Size |
| --- | --- |
| Conditions 1 to 3, in Python | Small |
| Read path, from the prototype, with its tests | Medium |
| Worker, start and stop, shared engine, embedder | Medium |
| Tool that prepares the files of a site: engine, model in parts, database | Medium |
| Gate, continuous integration and npm release | Medium |
| Documentation page | Small |

No duration is given: nothing measured here supports one.
