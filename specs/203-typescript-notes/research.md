# Research: write notes from TypeScript on Node

Trials of 2 January 2027, with `@duckdb/node-api` 2.0.1-r.2 and DuckDB 2.0.1 in Python.

## 1. A DuckDB file as the lock

| Case | macOS arm64, Node 22.23 | Linux arm64, Node 24.24, two containers on one volume | Windows |
| --- | --- | --- | --- |
| Node holds the file, Python asks | Refused | Refused | Not tried |
| Python holds the file, Node asks | Refused | Refused | Not tried |
| Node is killed, Python asks | Free at once | Free at once | Not tried |
| Second instance in the same Node process | **Accepted** | **Accepted** | Not tried |
| Open and close | 10 ms | 12 ms | Not tried |

**Decision**: the DuckDB file `memory.lock.duckdb`, in the work folder. The CI runs the tests of the lock on Windows, so its first run there is the trial.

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
| Random YAML, 12,000 texts | Written as by PyYAML, all of them. 513 with the line breaks U+0085, U+2028 or U+2029 are refused |
