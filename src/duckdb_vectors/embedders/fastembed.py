"""fastembed ONNX embedding backend.

fastembed ships with the base install (``pip install duckdb-vectors``).
fastembed runs ONNX models with no torch dependency, keeping container images
small and cold starts fast. The default model
``minishlab/potion-multilingual-128M`` is a static Model2Vec model producing
compact 256-dimension multilingual vectors — the smallest vectors and database
while still serving international documentation. fastembed finds its files and
its tokenizer, and :mod:`~duckdb_vectors.embedders.static_table` runs it without
loading its table in memory.
"""

from copy import copy
from pathlib import Path
from typing import Any

from duckdb_vectors.embedders.base import (
    ModelNotAvailableError,
    fetch_licence,
    files_under,
)
from duckdb_vectors.embedders.static_table import StaticModel, open_static_model

DEFAULT_MODEL = "minishlab/potion-multilingual-128M"

# Where fastembed 0.9 and older get the default model.
_ONNX_REPOSITORY = "minishlab/potion-multilingual-128m-onnx"

# Dimensions for the models we name explicitly. Unknown models are probed once.
_KNOWN_DIMENSIONS = {
    "minishlab/potion-multilingual-128M": 256,
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": 384,
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2": 768,
    "intfloat/multilingual-e5-large": 1024,
    "BAAI/bge-small-en-v1.5": 384,
    "BAAI/bge-base-en-v1.5": 768,
    "BAAI/bge-large-en-v1.5": 1024,
    "google/embeddinggemma-300m": 768,
}

# The prompts a model was trained with, as (query, document) templates. fastembed
# lists them in the description of the model but does not add them.
_PROMPTS = {
    "google/embeddinggemma-300m": (
        "task: search result | query: {}",
        "title: none | text: {}",
    ),
}


class FastembedEmbedder:
    """Embed text locally with a fastembed ONNX model.

    The model is loaded lazily on first use so that merely constructing the
    embedder (for example to read ``model_identifier``) stays cheap.
    """

    def __init__(
        self,
        model_name: str | None = None,
        cache_dir: str | None = None,
        local_files_only: bool = False,
    ) -> None:
        self._model_name = model_name or DEFAULT_MODEL
        self._cache_dir = cache_dir
        self._local_files_only = local_files_only
        self._model: Any = None
        self._static: StaticModel | None = None
        self._dimensions: int | None = _KNOWN_DIMENSIONS.get(self._model_name)
        self._query, self._document = _PROMPTS.get(self._model_name, ("{}", "{}"))
        self._counter: Any = None

    def _load(self):
        if self._model is None:
            # Imported lazily and function-scoped; Python resolves the
            # top-level third-party ``fastembed`` package, not this module.
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:  # pragma: no cover - import guard
                raise ImportError(
                    "The 'fastembed' backend requires fastembed. Install it "
                    "with 'pip install duckdb-vectors'."
                ) from exc
            if self._model_name == DEFAULT_MODEL:
                self._static = _cached_static(self._cache_dir)
                if self._static is not None:
                    self._model = self._static
                    return self._model
            try:
                model = TextEmbedding(
                    model_name=self._model_name, **self._options(), **self._where()
                )
                if self._model_name == DEFAULT_MODEL:
                    self._static = _open_static(model)
            except Exception as exc:
                if not self._local_files_only:
                    raise
                raise ModelNotAvailableError(
                    f"local:{self._model_name}", self._cache_dir
                ) from exc
            self._model = self._static or model
        return self._model

    def _options(self) -> dict[str, Any]:
        """For the default model: find the files, and do not load the table."""
        if self._model_name != DEFAULT_MODEL:
            return {}
        return {"lazy_load": True, "mmap": True}

    def _where(self) -> dict[str, Any]:
        """The cache folder and the offline flag, as fastembed takes them."""
        where: dict[str, Any] = {}
        if self._cache_dir:
            where["cache_dir"] = self._cache_dir
        if self._local_files_only:
            where["local_files_only"] = True
        return where

    def fetch(self, folder: str) -> list[str]:
        """Download the model and its licence into ``folder``; return new files.

        Files already in the folder are not downloaded again. The model is not
        loaded: fastembed only downloads it.
        """
        from fastembed import TextEmbedding

        before = files_under(folder)
        TextEmbedding(model_name=self._model_name, cache_dir=folder, lazy_load=True)
        source = _hf_source(self._model_name)
        if source:
            fetch_licence(source, folder)
        return sorted(files_under(folder) - before)

    @property
    def model_identifier(self) -> str:
        """Identifier folded into the etag."""
        return f"fastembed:{self._model_name}"

    @property
    def dimensions(self) -> int:
        """Vector dimensionality, probed once if the model is unknown."""
        if self._dimensions is None:
            probe = self.embed(["dimension probe"])
            self._dimensions = len(probe[0])
        return self._dimensions

    @property
    def known_dimensions(self) -> int | None:
        """Vector dimensionality when the model is in the known table."""
        return self._dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of passages, preserving order."""
        return self._embed([self._document.format(text) for text in texts])

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of search queries, with the query prompt of the model."""
        return self._embed([self._query.format(text) for text in texts])

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        vectors = [vector.tolist() for vector in model.embed(texts)]
        if self._dimensions is None and vectors:
            self._dimensions = len(vectors[0])
        return vectors

    def _tokenizer(self):
        """The tokenizer of the loaded model, as fastembed configured it."""
        return self._load().model.tokenizer

    @property
    def input_window(self) -> int | None:
        """The tokens the model reads; the rest of a text is cut, unseen."""
        self._load()
        if self._static is not None:
            return self._static.window
        truncation = self._tokenizer().truncation
        return truncation["max_length"] if truncation else None

    def count_tokens(self, texts: list[str]) -> list[int]:
        """The tokens of each passage, prompt included, before any cut."""
        prompted = [self._document.format(text) for text in texts]
        self._load()
        if self._static is not None:
            return self._static.count_tokens(prompted)
        if self._counter is None:
            # The adapter of fastembed 0.10 for tokenizers 1.x has no to_str().
            self._counter = copy(self._tokenizer())
            self._counter.no_truncation()
            self._counter.no_padding()
        return [len(encoding.ids) for encoding in self._counter.encode_batch(prompted)]


def _cached_static(cache_dir: str | None) -> StaticModel | None:
    """The default model, from the ONNX file that fastembed 0.9 and older download.

    fastembed 0.10 reads the same table from another repository. Without this look
    in the cache, an upgrade would download 500 MB again, and a package of models
    made before it would no longer work offline.
    """
    from fastembed.common.utils import define_cache_dir
    from huggingface_hub import try_to_load_from_cache

    found = try_to_load_from_cache(
        _ONNX_REPOSITORY, "model.onnx", cache_dir=cache_dir or define_cache_dir()
    )
    return _open_folder(Path(found).parent) if isinstance(found, str) else None


def _open_folder(folder: Path) -> StaticModel | None:
    """The model of a folder with an ONNX file, or ``None`` to let fastembed do."""
    from fastembed.common.preprocessor_utils import load_tokenizer

    files = ("tokenizer.json", "tokenizer_config.json")
    if not all((folder / name).is_file() for name in files):
        return None
    return open_static_model(folder, lambda: load_tokenizer(folder)[0])


def _open_static(model: Any) -> StaticModel | None:
    """The default model as fastembed found it, without its table in memory.

    ``None`` when its files have another form: fastembed then runs the model.
    """
    inner = model.model
    found = _open_folder(Path(inner._model_dir))
    if found is not None:
        return found
    # Loads the files. Only a static model of fastembed 0.10 has the next attributes.
    list(model.embed([""]))
    table = getattr(inner, "embeddings", None)
    plain = (
        getattr(inner, "weights", None) is None
        and getattr(inner, "token_mapping", None) is None
    )
    if table is None or not plain:
        return None
    return StaticModel(table, inner.unk_token_id, inner.tokenizer)


def _hf_source(model_name: str) -> str | None:
    """The Hugging Face repository that fastembed downloads a model from."""
    from fastembed import TextEmbedding

    for entry in TextEmbedding.list_supported_models():
        if entry["model"] == model_name:
            return (entry.get("sources") or {}).get("hf")
    return None
