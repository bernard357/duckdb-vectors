"""fastembed ONNX embedding backend.

fastembed ships with the base install (``pip install duckdb-vectors``).
fastembed runs ONNX models with no torch dependency, keeping container images
small and cold starts fast. The default model
``minishlab/potion-multilingual-128M`` is a static Model2Vec model producing
compact 256-dimension multilingual vectors — the smallest vectors and database
while still serving international documentation.
"""

from typing import Any

from duckdb_vectors.embedders.base import (
    ModelNotAvailableError,
    fetch_licence,
    files_under,
)

DEFAULT_MODEL = "minishlab/potion-multilingual-128M"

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
        self._model = None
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
            try:
                self._model = TextEmbedding(
                    model_name=self._model_name, **self._where()
                )
            except Exception as exc:
                if not self._local_files_only:
                    raise
                raise ModelNotAvailableError(
                    f"local:{self._model_name}", self._cache_dir
                ) from exc
        return self._model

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
        truncation = self._tokenizer().truncation
        return truncation["max_length"] if truncation else None

    def count_tokens(self, texts: list[str]) -> list[int]:
        """The tokens of each passage, prompt included, before any cut."""
        if self._counter is None:
            from tokenizers import Tokenizer

            self._counter = Tokenizer.from_str(self._tokenizer().to_str())
            self._counter.no_truncation()
            self._counter.no_padding()
        prompted = [self._document.format(text) for text in texts]
        return [len(encoding.ids) for encoding in self._counter.encode_batch(prompted)]


def _hf_source(model_name: str) -> str | None:
    """The Hugging Face repository that fastembed downloads a model from."""
    from fastembed import TextEmbedding

    for entry in TextEmbedding.list_supported_models():
        if entry["model"] == model_name:
            return (entry.get("sources") or {}).get("hf")
    return None
