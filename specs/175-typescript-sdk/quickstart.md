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
make setup-browsers
make test-browsers
```

The first command downloads the browsers of Playwright, about 300 MB. Without it, `make test-browsers BROWSERS=chrome` uses the Chrome of the computer.

Expected, for Chromium, Firefox and WebKit: no failure on the set built with the default model, no request outside the site, and no pause of the page above 50 ms.

Each browser runs twice: partial requests with the policy of FR-020, then small files with no policy, so that a request to another site would leave and be recorded.

### Results of phase 3

On the reference computer of #173, December 25, 2026, in Chrome 159. The other browsers are in [Results in the three browsers](#results-in-the-three-browsers).

| Measure | Partial requests | Small files | Limit |
| --- | --- | --- | --- |
| Questions without filter, as in Python | 38 of 38 | 38 of 38 | all (SC-001) |
| Near ties | 0 | 0 | |
| Lowest cosine with Python | 0.999999999999 | 0.999999999999 | 0.9999 (SC-002) |
| First load, compressed | 14.3 MB | 14.3 MB | 60 MB (SC-003) |
| Heaviest question | 0.004 MB | 0.262 MB | 1 MB (SC-003) |
| Requests outside the site | 0 | 0 | 0 (SC-005) |
| Longest pause of the page | 6 ms | 6 ms | 50 ms (SC-006) |
| Opening | 0.9 to 1.1 s | 0.9 s | |
| Question, median and slowest | 45 and 149 ms | 45 and 141 ms | |

Memory of the page and its workers, small databases, four runs of each layout:

| State | Memory |
| --- | --- |
| Before the first opening | 109 MB |
| One knowledge base, after its questions | 516 to 540 MB |
| Two that share the engine | 537 to 559 MB |
| A third one with its own engine, the first one closed | 689 to 835 MB |

A second knowledge base adds about 20 MB when it shares the engine.

### Results of phase 4

The same day, in Chrome 159: the 115 readings and the lists of documents of the set are those of Python, in both layouts. The passage where a reading starts was also compared on `documentation/`: 10,794 passages, no difference.

### Results of phase 5

The same day, in Chrome 159, in both layouts: the 9 files to refuse give their code, and the file without a version opens. Each fault of the site gives `start`, and the same page opens the knowledge base once the site is right.

| Fault | Error after |
| --- | --- |
| `.wasm` file with a wrong type, or missing | about 30 ms |
| Worker, tokenizer or database missing | about 30 ms |
| `.wasm` file that the host never answers | the time limit |

### Results of phase 6

The same day, on this computer:

| Check | Result |
| --- | --- |
| Conformance set, with its filters, refused filters and attributes | all, in Node and in Chrome 159 |
| 8,000 random filters, on two databases | no other answer than Python; the differences are the refusals of research 4 |
| 20,000 times, right and wrong | none accepted that Python refuses |
| `RRF_K` changed in Python | `make test-typescript` fails (FR-025) |
| Replay in the gate | 16 seconds, for 30 allowed (SC-009) |

### Results of phase 7

The same day, with the packed package installed in another folder, a database of `fixtures/multilingual/pages`, and `python -m http.server`, which does not answer partial requests. The model came from the cache of this computer, not from a new `fetch-models`.

| Check | Result |
| --- | --- |
| `--layout files` | the first hit is in `garantie.md` |
| `--layout range` | code `start`, and the message asks for `--layout files` |
| First load | 14.3 MB compressed, database excluded |
| Conformance set and faults of a site, on the folders of the command | all, in Chrome 159, in both layouts |

### Results of phase 8

The same day, in Chrome 159, in both layouts: a database given as bytes, taken in the middle of a larger memory, gives the answers of its address, and the bytes stay as they were. A newer file at the address of a closed database is the one that answers, on a host that lets the browser keep files for an hour. A packaged application is still to be checked, in step 6.

### Results of phase 9

The same day, in Chrome 159, in both layouts:

| Check | Result |
| --- | --- |
| Two knowledge bases opened at once | each shared file is loaded once |
| Memory of the second one (SC-007) | 20 and 28 MB, against 437 and 426 MB for the first one, small databases included |
| `other-model.duckdb`, with a model of the application | the results of Python, and nothing of the model of the site is loaded |
| The same model on another file | refused, code `model` |

`make test-browsers` now fails when the second one takes more than half of the first one.

### Results of phase 10

The same day, in Chrome 159, on the 10,000 synthetic chunks of #173, 30 MB. The 30 questions, ten of them with a filter, are asked three times with 10 results and three times with 20, after the opening. The first question is included:

| Measure | Partial requests | Small files | Limit |
| --- | --- | --- | --- |
| 95% of the questions | 64 ms | 62 ms | 500 ms (SC-004) |
| Median | 53 ms | 52 ms | |
| Slowest, the first question | 190 ms | 172 ms | |
| Results of Python, with 10 results | 90 of 90 | 90 of 90 | all (SC-001) |
| Opening | 1.2 s | 1.2 s | |

The guide was followed in an empty project, with its own code and the packed package: the page answers from `garantie.md`. This is not SC-008, which needs a developer who does not know the SDK.

### Results in the three browsers

December 26, 2026, on the same computer, with `make test-browsers`. Each browser gives the results of Python on 119 questions and 125 readings, in both layouts, with no near tie and no request outside the site.

| Browser of Playwright | Longest pause of the page | Median question | Opening |
| --- | --- | --- | --- |
| Chromium 161 | 5 and 6 ms | 43 and 45 ms | 0.9 and 1.0 s |
| Firefox 162 | 29 and 6 ms | 47 and 44 ms | 1.3 and 1.1 s |
| WebKit 27.2, three runs | 13 to 18 ms | 40 to 96 ms | 0.7 to 1.0 s |

On GitHub, on Linux, the answers are the same, with these differences:

- Firefox failed first, because it asks for an icon by itself and the policy of FR-020 refuses it. The test now ignores it.
- WebKit stopped the page for 318 and 654 ms, then for 425 to 484 ms with the change below, once, during the opening. The SDK does not cause it: a page without the SDK stops for 442 and 489 ms when it downloads the engine. Whether WebKit or Playwright causes it is not known. The test accepts a pause during an opening up to twice the one of the page without the SDK, when that one is above 50 ms. Searches, readings and filters keep the limit of 50 ms.
- On macOS, Playwright causes the pauses of its WebKit, during the download of `tokenizer.json`: the same download stops the page for 29 to 42 ms in the WebKit of Playwright, and for 7 or 8 ms in the WebKit of macOS without Playwright, as a page that does nothing. The test now serves the JSON files to WebKit as bytes.

One opening in WebKit failed after the limit of 60 seconds, less than 30 seconds after the computer woke up: DuckDB-Wasm did not start. It did not happen again in 40 openings and in three complete runs. The cause is not known.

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

### Packaged desktop application

Unpack an archive of [Electron](https://github.com/electron/electron/releases) for your system in `tmp/electron`, then:

```bash
make test-desktop
```

The application holds the files of the site and the conformance set, and serves them to its page without a server. Its network goes to a proxy that does not exist. Expected, in both layouts: the same answers as Python, no request outside, and no pause of the page above 50 ms. The check fails when a local server, that a page asks on purpose, gets the request. The workflow `release-npm` runs it on Windows.

On December 28, 2026, with Electron 45.8.2, on the reference computer and on GitHub:

| Measure | macOS | Windows |
| --- | --- | --- |
| Questions, in each layout | 151 of 151 | 151 of 151 |
| Near ties | 0 | 0 |
| Opening | 1.3 s | 1.9 and 3.8 s |
| Search, median | 47 to 49 ms | 62 to 84 ms |
| Longest pause of the page | 9 ms | 12 ms |
| Requests outside | 0 | 0 |

### Results by hand

December 25, 2026, with a page that tests itself: both layouts, 118 questions and the readings of the conformance set, two knowledge bases, one of them given as bytes, and an error.

| Where | Result |
| --- | --- |
| Safari 27.2 on macOS, policy of FR-020 | passes, no near tie, longest pause of the page under 50 ms |
| Packaged application on macOS, made with the web view of the system, which serves the files of its bundle | passes, with no server |
| Chrome, on a page in `http` | failed on two documents of one name, `notes.md` and `notes.html`: corrected, then passes |
| Electron 45 on macOS, packaged | passes, with no request outside. Its network was thought to be cut, but the setting used does not stop requests: see [the check](#packaged-desktop-application) that replaces it. A minimized window is slowed down by Electron: more than 150 s instead of 34 s for the whole check, unless `backgroundThrottling` is `false` |
| Safari 27.3 on a simulated iPhone 17, small and default models | passes, no near tie. Longest pause of the page in four runs, from the start of Safari: 143, 70, 37 and 21 ms, for a limit of 50 ms (SC-006). The cause of the first two is not known |
| Safari 27.2 on an iPhone 13, in `http` on a local network, small model, December 26 | passes, no near tie, longest pause 15 ms. A search takes about 600 ms, and an opening 4 to 6 s: see below |
| Chrome 159 on Windows, on GitHub, default model, both layouts, December 26 | passes, no near tie, longest pause 6 ms. An opening takes 1.6 to 1.7 s, and a search 85 to 87 ms (median). The workflow `release-npm` runs it before each release |
| Electron 45 on Windows, packaged, on GitHub, December 28 | passes, with its network cut: see [the check](#packaged-desktop-application) |
| A real host, SC-008 | not done yet |

The iPhone 13 is slow in the engine only. Medians on the corpus `typed-metadata`, in milliseconds, with Safari on the simulated iPhone 17 for comparison:

| Part | iPhone 13 | Simulator |
| --- | --- | --- |
| A loop in JavaScript | 1,445 | 1,155 |
| A sum of a million square roots, by DuckDB | 67 | 8 |
| Vector of the question, once its rows are read | 0 | 0 |
| Ranking by meaning | 135 | 6 |
| Ranking by words | 400 | 24 |
| Reading the passages | 56 | 5 |
| Complete search | 592 | 37 |

On the simulator, a search goes from 187 to about 32 ms after some questions. On the iPhone, the first five and the last five of 40 questions all take 567 to 611 ms. Safari may not optimize the code of DuckDB there: this is not proven. Low Power Mode and Lockdown Mode were off.
