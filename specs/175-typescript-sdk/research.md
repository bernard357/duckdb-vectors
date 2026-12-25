# Research: read-only TypeScript SDK

Design choices for [spec.md](spec.md). The engine, the model, the loading of the file and the place of the code were decided in #173: see its [report](../173-typescript-sdk/research.md#decision-2026-12-25). "Tried" means run on 2026-12-25 with the prototype.

## 1. One engine for several knowledge bases

**Decision**: one DuckDB-Wasm in memory. Each database is attached to it, read-only, under its own name. Each knowledge base has a connection, which starts with `USE` of that name.

**Rationale**: tried in Node with two databases. The rankings by vector and by keyword are those of Python on both, a write is refused, one database can be detached while the other answers, and its name can be used again. The second one added no measurable memory, against about 390 MB for the engine and the first one.

**Consequence**: `duckdb_columns()` and `duckdb_tables()` list every attached database. The checks at opening have to filter on `current_database()`, or one file would be judged on the tables of another.

**Alternatives**: one engine for each, as in the prototype: about 280 MB more each time.

## 2. What is shared, and when it stops

**Decision**: a runtime for each pair of addresses, worker and engine. It holds the worker, the engine and the models by address, and counts the open knowledge bases. The last `close` ends the worker. A start that fails or times out ends it too, so that the next call starts again.

**Rationale**: it needs nothing from the application, and gives FR-004, FR-005 and FR-006 in one place.

**Alternatives**: an explicit `Engine` object that the application passes: more to learn, for a case that most do not have.

## 3. An engine that never starts

**Decision**: the page holds the time limit, 60 seconds by default, and ends the worker when it is over.

**Rationale**: with a wrong content type for the `.wasm` file, DuckDB-Wasm neither starts nor fails. Only the outside can notice. A request `HEAD` on that file, beside the start, gives the reason at once for a wrong type or a missing file; the limit stays for a host that never answers. Chrome refuses `application/wasm` with a parameter, such as a charset.

## 4. Filters

**Decision**: the grammar of the MCP tools, always: built-in fields are on, and an unknown attribute is refused with the valid names. `cluster_group` is refused as an unsupported field.

**Rationale**: the user of the SDK is an agent. `VectorStore.query` keeps older rules for its existing callers, and the SDK has none.

**Consequence**: the conformance set records its cases with `fields=True`, and its question on a missing attribute becomes a refused filter.

**Differences with Python**, both refusals: `prefix` or `contains` with a number or a boolean, where Python fails inside DuckDB; and malformed times that Python accepts, such as an offset of `+01:60`, a fraction before the seconds, or a date by week. Each value is a parameter with its type, or DuckDB would round 0.5 to compare it with a position.

## 5. List of attributes

**Decision**: `attributes()` gives for each its name, its types and whether it holds a list. The names are those of `describe_attributes`: an attribute that hides behind a built-in field is `$.title`. The built-in fields come first.

**Alternatives**: the values and the counts of the MCP tool: useful, but a second query to keep in line with Python. An application that needs them can ask for them later.

## 6. Error codes

**Decision**: a new code, `newer`, for a file of a newer release. The others follow the sketch.

**Rationale**: the prototype gave `schema` for an old and for a newer file, but one has to be built again and the other needs an upgrade of the SDK. FR-018 asks to tell them apart.

**Consequence**: the conformance set says `newer` for its file `newer-schema.duckdb`.

## 7. Near ties

**Decision**: when a ranking by vector differs, the replay asks the database for the distances of the passages that moved, and accepts the difference when they are within 0.000001. The fused results follow the order of the tie, so the replay then fuses the two rankings of Python, and compares that with the results of Python. The order of a tie depends on the processor. Any other difference fails.

**Rationale**: the set does not need to store distances, and the tolerance never hides a missing passage.

## 8. Tests

**Decision**: `node --test` on the TypeScript sources, with no build and no test library. The conformance set is built with the `hashing` embedder, and the replay uses the vectors that it records.

**Rationale**: tried on Node 22.23: the sources run as they are, if they avoid the syntax that needs a transformation, such as parameter properties. `erasableSyntaxOnly` makes the type check refuse it. The set takes about 3 seconds to build and 5 to replay.

**Alternatives**: Vitest or Jest: a large set of dependencies for the same result.

## 9. Browsers

**Decision**: Playwright, with Chromium, Firefox and WebKit, in a workflow that runs before a release and on demand. The real Safari is checked by hand on a Mac before the first release.

**Rationale**: the evaluation used the installed browsers, and an installed Firefox updated itself. Playwright brings its own. It needs the real model, so it stays out of the gate.

## 10. Build of the package

**Decision**: `tsc` for the modules and the types, `esbuild` for the worker, which has to be one file. Both are development dependencies.

**Runtime dependencies**: `@duckdb/duckdb-wasm`, pinned to 1.33.1-dev136.0 (MIT), and `@huggingface/tokenizers` 0.3 (Apache-2.0), which has no dependency.

## 11. Command that prepares a site

**Decision**: a Node command in the same npm package, `duckdb-vectors-site`. It takes the model from the folder that `duckdb-vectors fetch-models` writes.

**Rationale**: it opens the database with the code of the SDK, so it refuses exactly what the SDK refuses. Its name differs from the Python command, which the same computer has.

**Models**: the table comes from `model.safetensors`, or from the first table of `model.onnx`, since `potion-base-8M` is only fetched in that format. A model without such a table is refused.

**Licences**: the build lists the packages that the worker really contains, and gathers their licences. It fails when one has none. The package of DuckDB-Wasm holds no licence, so its text is kept in `typescript/licenses/`.

**Limit found**: the engine is one file of 34 MB, that DuckDB-Wasm loads itself. A host that refuses it cannot serve the SDK. The command names it, and the specification was corrected.

## 12. Version and release

**Decision**: `package.json` holds `0.0.0`. The workflow of the tag writes the version: `v261223` gives `261223.0.0`, and `v261211.210249` gives `261211.210249.0`. A leading zero is removed, because npm refuses it: `v261211.090512` gives `261211.90512.0`.

**Rationale**: the versions keep their order, and no version is written by hand.

**Publication**: one job checks and packs, with no right to publish; a second one publishes that package, with the identity of GitHub. npm needs a package before it can trust a workflow, so the version `0.0.0` is published once by hand. It forgets a link that has published nothing within two days, so the link comes just before a tag.

**Browser of the release**: Chrome, the only one checked so far. A run by hand accepts the browsers of Playwright.

## 13. Requirements cited by TypeScript tests

**Decision**: a test file starts with `// Source: specs/175-typescript-sdk/spec.md`, as the feature files do, and the title of a test ends with its requirements, such as `[FR-008]`. `scripts/converge.py` reads both.

**Alternatives**: a helper function in each test: more code for the same information.

## 14. Database given as bytes, and replaced

**Decision**: the page copies the bytes given, and no others, then gives the copy to the worker. A database given by its address is asked again to the host at each opening (`cache: "no-cache"`).

**Rationale**: a `Buffer` of Node is often a part of a larger memory, which must not leave the application. For the address, Chrome was seen to open the former file after a replacement, with no error. The host answers "not changed" when it can, so nothing is downloaded twice.

**Limit**: the files of the model stay in the cache of the browser. A site prepared again with another model or another size of files needs another folder name, or old and new files could be mixed. The guide has to say it.

## 15. Model of the application

**Decision**: it stays in the page. The worker gets its name and its width, to check the file at the opening, then a vector with each search. The page checks the size and the numbers of the vector before it leaves.

**Rationale**: a function cannot go to a worker, and the application may call a service with its own access. An error of the model comes to the application as it is, without a code of the SDK. Closing ends a search that waits for the model.

## 16. Hash of a locator

**Decision**: DuckDB computes the SHA-256 that tells apart two documents of one name.

**Rationale**: a browser gives `crypto.subtle` only to the pages in `https` and to those of the same computer. On an intranet in `http`, a knowledge base with `notes.md` and `notes.html` did not open. The corpus `twins` of the conformance set keeps this case.
