# Data model: Fast network ingestion

No persistent entity and no schema change: the index schema, the report records
and the MCP contract keep their fields. What changes is the in-memory shape of
one run.

## Per-run structures

### Handled-file list

| Field | Type | Rule |
| --- | --- | --- |
| paths | `list[Path]` | kept files, sorted as today, computed once per run |
| count | `int` | the progress total, taken from the list |

Invariant: the list is produced once and passed to the chunking pass; the walk
is not repeated for the total.

### In-flight window

| Field | Type | Rule |
| --- | --- | --- |
| futures | `deque[Future[FileChunks]]` | at most `workers` entries |
| workers | `int` | `>= 1`, default `16` |
| budget | `int` | `workers × max_file_bytes` of chunk text in the worst case |

`FileChunks` is the worker result: the source path, the list of chunks, or the
captured exception. Consumed strictly in submission order.

### Chunker capability

| Field | Type | Rule |
| --- | --- | --- |
| `parallel_safe` | `bool` | `False` on the base; `True` only after an audit of `chunk_file` |

## Unchanged records

- `IndexReport`: files, chunks, embedded, reused, written, pruned, skipped.
- `IndexProgress`, `IndexJob`, `IndexingState`: unchanged fields.
- The DuckDB tables: no migration.

## Ordering invariant

For every run, the sequence of `(source, position, chunk_id, metadata)` yielded
to the indexer is the same with 1 worker and with N workers, and the hooks fire
in the same order. This is what the row-identity test checks.
