# Quickstart: validate the Windows installer

## 1. Offline mode and model folder (any OS, no network in tests)

```bash
make test-wip
```

Expect the tests of `fetch-models`, the model folder and `ModelNotAvailableError` to pass with the network blocked ([data model](data-model.md#modelnotavailableerror)).

## 2. Fetch, then index offline (macOS or Linux, connected once)

```bash
UV_NO_SYNC=1 uv run duckdb-vectors fetch-models local:minishlab/potion-multilingual-128M huggingface:onnx-community/embeddinggemma-2-ONNX --to tmp/models
DUCKDB_VECTORS_MODELS_FOLDER=tmp/models DUCKDB_VECTORS_OFFLINE=1 UV_NO_SYNC=1 uv run duckdb-vectors index fixtures/pdf --database tmp/offline.duckdb
DUCKDB_VECTORS_MODELS_FOLDER=tmp/models DUCKDB_VECTORS_OFFLINE=1 UV_NO_SYNC=1 uv run duckdb-vectors search "ESRS alpha bravo" --database tmp/offline.duckdb --top-k 1
```

Expect the scanned page first, and `tmp/models` under 1 GB. Repeat with `--embeddings huggingface:onnx-community/embeddinggemma-2-ONNX` and expect 256-dimension vectors in `status`.

## 3. A missing model fails at once

```bash
DUCKDB_VECTORS_MODELS_FOLDER=tmp/empty DUCKDB_VECTORS_OFFLINE=1 UV_NO_SYNC=1 uv run duckdb-vectors search "x" --database tmp/offline.duckdb
```

Expect exit 1 in under 5 seconds, naming the model and `tmp/empty` ([contract](contracts/cli.md#offline-behaviour-of-every-command-that-embeds)).

## 4. Release workflow

Run `deploy-windows.yml` by hand. Expect every step green and an MSI under 1 GB attached to the release.

## 5. Clean VM (manual, before the first release)

On Windows 10 or 11 with the network off, no Visual C++ redistributable, as a standard user: install the MSI, open a new terminal, run `duckdb-vectors index` on a copy of `fixtures/pdf/`, `duckdb-vectors search "ESRS alpha bravo"`, then configure an MCP client with `duckdb-vectors mcp --index FOLDER` and call `search`. Post the outcome on #114.
