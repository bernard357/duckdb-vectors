# Contract: index pipeline

The behavioral contract of one indexing pass, independent of the implementation.

## Inputs

- A folder (local or a mounted share), a recursive flag, the walk rules.
- `workers`: an integer `>= 1`, default `16`.

## Invariants

1. **One listing per run**: the handled-file list is produced once and reused
   for the progress total and for chunking.
2. **One directory read per directory**: entries and their attributes come from
   a single directory scan.
3. **One sniff per candidate**: a candidate's size and leading bytes are read
   at most once per run.
4. **Bounded overlap**: at most `workers` files are being read or chunked ahead
   of the consumer.
5. **Order preserved**: files are consumed in listing order; the yielded
   `(source, position, chunk_id, metadata)` sequence equals the one-worker run.
6. **Hooks on the main thread**: `begin_indexing`, `begin_folder`, `begin_file`,
   `end_file`, `end_folder`, `end_indexing` are called in order from the thread
   that drives the run.
7. **Failure isolation**: an exception from one file is logged and counted
   `unreadable`; the run continues.
8. **Serial fallback**: a file whose chunker is not `parallel_safe` is processed
   inline at its turn.
9. **Bounded memory**: the in-flight chunk text is bounded by
   `workers × max_file_bytes`.
10. **Identical index**: the stored rows with N workers equal the rows with one
    worker.

## Exclusions

No persistent cache, no benchmark, no timing assertion. The pipeline is judged
on operations, order, bound and identity.
