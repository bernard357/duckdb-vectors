# Contract: command line

## `duckdb-vectors fetch-models`

```text
duckdb-vectors fetch-models MODEL [MODEL ...] --to DIR
```

- `MODEL` is an embeddings spec as in a manifest (`local:...`, `huggingface:...`, or their aliases).
- Downloads each model into `DIR` in the Hugging Face hub cache layout, with only the files its backend needs (for a `huggingface:` model with `onnx_file`, that file, its external data, and the tokenizer and config files), and the model's licence file.
- Skips files already present; ignores the offline mode, since fetching is its purpose.
- Prints one JSON object per model: `model`, `folder`, `files` written, `bytes` total; exits 0. A model the backend cannot resolve exits 1 with its name.
- `hashing` and `bedrock:` models have nothing to fetch: they exit 1 with a message saying so.

## Offline behaviour of every command that embeds

With the offline mode on, a missing model exits 1 within a few seconds with:

```text
Model 'local:minishlab/potion-multilingual-128M' is not in the model folder C:\...\models (missing: model.onnx). Fetch it on a connected machine with `duckdb-vectors fetch-models local:minishlab/potion-multilingual-128M --to DIR`.
```

## Installed command

- `duckdb-vectors.exe` on the user's `PATH` after install; `--help` names it `duckdb-vectors`.
- `duckdb-vectors selfcheck` is not part of the public CLI: the build calls the frozen entry point's hidden self-check (onnxruntime providers, OCR of one page) by a separate argument that the release workflow uses.
