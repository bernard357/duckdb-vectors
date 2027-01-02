# Research: write notes from TypeScript on Node

Trials of 2 January 2027, with `@duckdb/node-api` 2.0.1-r.2 and DuckDB 2.0.1 in Python.

## 1. A DuckDB file as the lock

| Case | macOS arm64, Node 22.23 | Linux arm64, Node 24.24, two containers on one volume | Windows x64, Node 22, tests of the CI |
| --- | --- | --- | --- |
| Node holds the file, Python asks | Refused | Refused | No note lost with both writing, see below |
| Python holds the file, Node asks | Refused | Refused | No note lost with both writing, see below |
| Node is killed, Python asks | Free at once | Free at once | Free in less than 5 s, asked by Node |
| Second instance in the same Node process | **Accepted** | **Accepted** | Not measured |
| Open and close | 10 ms | 12 ms | Not measured |

**Decision**: the DuckDB file `memory.lock.duckdb`, in the work folder.

**On Windows**, the trial is the [run of the CI](https://github.com/bernard357/duckdb-vectors/actions/runs/53327721401) on commit 562eb1a. Two Python and two Node processes, and four calls in one more Node process, wrote 20 notes in one memory: all are in the files and in the index. A Node writer was killed four times, and left no half note. Four tests with links or access rights are left out on Windows.

**Inside one process**, the lock does not separate two writers. The maintainer decided against a queue. Two measures cost nothing, and remove most of the risk: one shared instance of the database for each file (`DuckDBInstanceCache`), since two instances could damage it, and a list of the files that the process holds: a second call waits and tries again, as another process does.

## 2. The native package in the harnesses

| Harness | Result |
| --- | --- |
| Pi 1.12.0, Node 22.23, macOS | `pi install <folder>`, then the extension opens DuckDB 2.0.1 |
| OpenClaw 2026.12.27, Node 24.24, Linux | The gateway loads the plugin, which opens DuckDB 2.0.1. Loaded in 0.9 s |

- OpenClaw loads a plugin with `require`: no `await` at the top level of a module.
- OpenClaw installs the dependencies of a plugin itself. It warns that `detect-libc`, a dependency of the native package, changes `process.report.excludeNetwork`.
- Installed sizes: 63 MB on macOS arm64, 93 MB on Linux x64 (97 MB unpacked), 61 MB on Windows x64.

## 3. YAML

PyYAML reads YAML 1.1: `yes` is true, `010` is 8, `12:30` is 750, and `2026-12-27` is a date. The package `yaml` reads them so with `version: "1.1"`, and keeps the position of each key, which the change of one block needs.

## 4. What is not ported

- The rules of `.gitignore` and of `indexing.ignore`: Python refuses a memory folder that they skip. In Node, only `recursive: false` is refused.
- SKOS concepts in a note: they need the scheme. Node refuses a memory with a scheme and a note that has `skos.subject`, and keeps the note for the next `index`.

## 5. Measures of the result

| Measure | Result |
| --- | --- |
| Files of the web SDK, before and after | The same files. `worker.js` has 298,575 bytes, 660 more, which hide the replaced notes. Nothing of Node is in it, and a test checks it |
| Packed package in a CommonJS program, with the real model of 500 MB | First note in 1.3 s, which loads the model, then about 75 ms for each call |
| Writers at the same time: two Python, two Node, and four calls in one Node process | 21 notes out of 21, all in the index |
| A Node writer killed four times | No half note, and the lock is free at once |
| Python `index` after both wrote | 0 embedded, 0 written, 0 pruned |
| `fetchModel` against Hugging Face, default model | 512 MB in 105 s, with 120 MB of memory. The SHA-256 is the one of the hub, and a second call downloads nothing |
| This copy in Python | Used by fastembed 0.10.1, which embeds nothing again after Node. Not found by fastembed 0.9.0, which takes the model from another repository |
| Random YAML, 12,000 texts | Written as by PyYAML, all of them. 513 with the line breaks U+0085, U+2028 or U+2029 are refused |
