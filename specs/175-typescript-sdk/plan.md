# Implementation Plan: Read-only TypeScript SDK

**Branch**: `main` (no branch created for features) | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/175-typescript-sdk/spec.md`, GitHub issue #175.

## Summary

Add a second package, in `typescript/`, that reads the databases of the Python package. It rewrites the read path of the prototype behind a worker, shares one engine between the open knowledge bases, and comes with a command that prepares the files of a site. The conformance set, written by Python and replayed at each change, keeps both packages in line.

## Technical Context

**Language/Version**: TypeScript 7, run by Node 22.18 or later for the tests and the command; Python 3.12+ for the conformance set

**Primary Dependencies**: `@duckdb/duckdb-wasm` 1.33.1-dev136.0, pinned, and `@huggingface/tokenizers` 0.3. For development: `typescript`, `esbuild`, `playwright-core`. Nothing new in Python

**Storage**: the DuckDB file built by Python, read-only

**Testing**: `node --test` with the conformance set in the gate; Playwright with the real model before a release

**Target Platform**: current Chrome, Firefox and Safari, and desktop applications whose window is a web page

**Project Type**: library, with one command

**Performance Goals**: 95% of the questions in 500 ms on 10,000 chunks; 56 ms measured with the prototype

**Constraints**: first load of 60 MB at most, then 1 MB per question; no request outside the site; no pause of the page above 50 ms

**Scale/Scope**: 1 new package of about 12 modules, 3 changed Python scripts, 4 `make` targets, 2 workflows, 1 new documentation page

No clarification is open: see [research.md](research.md).

## Constitution Check

| Principle | Before research | After design |
| --- | --- | --- |
| I. Frugal and embeddable | Pass | Pass: two runtime dependencies in the npm package, none in Python, no service |
| II. Retrieval quality | Pass | Pass: the ranking is the one of Python, checked at each change |
| III. House conventions | To amend | The principle speaks of Python only. The amendment adds the rules of `typescript/`; the Python layout does not change |
| IV. Verification gate | To amend | `make lint` and `make test` stay the only gate, and now run Node |
| V. Tag-driven releases | Pass | Pass: the tag gives the version of the npm package, and none is written by hand |
| VI. Documentation discipline | Pass | Pass: one guide, within its budget, with a sidebar entry |

The amendment is the first step of the work: constitution 1.4.0, a MINOR change, and `AGENTS.md` with it. No violation is left to justify.

## Project Structure

### Documentation (this feature)

```text
specs/175-typescript-sdk/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/sdk-api.ts, contracts/site-command.md
├── checklists/requirements.md
└── tasks.md                    # /speckit.tasks
```

### Source Code (repository root)

```text
typescript/
├── package.json, package-lock.json, tsconfig.json, README.md, LICENSE
├── src/
│   ├── index.ts             # what an application imports
│   ├── types.ts, errors.ts
│   ├── client.ts            # page side: runtime, time limit, calls
│   ├── worker.ts            # worker side: commands
│   ├── engine.ts            # DuckDB-Wasm, attached databases
│   ├── knowledge-base.ts    # checks, ranking, reading, attributes
│   ├── filters.ts, fragments.ts, locator.ts
│   ├── embedder.ts          # tokens to vector, files of a model
│   ├── model-files.ts       # table of a model, cut in files
│   └── cli.ts               # duckdb-vectors-site
└── tests/
    ├── <module>.test.ts     # named after the module
    ├── conformance.test.ts  # replay, without a model
    └── browser/             # replay with the model, in Playwright

scripts/make_conformance_set.py    # attributes, fields, `newer`
scripts/converge.py                # requirements cited by TypeScript tests
Makefile                           # setup-, lint-, test-typescript, test-browsers
.github/workflows/integrate.yml    # Node, on Linux and Windows
.github/workflows/release-npm.yml  # new: browsers, then publish on a tag
AGENTS.md, CONTRIBUTING.md, .specify/memory/constitution.md
documentation/typescript-sdk-guide.md, documentation/developer-workbook.md
```

**Structure Decision**: a folder at the root with its own `package.json`. The root one belongs to the documentation site, and stays as it is. The archives of PyPI list what they ship, so they do not change.

## Order of work

Each step is test first and passes the gate alone.

1. **Ground**: amend the constitution and `AGENTS.md`; create `typescript/` with its type check and its tests in the gate, on Linux and on Windows; let `converge` read TypeScript tests. Covers FR-025 and FR-026.
2. **Contract**: change the conformance set as the [data model](data-model.md#conformance-set-changes) says.
3. **Read path**, stories 1 to 4 without a page: rewrite the prototype module by module until the replay passes. Covers FR-001 to FR-003, FR-007 to FR-018. The prototype can be deleted after this step.
4. **Page**, stories 1, 3 and 7: worker, shared engine, time limit, injected embedder, browsers. Covers FR-004 to FR-006 and FR-019 to FR-021. This is the first useful state.
5. **Site**, story 5: the command. Covers FR-022 to FR-024.
6. **Documentation and release**: guide, workflow, first publication. Covers FR-027 and FR-028, and the checks by hand, story 6 included.

## Risks

| Risk | Answer |
| --- | --- |
| DuckDB-Wasm is a development build, and could be withdrawn or change | Exact version, replay on each update, and an engine behind one module |
| A behaviour changes in Python without a conformance case | A rule in `AGENTS.md`: a change of the read path comes with its case |
| The replay is slow or fragile on Windows | It enters the gate in step 1, with one test, before there is much to repair |
| Memory of a page with several large databases | They share the 4 GB of WebAssembly: stated in the guide, and measured in step 4 |
| The prototype is on one computer only | Step 3 comes early; until then `tmp/typescript-sdk/` must not be cleaned |
| The npm name is taken before the first release | The owner reserves it: only they can |

## Complexity Tracking

Nothing to justify.
