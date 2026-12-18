# Research: Fast network ingestion

Decisions behind [plan.md](plan.md), with the alternatives that were weighed.
No cache and no network benchmark in this issue (D8).

## D1 - Walk the tree once per run

**Decision**: build the handled-file list once per `index_folder` run and reuse
it for both the progress total and the chunking pass; construct one
`RepositoryWalk` and reuse its loaded `.gitignore` set.

**Rationale**: today `_count_files` calls `chunker.files()` and `chunk_folder`
calls it again; each call constructs a `RepositoryWalk`, which globs the whole
tree for `.gitignore` files, and `files()` globs the tree again, stats each entry
and sniffs 8 KiB of every textual candidate. `orphans()` adds another glob. On a
share that is at least four traversals plus two sniff reads per file before a
single byte is chunked.

**Alternatives considered**: make `files_total` lazy (the progress bar and the
MCP `report` lose their total); keep both walks (the simplest change, but it
leaves the dominant round trips in place).

## D2 - `os.scandir` instead of `glob` + `is_file` + `stat`

**Decision**: list with `os.scandir`, recursively, using the `DirEntry` for
`is_file()` and `stat()`. Collect the paths, sort them globally as today, then
process them. Keep the existing order and hooks.

**Rationale**: `glob` yields names, `is_file` stats each one, and
`content_reason` stats again: three metadata round trips per entry where a share
charges full latency for each. `DirEntry` carries the type and the stat from the
directory read, and SMB/NFS return the attributes of many entries in one
directory query, so the metadata floor drops from per-file to per-directory
round trips. Memory stays what it is today (the whole list is already
materialized by `sorted(folder.glob(...))`).

**Alternatives considered**: per-directory depth-first order (less memory but a
different order than the documented sorted one); parallel stat (removing the
round trips comes first).

## D3 - One sniff per candidate, and one stat shared with the size cap

**Decision**: `content_reason` takes the already-obtained stat (or returns it),
so the size cap and the binary sniff use one `stat` and one 8 KiB read. The
orphan scan reuses the entries collected by the main walk instead of globbing
again.

**Rationale**: the size cap and the sniff are two separate reads of the same
file today, and the count walk repeats them. One identity per file per run is
the floor.

**Alternatives considered**: keep `content_reason` as is and rely on the OS
attribute cache (seconds on NFS; not a contract).

## D4 - Ordered, bounded pipeline for reads and chunking

**Decision**: in `FilesystemChunker.chunk_folder`, submit `chunk_file(path)`
calls to a `ThreadPoolExecutor(max_workers=workers)` and consume the futures in
listing order, keeping at most `workers` files in flight. The worker reads and
chunks one file and returns its chunks (or an error marker); the main thread
assigns `source`, `metadata`, `chunk_id`, increments `_files_seen`, logs and
counts an unreadable file, and fires `begin_file` / `end_file` /
`begin_folder` / `end_folder`.

**Rationale**: network latency dominates and thread reads release the GIL, so
overlapping hides latency. Consuming in order keeps sources, chunk ids, batch
boundaries and hooks exactly as today, so the index is unchanged. Hooks stay on
the main thread because chunkers keep run-scoped state there.

**Alternatives considered**: unordered completion (faster but changes batch order and hook interleaving); parallelizing only the sniff (safe but leaves the content reads serial, which is the bigger cost); a thread per file (unbounded).

## D5 - Chunker safety declaration

**Decision**: `Chunker` gains `parallel_safe: bool = False`. Text, Markdown and
code chunkers are audited and set it to `True` when `chunk_file` holds no shared
mutable state; composite resolves it per file. A file whose chunker is not safe
is processed inline at its turn, after the futures submitted before it are
drained, so order is preserved.

**Rationale**: a shared OCR engine loaded in `begin_indexing` is not safe to
call from several threads; the default must be conservative, and the user should
not lose parallelism for a whole mixed corpus because one format is unsafe.
Markdown is safe: its DuckDB connection is read-only and each thread runs on its
own cursor of the same in-memory database, with the extension loaded once. PDF is
safe too: each file opens its own document, and the shared OCR engine is
serialized by a lock, so a born-digital PDF never waits behind a scanned one.
Office is safe: the readers build one document per call, and its owned Markdown
chunker is safe. Mail is safe: its per-file bookkeeping now lives in a local run
object, its attachment delegates declare their own safety, and the mailbox cache
is read-mostly.
`CompositeChunker._active` is shared main-thread state: the worker returns
chunks only, the consumer resolves the claiming sub-chunker (a new
`resolve(path)`) and derives `_chunk_id` from it, so a worker never writes
`_active`.

**Alternatives considered**: a run-level fallback (simple, but a single PDF
would serialize a whole documentation tree); no declaration and document that
chunkers must be thread-safe (breaks the OCR case).

## D6 - No asyncio

**Decision**: threads only.

**Rationale**: file I/O has no native async API on the supported platforms;
`aiofiles` and `asyncio.to_thread` both end in a thread pool, and `aiofiles`
would be a new dependency. The chunker protocol is a synchronous generator,
DuckDB writes and the embedder are synchronous, and the MCP server already runs
ingestion in a daemon thread, so the event loop is not blocked.

**Alternatives considered**: `asyncio` + `aiofiles` (new dependency, no kernel
async file I/O, an async protocol through the whole chunker stack);
`ProcessPoolExecutor` (pickling paths and chunks, no shared embedder, worse on
Windows).

## D7 - Worker count

**Decision**: `--workers` on `duckdb-vectors index` and `workers` on the MCP
`index` tool, default 16, minimum 1. `index_folder(..., workers=16)` takes it as
a keyword. `workers=1` keeps the serial path.

**Rationale**: NFSv4.1 sessions and SMB2 credits usually allow 16+ outstanding
requests, so 16 hides latency without a benchmark; the option lets an operator
lower it on a constrained server. The memory bound is `workers × max_file_bytes`
of chunk text in the worst case, documented in the guide.

**Alternatives considered**: a fixed constant (no escape hatch); a manifest key
(the `indexing` section is about which files the walk reads, not concurrency).

## D8 - Explicit non-goals: cache and benchmark

**Decision**: no file-identity cache and no network benchmark in this issue.

**Rationale**: the SMB/NFS client already caches metadata and content, so a
second cache has to prove a gain over the client software before it is
justified, and that proof needs a network benchmark - which is out of scope
here. The network round trips reduced by D1-D3 need no such proof. A cache can
be a separate ticket once it can be measured.

**Alternatives considered**: keep the cache without measuring (unjustified);
keep the benchmark without the cache (the user asked to drop both).

## D9 - Tests

**Decision**:

- `tests/test_duckdb_vectors_indexing.py`: one walk per run (a spy on the
  listing entry point), `scandir` order equals the old glob order, one sniff
  per candidate (a wrapped `Path.open`).
- `tests/test_duckdb_vectors_chunkers.py`: the pipeline with 1 and N workers
  produces the same chunks; in-flight count never exceeds N; hooks fire on the
  main thread in order; an unsafe chunker runs serially; a worker error is
  counted unreadable.
- `tests/test_duckdb_vectors_indexer.py`: the one-worker and sixteen-worker
  indexes are row-identical; the report is unchanged; an all-skipped run is
  unchanged.
- `tests/test_duckdb_vectors_cli.py`: `--workers` is accepted and forwarded;
  `--workers 0` is rejected.
- Feature files under `features/` for the three user stories, tagged `@FR-xxx`,
  with their steps scaffolded in `tests/test_features_*.py`.

**Rationale**: no timing assertion is needed: the behavior (operations per run,
order, bound, identity) is what changed and what can be asserted deterministically
with the `hashing` embedder.

## D10 - Documentation

**Decision**: document `--workers` and its default in
`documentation/duckdb-vectors-guide.md` and the MCP reference, regenerate the CLI
reference with `make build-documentation`, and leave the performance workbook
untouched (no measurement).

**Rationale**: user-facing text changed, and AGENTS.md requires the docs build.
`CHANGES.md` is untouched: it is written at release time.
