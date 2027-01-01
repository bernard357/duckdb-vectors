"""Core Hugging Face ONNX embedding backend (``hf:<repo-id>``).

Loads any Hugging Face repository that ships ONNX weights and a
``tokenizer.json``, runs inference through the ONNX runtime that fastembed
already vendors (no second runtime, no torch, no transformers), and mean-pools
the last hidden state. Last-token pooling is supported for Qwen3-style models.

The loader handles three ONNX shapes, additively:

- __Simple encoders__ (bge/e5/sentence-transformers): ``input_ids`` /
  ``attention_mask`` (/ ``token_type_ids``) -> ``last_hidden_state``.
- __External-data ONNX__: weights live in a sibling ``model.onnx_data``. The
  Hub cache stores both files as symlinks into a blob store, which onnxruntime
  rejects ("External data path escapes model directory"); the loader
  co-locates the real files in one directory so the data file sits beside the
  graph.
- __Decoder-style embedding graphs__ (Qwen3-Embedding and relatives): the graph
  declares ``position_ids`` and per-layer ``past_key_values.*`` cache inputs.
  The loader synthesizes ``position_ids`` from the attention mask and feeds
  zero-length cache tensors (shapes read from the graph) so one forward pass
  runs without implementing generation, then selects the hidden-state output by
  name (never ``logits``).
- __Full-pipeline exports__ (EmbeddingGemma and relatives): the graph bakes
  pooling and dense projection heads in and exposes a final 2-D
  ``sentence_embedding`` output beside ``last_hidden_state``. The loader prefers
  that pooled output and does not re-pool it, so the embedding carries the
  model's dense heads instead of a bare mean-pool of the backbone.

Multimodal exports (EmbeddingGemma 2) also declare image, video and audio
feature inputs: the loader feeds them empty and reads the pooled text output.

A model of :data:`_KNOWN_MODELS` gets its ONNX file, prompts, window, output
size and batch size from the catalogue, so a manifest only names the repository;
explicit arguments win. With an ONNX file named, only that file, its external
data and the tokenizer files are downloaded, never the whole ``onnx/`` folder.

Everything heavy is imported lazily inside methods so the module imports
cleanly offline and is unit-testable with a stubbed session and tokenizer.
"""

from collections.abc import Callable, Sequence
from copy import copy
from functools import partial
from typing import Any

from pydantic import BaseModel

from duckdb_vectors.embedders.base import (
    LICENCE_PATTERNS,
    ModelNotAvailableError,
    files_under,
)

# Common in-repo locations for the exported ONNX graph, tried in order.
_ONNX_CANDIDATES = (
    "onnx/model.onnx",
    "model.onnx",
    "onnx/model_quantized.onnx",
    "model_quantized.onnx",
)

# Files worth materializing from the snapshot: the ONNX graph and its external
# data file live under the repo root or an ``onnx/`` subfolder, the tokenizer at
# the root.
_SNAPSHOT_PATTERNS = (
    "onnx/*",
    "*.onnx",
    "*.onnx_data",
    "tokenizer.json",
    "*.json",
)

# The files beside an ONNX graph that a named ONNX file also needs.
_TOKENIZER_PATTERNS = ("tokenizer.json", "*.json")


class ModelOptions(BaseModel):
    """How to run one Hugging Face ONNX model; see ``HuggingFaceEmbedder``."""

    onnx_file: str | None = None
    query_prompt: str = "{}"
    passage_prompt: str = "{}"
    max_length: int = 512
    dimensions: int | None = None
    batch_size: int | None = None


# Models whose options are known, so that a manifest only names the repository.
_KNOWN_MODELS: dict[str, ModelOptions] = {
    "onnx-community/embeddinggemma-2-ONNX": ModelOptions(
        onnx_file="onnx/model_quantized.onnx",
        query_prompt="task: search result | query: {}",
        passage_prompt="title: none | text: {}",
        max_length=2048,
        dimensions=256,
        batch_size=8,
    ),
}


def known_window(repo_id: str) -> int | None:
    """The token window of a catalogued model, or ``None`` when not catalogued."""
    options = _KNOWN_MODELS.get(repo_id)
    return options.max_length if options else None


def mean_pool(last_hidden_state, attention_mask):
    """Mean-pool token vectors weighted by the attention mask.

    ``last_hidden_state`` has shape ``(batch, seq, hidden)`` and
    ``attention_mask`` shape ``(batch, seq)``. Returns ``(batch, hidden)``.
    """
    import numpy as np

    mask = np.asarray(attention_mask, dtype=np.float32)[:, :, None]
    hidden = np.asarray(last_hidden_state, dtype=np.float32)
    summed = (hidden * mask).sum(axis=1)
    counts = np.clip(mask.sum(axis=1), a_min=1e-9, a_max=None)
    return summed / counts


def last_token_pool(last_hidden_state, attention_mask):
    """Select the last non-padding token vector per row (Qwen3-style).

    Returns ``(batch, hidden)`` taking, for each row, the hidden state at the
    final position whose attention mask is set.
    """
    import numpy as np

    hidden = np.asarray(last_hidden_state, dtype=np.float32)
    mask = np.asarray(attention_mask)
    lengths = mask.sum(axis=1).astype(int)
    indices = np.clip(lengths - 1, a_min=0, a_max=None)
    return hidden[np.arange(hidden.shape[0]), indices]


class HuggingFaceEmbedder:
    """Embed text with an ONNX model downloaded from a Hugging Face repo.

    ``hf:<repo-id>`` resolves to a repository; ONNX weights and
    ``tokenizer.json`` are downloaded via ``huggingface_hub`` on first use and
    run through ``onnxruntime``. Pooling defaults to mean-pool over the last
    hidden state; it switches to last-token pooling for repos whose id contains
    ``qwen`` (override with the ``pooling`` argument).

    Tests may inject a prebuilt ``session`` and ``tokenizer`` (or a local
    ``model_dir``) so no network or real model is needed.
    """

    def __init__(
        self,
        repo_id: str,
        pooling: str | None = None,
        session=None,
        tokenizer=None,
        model_dir: str | None = None,
        max_length: int | None = None,
        token: str | None = None,
        cache_dir: str | None = None,
        local_files_only: bool = False,
        onnx_file: str | None = None,
        query_prompt: str | None = None,
        passage_prompt: str | None = None,
        dimensions: int | None = None,
        batch_size: int | None = None,
    ) -> None:
        if not repo_id:
            raise ValueError(
                "The 'hf' backend requires a repository id, e.g. "
                "'huggingface:Qwen/Qwen3-Embedding-0.6B'."
            )
        known = _KNOWN_MODELS.get(repo_id, ModelOptions())
        self._repo_id = repo_id
        self._pooling = pooling or self._default_pooling(repo_id)
        self._session = session
        self._tokenizer = tokenizer
        self._model_dir = model_dir
        self._max_length = max_length or known.max_length
        self._token = token
        self._cache_dir = cache_dir
        self._local_files_only = local_files_only
        self._onnx_file = onnx_file or known.onnx_file
        self._query = query_prompt or known.query_prompt
        self._passage = passage_prompt or known.passage_prompt
        self._out_dimensions = dimensions or known.dimensions
        self._batch_size = batch_size or known.batch_size
        self._counter: Any = None
        self._dimensions: int | None = self._out_dimensions
        self._input_names: set[str] | None = None
        self._input_shapes: dict[str, list[Any]] | None = None
        self._input_types: dict[str, str] | None = None
        self._output_index: int | None = None
        self._output_is_pooled: bool | None = None

    @staticmethod
    def _default_pooling(repo_id: str) -> str:
        return "last" if "qwen" in repo_id.lower() else "mean"

    def _snapshot_dir(self) -> str:
        """Download the ONNX subfolder and tokenizer into one snapshot dir.

        Uses ``snapshot_download`` rather than ``hf_hub_download`` of the single
        ONNX file: the latter symlinks ``model.onnx`` into the blob store so its
        sibling ``model.onnx_data`` is not beside it, and onnxruntime refuses to
        follow the data symlink out of the model directory. A snapshot
        materializes the graph and its external-data file together with intact
        relative paths.
        """
        return self._download(self._cache_dir, self._local_files_only)

    def _patterns(self) -> list[str]:
        """The files to download: the named ONNX file only, when there is one."""
        if self._onnx_file is None:
            return list(_SNAPSHOT_PATTERNS)
        return [self._onnx_file, f"{self._onnx_file}_data*", *_TOKENIZER_PATTERNS]

    def _download(
        self,
        cache_dir: str | None,
        local_files_only: bool,
        extra: Sequence[str] = (),
    ) -> str:
        """Download the snapshot, or find it on disk only in offline mode."""
        try:
            from huggingface_hub import snapshot_download
        except ImportError as exc:  # pragma: no cover - import guard
            raise ImportError(
                "The 'hf' backend requires huggingface_hub. Install it with "
                "'pip install duckdb-vectors'."
            ) from exc
        kwargs: dict[str, Any] = {
            "repo_id": self._repo_id,
            "allow_patterns": [*self._patterns(), *extra],
        }
        if self._token:
            kwargs["token"] = self._token
        if cache_dir:
            kwargs["cache_dir"] = cache_dir
        if local_files_only:
            kwargs["local_files_only"] = True
        try:
            return snapshot_download(**kwargs)
        except Exception as exc:
            if not local_files_only:
                raise
            raise ModelNotAvailableError(self.spec, cache_dir) from exc

    @property
    def spec(self) -> str:
        """The embeddings spec of this model, as a manifest names it."""
        return f"huggingface:{self._repo_id}"

    def _missing(self, path: str) -> ModelNotAvailableError | FileNotFoundError:
        """The error for a file absent from a snapshot that does exist."""
        import os

        name = os.path.basename(path)
        if self._local_files_only:
            return ModelNotAvailableError(self.spec, self._cache_dir, name)
        return FileNotFoundError(f"{name} is not in the snapshot of {self._repo_id}")

    def fetch(self, folder: str) -> list[str]:
        """Download the model and its licence into ``folder``; return new files.

        Files already in the folder are not downloaded again.
        """
        before = files_under(folder)
        self._download(folder, False, extra=LICENCE_PATTERNS)
        return sorted(files_under(folder) - before)

    def _resolve_onnx_dir(self, snapshot_dir: str) -> str:
        """Return a real directory holding the ONNX graph + any ``*.onnx_data``.

        Probes ``_ONNX_CANDIDATES`` inside the snapshot, then copies the graph
        and every sibling file into a fresh directory with real (symlink-free)
        files so onnxruntime finds ``model.onnx_data`` beside ``model.onnx``.
        """
        import os
        import shutil
        import tempfile

        onnx_rel = None
        candidates = (self._onnx_file,) if self._onnx_file else _ONNX_CANDIDATES
        for candidate in candidates:
            if os.path.exists(os.path.join(snapshot_dir, candidate)):
                onnx_rel = candidate
                break
        if onnx_rel is None and self._onnx_file:
            raise self._missing(self._onnx_file)
        if onnx_rel is None:
            raise FileNotFoundError(
                f"No ONNX model found in repo '{self._repo_id}' "
                f"(tried {', '.join(_ONNX_CANDIDATES)})."
            )
        src_dir = os.path.join(snapshot_dir, os.path.dirname(onnx_rel))
        real_dir = tempfile.mkdtemp(prefix="duckdb_vectors_onnx_")
        for name in os.listdir(src_dir):
            source = os.path.join(src_dir, name)
            if os.path.isfile(source) or os.path.islink(source):
                shutil.copy(os.path.realpath(source), os.path.join(real_dir, name))
        return os.path.join(real_dir, os.path.basename(onnx_rel))

    def _build_session(self):
        try:
            import onnxruntime
        except ImportError as exc:  # pragma: no cover - import guard
            raise ImportError(
                "The 'hf' backend requires onnxruntime. Install it with "
                "'pip install duckdb-vectors'."
            ) from exc
        import os

        onnx_path = None
        if self._model_dir is not None:
            for candidate in _ONNX_CANDIDATES:
                path = os.path.join(self._model_dir, candidate)
                if os.path.exists(path):
                    onnx_path = path
                    break
            if onnx_path is None:
                raise FileNotFoundError(
                    f"No ONNX model found under {self._model_dir} "
                    f"(tried {', '.join(_ONNX_CANDIDATES)})."
                )
        else:
            onnx_path = self._resolve_onnx_dir(self._snapshot_dir())
        return onnxruntime.InferenceSession(onnx_path)

    def _build_tokenizer(self):
        try:
            from tokenizers import Tokenizer
        except ImportError as exc:  # pragma: no cover - import guard
            raise ImportError(
                "The 'hf' backend requires tokenizers. Install it with "
                "'pip install duckdb-vectors'."
            ) from exc
        import os

        if self._model_dir is not None:
            path = os.path.join(self._model_dir, "tokenizer.json")
        else:
            path = os.path.join(self._snapshot_dir(), "tokenizer.json")
        if not os.path.exists(path):
            raise self._missing(path)
        tokenizer = Tokenizer.from_file(path)
        if hasattr(tokenizer, "enable_truncation"):
            tokenizer.enable_truncation(max_length=self._max_length)
            tokenizer.enable_padding()
            return tokenizer
        # tokenizers 1.x: this object holds the settings, and compile() gives
        # the one that encodes.
        from tokenizers import Padding, Truncation

        tokenizer.truncation = Truncation(self._max_length)
        tokenizer.padding = Padding()
        return tokenizer.compile()

    def _ensure_loaded(self) -> None:
        if self._session is None:
            self._session = self._build_session()
        if self._tokenizer is None:
            self._tokenizer = self._build_tokenizer()
        if self._input_names is None:
            inputs = self._session.get_inputs()
            self._input_names = {inp.name for inp in inputs}
            self._input_shapes = {inp.name: list(inp.shape) for inp in inputs}
            self._input_types = {inp.name: inp.type for inp in inputs}
        if self._output_index is None:
            self._output_index = self._resolve_output_index()
            shape = self._session.get_outputs()[self._output_index].shape
            self._output_is_pooled = len(shape) == 2

    def _resolve_output_index(self) -> int:
        """Index of the output to read from ``session.run`` results.

        Preference order, most-to-least specific:

        1. A final, already-pooled sentence embedding the graph exposes itself —
           matched by name (``sentence_embedding``, ``embedding``,
           ``pooler_output``). Sentence-transformers exports that bake pooling
           and dense projection heads into the graph expose this; reading it
           yields the model's true embedding instead of re-pooling the backbone.
        2. Any 2-D ``[batch, hidden]`` float output — a pooled embedding under a
           different name.
        3. An output named ``last_hidden_state`` (the simple-encoder backbone).
        4. The first float output that is neither ``logits`` nor a ``present.*``
           cache output (decoder hidden state).
        5. Index ``0`` — today's fallback, covering stubs whose single output is
           the hidden state.

        An output selected by (1) or (2) is 2-D and must not be pooled again;
        :meth:`_ensure_loaded` records that in ``_output_is_pooled``.
        """
        outputs = self._session.get_outputs()
        pooled_names = ("sentence_embedding", "embedding", "pooler_output")
        for index, output in enumerate(outputs):
            if output.name in pooled_names:
                return index
        for index, output in enumerate(outputs):
            is_float = "float" in getattr(output, "type", "") or not getattr(
                output, "type", ""
            )
            if is_float and len(output.shape) == 2:
                return index
        for index, output in enumerate(outputs):
            if output.name == "last_hidden_state":
                return index
        for index, output in enumerate(outputs):
            name = output.name
            if name == "logits" or name.startswith("present."):
                continue
            if "float" in getattr(output, "type", "") or not getattr(
                output, "type", ""
            ):
                return index
        return 0

    @property
    def model_identifier(self) -> str:
        """Identifier folded into the etag, with the output size when cut."""
        suffix = f"@{self._out_dimensions}" if self._out_dimensions else ""
        return f"hf:{self._repo_id}{suffix}"

    @property
    def input_window(self) -> int:
        """The tokens the model reads; the rest of a text is cut, unseen."""
        return self._max_length

    def count_tokens(self, texts: list[str]) -> list[int]:
        """The tokens of each passage, prompt included, before any cut."""
        if self._counter is None:
            self._ensure_loaded()
            self._counter = self._uncut_encoder()
        prompted = [self._passage.format(text) for text in texts]
        return [len(encoding.ids) for encoding in self._counter(prompted)]

    def _uncut_encoder(self) -> Callable[[list[str]], list[Any]]:
        """Encode a batch with no cut and no padding; embedding keeps both."""
        if hasattr(self._tokenizer, "no_truncation"):
            tokenizer = copy(self._tokenizer)
            tokenizer.no_truncation()
            tokenizer.no_padding()
            return tokenizer.encode_batch
        # tokenizers 1.x takes these settings with each call.
        return partial(self._tokenizer.encode_batch, truncation=None, padding=None)

    @property
    def dimensions(self) -> int:
        """Vector dimensionality, probed once from a single embed."""
        if self._dimensions is None:
            probe = self.embed(["dimension probe"])
            self._dimensions = len(probe[0])
        return self._dimensions

    @property
    def known_dimensions(self) -> int | None:
        """Vector dimensionality when the export declares it."""
        return self._dimensions

    @staticmethod
    def _numpy_dtype(onnx_type: str):
        """Map an ONNX tensor type string to a numpy dtype (default float32)."""
        import numpy as np

        if "float16" in onnx_type:
            return np.float16
        if "double" in onnx_type:
            return np.float64
        if "int64" in onnx_type:
            return np.int64
        if "int32" in onnx_type:
            return np.int32
        return np.float32

    def _empty_cache_feed(self, name: str, batch: int):
        """Zero-length ``past_key_values.*`` tensor from the declared shape.

        The declared shape is ``[batch, kv_heads, past_sequence, head_dim]``;
        the sequence axis (index 2) is set to zero, and ``kv_heads`` / ``head_dim``
        are read as concrete ints from the graph (never hardcoded). Dynamic
        axes declared as strings are ignored for the concrete dims.
        """
        import numpy as np

        assert self._input_shapes is not None
        assert self._input_types is not None
        shape = self._input_shapes[name]
        kv_heads = shape[1] if isinstance(shape[1], int) else 1
        head_dim = shape[3] if isinstance(shape[3], int) else 1
        dtype = self._numpy_dtype(self._input_types.get(name, ""))
        return np.zeros((batch, kv_heads, 0, head_dim), dtype=dtype)

    def _encode(self, texts: Sequence[str]):
        import numpy as np

        encodings = self._tokenizer.encode_batch(list(texts))
        input_ids = np.asarray([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.asarray(
            [e.attention_mask for e in encodings], dtype=np.int64
        )
        feeds: dict[str, Any] = {}
        assert self._input_names is not None
        if "input_ids" in self._input_names:
            feeds["input_ids"] = input_ids
        if "attention_mask" in self._input_names:
            feeds["attention_mask"] = attention_mask
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.zeros_like(input_ids)
        if "position_ids" in self._input_names:
            position_ids = np.clip(
                np.cumsum(attention_mask, axis=1) - 1, a_min=0, a_max=None
            )
            feeds["position_ids"] = position_ids.astype(np.int64)
        batch = input_ids.shape[0]
        for name in self._input_names:
            if name.startswith("past_key_values"):
                feeds[name] = self._empty_cache_feed(name, batch)
            elif name.endswith("_features"):
                feeds[name] = self._empty_features_feed(name)
        return feeds, attention_mask

    def _empty_features_feed(self, name: str):
        """An empty image, video or audio input of a multimodal graph.

        The first axis counts the items and is set to zero; the other axes keep
        the width the graph declares, or 1 when it is dynamic.
        """
        import numpy as np

        assert self._input_shapes is not None
        assert self._input_types is not None
        shape = self._input_shapes[name] or [0]
        dims = [0, *(d if isinstance(d, int) else 1 for d in shape[1:])]
        dtype = self._numpy_dtype(self._input_types.get(name, ""))
        return np.zeros(dims, dtype=dtype)

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of passages, preserving order."""
        return self._embed([self._passage.format(text) for text in texts])

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of search queries, with the query prompt of the model."""
        return self._embed([self._query.format(text) for text in texts])

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        self._ensure_loaded()
        size = self._batch_size or len(texts)
        vectors: list[list[float]] = []
        for start in range(0, len(texts), size):
            vectors.extend(self._embed_batch(texts[start : start + size]))
        if self._dimensions is None and vectors:
            self._dimensions = len(vectors[0])
        return vectors

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        feeds, attention_mask = self._encode(texts)
        outputs = self._session.run(None, feeds)
        assert self._output_index is not None
        selected = outputs[self._output_index]
        if self._output_is_pooled:
            # The graph already applied pooling (and any dense heads); the
            # output is the final [batch, hidden] embedding — do not pool again.
            pooled = selected
        elif self._pooling == "last":
            pooled = last_token_pool(selected, attention_mask)
        else:
            pooled = mean_pool(selected, attention_mask)
        if self._out_dimensions:
            # A Matryoshka cut: keep the first values, then restore unit length.
            pooled = np.asarray(pooled, dtype=np.float32)[:, : self._out_dimensions]
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            pooled = pooled / np.clip(norms, a_min=1e-12, a_max=None)
        return [[float(value) for value in row] for row in pooled]
