---
description: "The embedding backends, the name:variant grammar and how to register your own."
---
# Embedders reference

The embedder turns text into vectors. You pick it with the `backend` setting, as a string. This page lists the backends, the grammar of the string and the way to add your own.

## Backends

A backend is resolved from a string — a `name:variant` pair (`fastembed:<model>`, `hf:<repo-id>`, `bedrock:titan`) or a bare name (`hashing`). The default is `fastembed:minishlab/potion-multilingual-128M`, a static multilingual model that keeps vectors and the DuckDB file as small as possible. The registry is contributor-extensible, so you can register an open or closed, local or cloud backend without touching the core:

```python
from duckdb_vectors import register_embedder

register_embedder("mybackend", lambda variant: MyEmbedder(variant))
```

The `fastembed:` backend runs a bundled ONNX model with no torch dependency. Pick the dimension tier that fits your relevance/size budget:

| Backend | Spec | Dimensions | Use for |
| --- | --- | --- | --- |
| fastembed potion (static, multilingual) | `fastembed:minishlab/potion-multilingual-128M` | 256 | default; smallest DB, international docs |
| fastembed MiniLM (multilingual) | `fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384 | balanced multilingual relevance |
| fastembed mpnet (multilingual) | `fastembed:sentence-transformers/paraphrase-multilingual-mpnet-base-v2` | 768 | higher multilingual relevance |
| fastembed e5-large (multilingual) | `fastembed:intfloat/multilingual-e5-large` | 1024 | strongest multilingual relevance |
| fastembed bge-small (English) | `fastembed:BAAI/bge-small-en-v1.5` | 384 | English-only, compact |
| fastembed bge-large (English) | `fastembed:BAAI/bge-large-en-v1.5` | 1024 | English-only, strongest |
| Hugging Face ONNX (any repo) | `hf:<repo-id>`, e.g. `hf:Qwen/Qwen3-Embedding-0.6B` | probed | any HF repo shipping ONNX weights |
| Bedrock Titan | `bedrock:titan` | 1024 | cloud embedding |
| Hashing (deterministic, no deps) | `hashing` | 384 | tests and CI only, not relevance |

The `hf:<repo-id>` backend is core (no extra install): it downloads a repository's ONNX weights and `tokenizer.json` via `huggingface_hub`, runs them through the ONNX runtime fastembed already vendors, mean-pools by default, and uses last-token pooling for Qwen3-style repos. Use it to load a model fastembed does not bundle. It now loads the large majority of ONNX embedding exports on the Hub, not just single-file sentence-transformer encoders. A repo must publish ONNX weights (for example `onnx/model.onnx`) for this backend to load it.

The loader handles three ONNX shapes:

- __Simple encoders__ (bge/e5/sentence-transformers): `input_ids` / `attention_mask` (/ `token_type_ids`) feeding a `last_hidden_state` output.
- __External-data ONNX__: larger exports whose weights live in a sibling `model.onnx_data`. The loader snapshot-downloads the ONNX folder and co-locates the real files in one directory so the ONNX runtime finds the data file beside the graph.
- __Decoder-style embedding graphs__ (Qwen3-Embedding and relatives): graphs that declare `position_ids` and per-layer `past_key_values.*` cache inputs. The loader synthesizes `position_ids` from the attention mask, feeds zero-length cache tensors (shapes read from the graph), and selects the hidden-state output by name (never the vocabulary `logits`).

A worked Qwen example — the repo id carries `qwen`, so the backend switches to last-token pooling automatically (no `pooling` argument needed):

```python
from duckdb_vectors import VectorStore, index_folder

store = VectorStore(
    db_path="vectors.duckdb",
    backend="hf:onnx-community/Qwen3-Embedding-0.6B-ONNX",
)
index_folder(store, "documentation", recursive=True)
```

`onnx-community/Qwen3-Embedding-0.6B-ONNX` is an external-data, decoder-style export (external `model.onnx_data`, `position_ids` plus 28 layers of KV-cache inputs) that emits a 1024-dimensional `last_hidden_state`; it exercises every part of the generalized loader. On first use the backend downloads the ONNX weights and `tokenizer.json` into the `huggingface_hub` cache (a few hundred megabytes); subsequent runs reuse the cache and need no network. A repo must publish ONNX weights at a path the loader probes (`onnx/model.onnx`, `model.onnx`, `onnx/model_quantized.onnx`, or `model_quantized.onnx`) in a form the vendored ONNX runtime can run; a repo that ships only PyTorch weights will not load.

## Which model and dimension should I choose?

Start with the default, and step up only if relevance on your own corpus falls short. Model choice moves both latency and storage: the cosine scan does work proportional to __dimension × chunk count__, and the file grows linearly with the dimension.

The default, `fastembed:minishlab/potion-multilingual-128M`, is a 256-dimension static [Model2Vec](https://github.com/MinishLab/model2vec) model: it embeds a query in ~0.1-0.3 ms, keeps the file smallest, and serves multilingual documentation. A contextual (transformer) model such as the MiniLM, mpnet, or e5 tiers ranks better on nuanced or ambiguous queries, at the cost of a larger vector, a larger file, a slower scan, and a much slower embed, which then dominates both query time and indexing time.

Measured candidates (embed p50 over 20 iterations; `hit@k` is a small fixed multilingual relevance sanity check, not a full benchmark; produced by `scripts/benchmark_embedders.py`):

| Model | Dimensions | Embed p50 | hit@1 | hit@3 |
| --- | --- | --- | --- | --- |
| `fastembed:minishlab/potion-multilingual-128M` (default) | 256 | 0.1 ms | 0.80 | 1.00 |
| `fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384 | 4.2 ms | 0.80 | 1.00 |
| `fastembed:sentence-transformers/paraphrase-multilingual-mpnet-base-v2` | 768 | 11.2 ms | 0.80 | 1.00 |
| `fastembed:intfloat/multilingual-e5-large` | 1024 | 35.6 ms | 0.80 | 1.00 |
| `fastembed:BAAI/bge-small-en-v1.5` | 384 | 4.0 ms | 0.80 | 1.00 |
| `fastembed:BAAI/bge-large-en-v1.5` | 1024 | 35.2 ms | 1.00 | 1.00 |
| `hf:onnx-community/Qwen3-Embedding-0.6B-ONNX` | 1024 | 44.1 ms | 1.00 | 1.00 |
| `hf:onnx-community/embeddinggemma-300m-ONNX` | 768 | ~23 ms | 0.80 | 1.00 |

The two `hf:` rows run through the generalized Hugging Face loader. Qwen3-Embedding is a decoder-style export with external weights; at 1,024 dims and ~44 ms it is the slowest and largest option, and the only one to reach `hit@1` 1.00 on the multilingual bank. EmbeddingGemma bakes pooling and its projection heads into the graph, and the loader reads that final output directly; reading the raw backbone instead drops `hit@1` to 0.60. Measure on your own corpus before trading the default's size and speed for a larger model.

## The Bedrock extra

`bedrock:titan` calls Amazon Bedrock and needs `boto3`. Install it with the `bedrock` extra:

```shell
$ pip install "duckdb-vectors[bedrock]"
```

## See also

- [Configuration reference](configuration-reference): the `backend` setting.
- [Performance workbook](performance-workbook): the measured cost of each model.
