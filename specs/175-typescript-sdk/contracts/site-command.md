# Contract: `duckdb-vectors-site`

The command of the npm package that gathers the files of a site. It covers FR-022, FR-023 and FR-024.

```bash
npm exec --package=duckdb-vectors -- duckdb-vectors-site vectors.duckdb --model models/ --output public/knowledge
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `DATABASE` | | The file built by Python |
| `--model FOLDER` | | The folder written by `duckdb-vectors fetch-models` |
| `--output FOLDER` | | Where to write. It must be empty, or hold a former output |
| `--layout range\|files` | `range` | `range` needs a host that answers partial requests; `files` does not |
| `--max-file-size SIZE` | `20MB`, or `64KB` with `files` | Size of the files of the model. `KB` and `MB` are 1,000 and 1,000,000 bytes, to stay under the limit of a host |

## Output

| Path | Content |
| --- | --- |
| `engine/` | DuckDB-Wasm: its module, 34 MB, and its worker |
| `worker.js` | The worker of the SDK |
| `model/` | See the [data model](../data-model.md#files-of-a-model) |
| `knowledge.duckdb` | A copy of the database |
| `LICENSES.txt` | The licences of the model and of the packages in the worker: DuckDB-Wasm, the tokenizer, Apache Arrow, FlatBuffers and tslib |

The command ends with the options to give to `openKnowledgeBase`, the size of the first load, and the name of each file above the limit, 20 MB when none is given. It warns when the folder of the model holds no licence, and says so in `LICENSES.txt`.

Its first line in `LICENSES.txt` marks a former output. Only the files that the command writes are replaced.

Without `--max-file-size`, a model of 40 MB or less, such as `potion-base-8M`, is written in one file, which the page loads at the start.

## Exit codes

| Code | When |
| --- | --- |
| 0 | The folder is ready |
| 1 | The database is refused, with the message of the SDK; the model has no table of tokens; or the output folder holds something else. Nothing is written |
| 2 | Wrong arguments |

## What the host has to do

- Serve `.wasm` as `application/wasm`.
- Answer partial requests with the status 206, with the layout `range`.
- Allow its own origin and `wasm-unsafe-eval` in the content security policy.
