# Contract: index surfaces

Every change is additive and defaulted; existing invocations and JSON consumers
keep working.

## CLI

```text
duckdb-vectors index [FOLDER] [--workers N] ...
```

| Option | Type | Default | Meaning |
| --- | --- | --- | --- |
| `--workers` | integer, `>= 1` | `16` | files read or chunked ahead of the consumer |

`--workers 0` is rejected with a usage error. No manifest key is added: the
`indexing` section stays about which files the walk reads.

## MCP `index` tool

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `workers` | integer, `>= 1` | `16` | same as the CLI |

The output JSON is unchanged.

## `IndexReport`, `IndexProgress`, `IndexJob`, `IndexingState`

Unchanged: no field is added, removed or reinterpreted.

## Library

```python
index_folder(store, folder, ..., workers: int = 16)
```

The keyword defaults to 16; `workers=1` keeps the serial path. Existing callers
are unaffected.

## Compatibility

- Old callers of `index_folder` are unaffected.
- Old JSON consumers see the same fields.
- No environment variable and no manifest key are added.
