# Data model: An all-inclusive Windows installer that runs offline

## Settings (manifest and environment)

| Setting | Manifest key | Environment | Default | Rule |
| --- | --- | --- | --- | --- |
| Model folder | `embeddings.models_folder` | `DUCKDB_VECTORS_MODELS_FOLDER` | unset: each library's own cache | A folder in the Hugging Face hub cache layout; a relative path resolves against the manifest folder [FR-092] |
| Offline mode | `embeddings.offline` | `DUCKDB_VECTORS_OFFLINE` | `false` | `true` forbids downloads [FR-093] |

Precedence is that of `config.py`: flag > environment > manifest > default. The installed product sets its own defaults (bundled folder, offline on) only where the user set nothing [FR-094]. Both keys join `SETTING_KEYS` and `EmbeddingsConfig`.

## `HuggingFaceEmbedder` options

| Option | Type | Default | EmbeddingGemma 2 |
| --- | --- | --- | --- |
| `onnx_file` | `str \| None` | `None`: probe `_ONNX_CANDIDATES` after a download of `onnx/*` | `onnx/model_quantized.onnx` |
| `query_prompt` | `str` | `"{}"` | `task: search result \| query: {}` |
| `passage_prompt` | `str` | `"{}"` | `title: none \| text: {}` |
| `max_length` | `int` | 512 | 2048 |
| `dimensions` | `int \| None` | `None`: full output | 256, renormalised to unit length |
| `batch_size` | `int \| None` | `None`: all texts in one pass, as today | 8 |
| `cache_dir` | `str \| None` | `None` | the model folder |
| `local_files_only` | `bool` | `False` | the offline mode |

`_KNOWN_MODELS` in `embedders/huggingface.py` maps a repository id to its options; explicit arguments win over the catalogue. The model identifier stored with an index includes `dimensions` when set, so a database built at 256 dimensions is never searched with 768.

## `ModelNotAvailableError`

A `LookupError` raised in offline mode, with `model` (the spec as written in the manifest), `folder` (the folder searched) and `missing` (the first absent file, or `None`). Its message names all three.

## Bundled model

| Model | Spec | Licence | Size |
| --- | --- | --- | --- |
| potion-multilingual-128M | `local:minishlab/potion-multilingual-128M` | MIT | about 0.5 GB |
| EmbeddingGemma 2, q8 | `huggingface:onnx-community/embeddinggemma-2-ONNX` | Apache 2.0 | about 0.33 GB |

Each lives in the bundled model folder with its `LICENSE` (or `LICENSE.md`) file in the snapshot.
